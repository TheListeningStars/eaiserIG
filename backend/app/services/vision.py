"""Vision analysis behind a provider interface.

ClaudeVisionProvider uses the Anthropic API. OpenAIVisionProvider works with
OpenAI or any OpenAI-compatible endpoint (set OPENAI_BASE_URL). MockVisionProvider uses caption keywords so the whole
pipeline runs without an API key.
"""

import base64
import json
import logging
import re
from dataclasses import asdict, dataclass
from typing import Protocol

from app.config import get_settings
from app.constants import ISSUE_TYPES, SEVERITIES

log = logging.getLogger(__name__)

CONFIDENCE_THRESHOLD = 0.6


@dataclass
class IssueAnalysis:
    issue_type: str
    confidence: float
    severity: str
    description: str
    needs_confirmation: bool
    # Location mentioned in the caption, if any (e.g. "Mission Blvd & Washington, Fremont")
    location_text: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class VisionProvider(Protocol):
    def analyze(self, images: list[bytes], caption: str | None) -> IssueAnalysis: ...


SYSTEM_PROMPT = f"""You analyze photos of civic infrastructure problems submitted by residents.
Multiple images may be frames from one video; treat them as one scene.

Return ONLY a JSON object with these keys:
- issue_type: one of {json.dumps(ISSUE_TYPES)}
- confidence: number 0-1, how sure you are of issue_type
- severity: one of {json.dumps(SEVERITIES)} (high = immediate safety hazard)
- description: one sentence a city worker could act on, describing what and where in the frame
- location_text: if the user's caption mentions where this is (address, intersection, landmark, business),
  copy that location as a geocodable string; otherwise null. Do not guess a location from the image.

If the image does not show a civic issue, use issue_type "other" with low confidence."""


def _normalize(data: dict) -> IssueAnalysis:
    issue_type = str(data.get("issue_type", "other")).lower().strip()
    if issue_type not in ISSUE_TYPES:
        issue_type = "other"
    severity = str(data.get("severity", "medium")).lower().strip()
    if severity not in SEVERITIES:
        severity = "medium"
    try:
        confidence = max(0.0, min(1.0, float(data.get("confidence", 0.0))))
    except (TypeError, ValueError):
        confidence = 0.0
    location_text = data.get("location_text") or None
    return IssueAnalysis(
        issue_type=issue_type,
        confidence=confidence,
        severity=severity,
        description=str(data.get("description") or "").strip() or f"Reported {issue_type}",
        needs_confirmation=confidence < CONFIDENCE_THRESHOLD or issue_type == "other",
        location_text=location_text.strip() if isinstance(location_text, str) else None,
    )


class OpenAIVisionProvider:
    def __init__(self, api_key: str, model: str, base_url: str | None = None):
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key, base_url=base_url or None)
        self.model = model

    def analyze(self, images: list[bytes], caption: str | None) -> IssueAnalysis:
        content: list[dict] = [{"type": "text", "text": f"User caption: {caption or '(none)'}"}]
        for img in images:
            b64 = base64.b64encode(img).decode()
            content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
        resp = self.client.chat.completions.create(
            model=self.model,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": content},
            ],
            temperature=0.1,
        )
        return _normalize(json.loads(resp.choices[0].message.content or "{}"))


ANALYSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "issue_type": {"type": "string", "enum": ISSUE_TYPES},
        "confidence": {"type": "number"},
        "severity": {"type": "string", "enum": SEVERITIES},
        "description": {"type": "string"},
        "location_text": {"type": ["string", "null"]},
    },
    "required": ["issue_type", "confidence", "severity", "description", "location_text"],
    "additionalProperties": False,
}


def _image_media_type(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"GIF8"):
        return "image/gif"
    return "image/jpeg"


class ClaudeVisionProvider:
    def __init__(self, api_key: str, model: str):
        import anthropic

        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model

    def analyze(self, images: list[bytes], caption: str | None) -> IssueAnalysis:
        content: list[dict] = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": _image_media_type(img),
                    "data": base64.standard_b64encode(img).decode(),
                },
            }
            for img in images
        ]
        content.append({"type": "text", "text": f"User caption: {caption or '(none)'}"})
        resp = self.client.beta.messages.create(
            model=self.model,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": content}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": ANALYSIS_SCHEMA}},
            # On a safety decline, retry server-side on Anthropic's recommended fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if resp.stop_reason == "refusal":
            log.warning("Claude declined to analyze image: %s", resp.stop_details)
            return _normalize({"issue_type": "other", "confidence": 0.0})
        text = next(b.text for b in resp.content if b.type == "text")
        return _normalize(json.loads(text))


class MockVisionProvider:
    """Keyword classifier over the caption. Good enough to exercise the pipeline."""

    KEYWORDS = {
        "pothole": ["pothole", "pot hole", "hole in the road"],
        "graffiti": ["graffiti", "tagged", "spray paint"],
        "illegal dumping": ["dumping", "dumped", "trash", "mattress", "garbage", "couch"],
        "broken streetlight": ["streetlight", "street light", "light out", "lamp"],
        "damaged traffic sign": ["stop sign", "traffic sign", "sign down", "sign is"],
        "sidewalk damage": ["sidewalk", "cracked", "trip hazard"],
        "flooding": ["flood", "flooding", "standing water", "drain"],
        "fallen tree": ["tree", "branch"],
        "abandoned vehicle": ["abandoned", "car hasn't moved", "vehicle"],
    }
    LOCATION_PREP_RE = re.compile(r"\b(?:at|on|near|by)\s+", re.I)

    @classmethod
    def _location_text(cls, caption: str | None) -> str | None:
        # Use the last preposition: "graffiti on the wall at Santana Row" -> "Santana Row"
        matches = list(cls.LOCATION_PREP_RE.finditer(caption or ""))
        if not matches:
            return None
        text = re.split(r"[.!?]", caption[matches[-1].end():], maxsplit=1)[0].strip()
        return text or None

    def analyze(self, images: list[bytes], caption: str | None) -> IssueAnalysis:
        text = (caption or "").lower()
        issue_type, confidence = "other", 0.4
        for candidate, words in self.KEYWORDS.items():
            if any(w in text for w in words):
                issue_type, confidence = candidate, 0.9
                break
        severity = "high" if any(w in text for w in ["huge", "dangerous", "hazard", "big", "large"]) else "medium"
        return _normalize(
            {
                "issue_type": issue_type,
                "confidence": confidence,
                "severity": severity,
                "description": f"Resident-reported {issue_type}" + (f": {caption.strip()}" if caption else ""),
                "location_text": self._location_text(caption),
            }
        )


def get_vision_provider() -> VisionProvider:
    s = get_settings()
    if s.vision_provider == "claude" and s.anthropic_api_key:
        return ClaudeVisionProvider(s.anthropic_api_key, s.claude_vision_model)
    if s.vision_provider == "claude":
        log.warning("VISION_PROVIDER=claude but ANTHROPIC_API_KEY is empty; using mock")
    if s.vision_provider == "openai" and s.openai_api_key:
        return OpenAIVisionProvider(s.openai_api_key, s.vision_model, s.openai_base_url)
    if s.vision_provider == "openai":
        log.warning("VISION_PROVIDER=openai but OPENAI_API_KEY is empty; using mock")
    return MockVisionProvider()
