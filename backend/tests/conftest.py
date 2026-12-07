import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ.update(
    DATABASE_URL=f"sqlite:///{_tmp}/test.db",
    QUEUE_MODE="sync",
    GEOCODER="mock",
    VISION_PROVIDER="mock",
    MEDIA_DIR=f"{_tmp}/media",
    IG_ACCESS_TOKEN="",
    IG_APP_SECRET="",
    IG_VERIFY_TOKEN="test-token",
    EAISER_API_KEY="",
    ENABLE_DEV_ENDPOINTS="true",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services import conversation  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db(monkeypatch):
    Base.metadata.drop_all(engine)
    init_db()

    # No network in tests: pretend every media url downloads as a JPEG.
    def fake_download(url, name):
        return f"{name}.jpg", ("video" if url.endswith(".mp4") else "image")

    monkeypatch.setattr(conversation, "download_media", fake_download)
    monkeypatch.setattr(conversation, "load_images_for_analysis", lambda path, media_type: [b"fake"])
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c
