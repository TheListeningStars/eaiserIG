"""Download IG media (CDN urls expire, so we keep our own copy) and extract video frames."""

import logging
import mimetypes
import subprocess
import tempfile
from pathlib import Path

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)

MAX_MEDIA_BYTES = 100 * 1024 * 1024
USER_AGENT = "eaiser-ig-bot/0.1"


def _local_media_path(url: str) -> Path | None:
    """Urls pointing at our own /media/ (simulator uploads) are read from disk, so the worker
    doesn't need to reach PUBLIC_BASE_URL over the network."""
    prefix = f"{get_settings().public_base_url.rstrip('/')}/media/"
    if not url.startswith(prefix):
        return None
    root = media_root().resolve()
    path = (root / url.removeprefix(prefix).split("?")[0]).resolve()
    return path if path.is_relative_to(root) and path.is_file() else None


class MediaError(Exception):
    pass


def media_root() -> Path:
    root = Path(get_settings().media_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def download_media(url: str, name: str) -> tuple[str, str]:
    """Download to MEDIA_DIR. Returns (relative_path, media_type) where media_type is image|video."""
    if local := _local_media_path(url):
        guessed = mimetypes.guess_type(local.name)[0] or "image/jpeg"
        rel = f"{name}{local.suffix.lower()}"
        (media_root() / rel).write_bytes(local.read_bytes())
        return rel, "video" if guessed.startswith("video/") else "image"
    try:
        with httpx.stream("GET", url, timeout=30, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as resp:
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "").split(";")[0].strip()
            data = bytearray()
            for chunk in resp.iter_bytes():
                data.extend(chunk)
                if len(data) > MAX_MEDIA_BYTES:
                    raise MediaError("Media exceeds size limit")
    except httpx.HTTPError as e:
        raise MediaError(f"Could not download media: {e}") from e

    if content_type.startswith("video/"):
        media_type = "video"
    elif content_type.startswith("image/"):
        media_type = "image"
    else:
        # IG sometimes serves application/octet-stream; fall back to the url extension
        guessed = mimetypes.guess_type(url.split("?")[0])[0] or ""
        media_type = "video" if guessed.startswith("video/") else "image"
        content_type = guessed or ("video/mp4" if media_type == "video" else "image/jpeg")

    ext = mimetypes.guess_extension(content_type) or (".mp4" if media_type == "video" else ".jpg")
    rel = f"{name}{ext}"
    (media_root() / rel).write_bytes(bytes(data))
    return rel, media_type


def extract_frames(video_path: Path, interval_sec: int, max_frames: int) -> list[bytes]:
    """Grab one JPEG frame every `interval_sec` seconds (up to max_frames) using ffmpeg."""
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-i", str(video_path),
            "-vf", f"fps=1/{interval_sec},scale='min(1024,iw)':-2",
            "-frames:v", str(max_frames),
            f"{tmp}/frame_%03d.jpg",
        ]
        try:
            subprocess.run(cmd, check=True, timeout=120, capture_output=True)
        except FileNotFoundError as e:
            raise MediaError("ffmpeg is not installed") from e
        except subprocess.CalledProcessError as e:
            raise MediaError(f"ffmpeg failed: {e.stderr.decode(errors='ignore')[:500]}") from e
        frames = [p.read_bytes() for p in sorted(Path(tmp).glob("frame_*.jpg"))]

    if not frames:
        # Very short clip: take the first frame
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "first.jpg"
            subprocess.run(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video_path), "-frames:v", "1", str(out)],
                check=False, timeout=60, capture_output=True,
            )
            if out.exists():
                frames = [out.read_bytes()]
    if not frames:
        raise MediaError("No frames could be extracted from video")
    return frames


def load_images_for_analysis(rel_path: str, media_type: str) -> list[bytes]:
    s = get_settings()
    path = media_root() / rel_path
    if media_type == "video":
        return extract_frames(path, s.video_frame_interval_sec, s.video_max_frames)
    return [path.read_bytes()]


def public_media_url(rel_path: str | None) -> str | None:
    if not rel_path:
        return None
    return f"{get_settings().public_base_url.rstrip('/')}/media/{rel_path}"
