import hashlib
import hmac
import json

from app.config import get_settings

USER = "user_1"


def send(client, **kwargs):
    r = client.post("/api/dev/simulate", json={"sender_id": USER, **kwargs})
    assert r.status_code == 200, r.text


def last_bot_message(client) -> dict:
    log = client.get(f"/api/dev/conversation/{USER}").json()
    return [m for m in log if m["direction"] == "out"][-1]


def latest_report(client) -> dict:
    return client.get("/api/reports").json()["items"][0]


def test_photo_then_typed_location_then_confirm(client):
    send(client, media_url="https://cdn.example/pothole.jpg", text="huge pothole here")
    assert "Where is this issue located" in last_bot_message(client)["text"]
    assert latest_report(client)["status"] == "awaiting_location"

    send(client, text="Mission Blvd & Washington Blvd, Fremont")
    msg = last_bot_message(client)
    assert "Detected: pothole" in msg["text"]
    assert "Fremont Public Works" in msg["text"]
    assert [q["payload"] for q in msg["quick_replies"]] == ["CONFIRM_YES", "CONFIRM_NO", "EDIT_LOCATION"]
    report = latest_report(client)
    assert report["status"] == "awaiting_confirmation"
    assert report["severity"] == "high"
    assert report["department"] == "Street Maintenance"

    send(client, quick_reply_payload="CONFIRM_YES")
    report = latest_report(client)
    assert report["status"] == "submitted"
    assert report["tracking_id"].startswith("MOCK-")
    text = last_bot_message(client)["text"]
    assert "This is a pothole. I reported it to Fremont Public Works (Street Maintenance)" in text
    assert "Tracking ID" in text


def test_submitted_message_includes_info_link(client):
    get_settings().report_info_url = "https://example.com/reports/{tracking_id}"
    try:
        send(client, media_url="https://cdn.example/g.jpg", text="graffiti on the wall at Santana Row")
        send(client, quick_reply_payload="CONFIRM_YES")
    finally:
        get_settings().report_info_url = ""
    text = last_bot_message(client)["text"]
    assert "This is graffiti." in text
    assert f"More info: https://example.com/reports/{latest_report(client)['tracking_id']}" in text


def test_location_in_caption_skips_question(client):
    send(client, media_url="https://cdn.example/g.jpg", text="graffiti on the wall at Santana Row")
    report = latest_report(client)
    assert report["status"] == "awaiting_confirmation"
    assert report["city"] == "San Jose"
    assert report["location_source"] == "caption"
    assert "Anti-Graffiti" in report["department"]


def test_text_before_photo_is_used_as_caption(client):
    send(client, text="trash dumped near the Great Mall")
    send(client, media_url="https://cdn.example/trash.jpg")
    report = latest_report(client)
    assert report["issue_type"] == "illegal dumping"
    assert report["city"] == "Milpitas"
    assert report["status"] == "awaiting_confirmation"


def test_location_pin(client):
    send(client, media_url="https://cdn.example/light.jpg", text="streetlight out")
    send(client, latitude=37.4323, longitude=-121.8996)
    report = latest_report(client)
    assert report["status"] == "awaiting_confirmation"
    assert report["city"] == "Milpitas"
    assert report["location_source"] == "pin"


def test_unknown_location_retries_then_gives_up(client):
    send(client, media_url="https://cdn.example/p.jpg", text="pothole")
    send(client, text="somewhere over the rainbow")
    assert "couldn't find" in last_bot_message(client)["text"]
    assert latest_report(client)["status"] == "awaiting_location"
    send(client, text="still nowhere")
    assert latest_report(client)["status"] == "needs_location"
    # Conversation is idle again: new text gets the help message
    send(client, text="hello")
    assert "Send me a photo" in last_bot_message(client)["text"]


def test_unsupported_city(client):
    send(client, media_url="https://cdn.example/p.jpg", text="pothole")
    send(client, text="Broadway, Oakland")
    text = last_bot_message(client)["text"]
    assert "Oakland isn't one of the cities we've rolled out in" in text
    assert "someone on our team will take a look" in text
    assert latest_report(client)["status"] == "unsupported_area"


def test_edit_location_and_cancel(client):
    send(client, media_url="https://cdn.example/p.jpg", text="pothole at Mission Blvd, Fremont")
    send(client, quick_reply_payload="EDIT_LOCATION")
    assert latest_report(client)["status"] == "awaiting_location"
    send(client, text="Santana Row, San Jose")
    report = latest_report(client)
    assert report["city"] == "San Jose"
    assert report["agency"] == "San Jose Department of Transportation"
    send(client, text="no")
    assert latest_report(client)["status"] == "cancelled"


def test_new_photo_abandons_pending_report(client):
    send(client, media_url="https://cdn.example/1.jpg", text="pothole")
    send(client, media_url="https://cdn.example/2.jpg", text="graffiti")
    items = client.get("/api/reports").json()["items"]
    assert [r["status"] for r in items] == ["awaiting_location", "abandoned"]


def test_admin_patch_and_submit(client):
    send(client, media_url="https://cdn.example/p.jpg", text="pothole")
    send(client, text="x")
    send(client, text="y")
    report = latest_report(client)
    assert report["status"] == "needs_location"

    r = client.patch(f"/api/reports/{report['id']}", json={"address": "Mission Blvd, Fremont"})
    assert r.status_code == 200
    assert r.json()["agency"] == "Fremont Public Works"
    r = client.post(f"/api/reports/{report['id']}/submit")
    assert r.status_code == 200
    assert r.json()["status"] == "submitted"

    stats = client.get("/api/stats").json()
    assert stats["by_status"]["submitted"] == 1


def test_webhook_verification(client):
    ok = client.get("/webhooks/instagram", params={"hub.mode": "subscribe", "hub.verify_token": "test-token", "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    bad = client.get("/webhooks/instagram", params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "42"})
    assert bad.status_code == 403


def test_webhook_signature_and_dedupe(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "ig_app_secret", "shh")
    body = json.dumps({
        "object": "instagram",
        "entry": [{"messaging": [{"sender": {"id": USER}, "message": {"mid": "m1", "text": "hi"}}]}],
    }).encode()
    sig = "sha256=" + hmac.new(b"shh", body, hashlib.sha256).hexdigest()

    assert client.post("/webhooks/instagram", content=body, headers={"X-Hub-Signature-256": "sha256=bad"}).status_code == 401
    r1 = client.post("/webhooks/instagram", content=body, headers={"X-Hub-Signature-256": sig})
    r2 = client.post("/webhooks/instagram", content=body, headers={"X-Hub-Signature-256": sig})
    assert r1.json()["queued"] == 1
    assert r2.json()["queued"] == 0
