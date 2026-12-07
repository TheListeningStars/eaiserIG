import json
from types import SimpleNamespace

from app.services.vision import ClaudeVisionProvider, _image_media_type

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 16


class FakeMessages:
    def __init__(self, response):
        self.response = response
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.response


def provider_with(response) -> tuple[ClaudeVisionProvider, FakeMessages]:
    provider = ClaudeVisionProvider(api_key="test", model="claude-opus-5-5")
    messages = FakeMessages(response)
    provider.client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    return provider, messages


def test_image_media_type():
    assert _image_media_type(PNG) == "image/png"
    assert _image_media_type(JPEG) == "image/jpeg"


def test_claude_provider_parses_structured_output():
    result = {
        "issue_type": "pothole",
        "confidence": 0.92,
        "severity": "high",
        "description": "Large pothole in the right lane.",
        "location_text": "Mission Blvd & Washington Blvd, Fremont",
    }
    response = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(result))])
    provider, messages = provider_with(response)

    analysis = provider.analyze([PNG, JPEG], "pothole at Mission & Washington")

    assert analysis.issue_type == "pothole"
    assert analysis.severity == "high"
    assert not analysis.needs_confirmation
    assert analysis.location_text == "Mission Blvd & Washington Blvd, Fremont"
    content = messages.kwargs["messages"][0]["content"]
    assert [c["source"]["media_type"] for c in content if c["type"] == "image"] == ["image/png", "image/jpeg"]
    assert messages.kwargs["output_config"]["format"]["type"] == "json_schema"


def test_claude_provider_refusal_falls_back_to_other():
    response = SimpleNamespace(stop_reason="refusal", stop_details=None, content=[])
    provider, _ = provider_with(response)

    analysis = provider.analyze([JPEG], None)

    assert analysis.issue_type == "other"
    assert analysis.needs_confirmation
