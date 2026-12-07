# Eaiser Instagram Bot

Residents DM a photo or video of a civic issue (pothole, graffiti, broken streetlight, etc.) to our Instagram account. The bot classifies it, asks where it is, routes it to the right city agency, confirms with the user, and submits it through Eaiser.

MVP coverage: **Fremont, San Jose, Milpitas**.

## How a report flows

```
DM photo/video ─► POST /webhooks/instagram ─► stored in instagram_events ─► Redis (RQ) ─► worker
                                                                                          │
   download media (IG CDN urls expire) ◄──────────────────────────────────────────────────┘
   video? extract a frame every 3s (ffmpeg)
   vision model ─► issue_type, severity, confidence, description, location_text (from caption)
        │
        ├─ caption has a location that geocodes?  ─► yes ─► route
        └─ no ─► "Thanks for reporting this! Where is this issue located? Share a pin 📍 or type the address"
                    ├─ pin ─► reverse geocode ─► route
                    ├─ text ─► geocode ─► route
                    ├─ not found ─► ask again; after 2 tries ─► needs_location
                    └─ outside coverage ─► "someone on our team will take a look" ─► unsupported_area
   route: (city, issue_type) ─► agency + department
   "Detected: pothole … Agency: Fremont Public Works … Submit report?"  [Yes] [No] [Edit location]
        Yes ─► Eaiser submit_report() ─► "✅ Report submitted. Tracking ID: …"
```

Instagram strips EXIF GPS and doesn't expose location tags on DM'd media, so location always comes from the user: either in their message text or in reply to the bot's question.

Text and photos arrive as separate webhook events. If a user sends text first ("pothole at Mission & Washington") and then the photo within 5 minutes, the text is used as the caption.

## Quick start (Docker)

```bash
cp .env.example .env        # works as-is in mock mode
docker compose up --build
```

- Dashboard: http://localhost:3000 (the **Simulator** tab lets you chat with the bot without Meta)
- API + interactive docs: http://localhost:8000/docs

With no credentials everything runs in mock mode: the vision model classifies by caption keywords, bot replies show in the simulator instead of on Instagram, and Eaiser submissions return `MOCK-XXXXXXXX` tracking ids. Geocoding uses OpenStreetMap Nominatim by default (no key); set `GEOCODER=mock` to work fully offline.

**Try it:** open the Simulator, upload a photo, type "big pothole" and send. Then reply "Mission Blvd & Washington Blvd, Fremont" and tap **Yes**.

## Local development (no Docker)

```bash
# Backend (SQLite + inline jobs, no Postgres/Redis needed)
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
DATABASE_URL=sqlite:///./dev.db QUEUE_MODE=sync .venv/bin/uvicorn app.main:app --reload

# Frontend (proxies /api and /media to :8000)
cd frontend
npm install && npm run dev        # http://localhost:5173

# Tests
cd backend && .venv/bin/python -m pytest
```

For the Postgres + Redis setup, run `docker compose up postgres redis`, then start the API with the default `DATABASE_URL`/`REDIS_URL` and a worker with `rq worker --url redis://localhost:6379/0 default`. Video analysis needs `ffmpeg` on the PATH.

## Configuration

All settings are environment variables; see [`.env.example`](.env.example).

| Variable | Default | Notes |
|---|---|---|
| `VISION_PROVIDER` | `mock` | `claude` uses `ANTHROPIC_API_KEY` + `CLAUDE_VISION_MODEL` (default `claude-opus-5-5`). `openai` uses `OPENAI_API_KEY` + `VISION_MODEL`; `OPENAI_BASE_URL` points it at any OpenAI-compatible provider. |
| `GEOCODER` | `nominatim` | `google` (needs `GOOGLE_MAPS_API_KEY`, much better at intersections), `nominatim`, or `mock`. |
| `IG_ACCESS_TOKEN` | empty | Empty means replies are logged, not sent. |
| `IG_APP_SECRET` | empty | Set in production: enables `X-Hub-Signature-256` verification. |
| `EAISER_API_URL` / `EAISER_API_KEY` | empty | Empty means mock submissions. |
| `REPORT_INFO_URL` | empty | Link in the "reported it" message, e.g. `https://example.com/reports/{tracking_id}`. Empty means no link. |
| `QUEUE_MODE` | `redis` | `sync` runs jobs inline (tests / local dev). |
| `ENABLE_DEV_ENDPOINTS` | `true` | **Set `false` in production** (disables `/api/dev/*`). |
| `MAX_LOCATION_ATTEMPTS` | `2` | Failed location replies before giving up. |

## Connecting a real Instagram account

1. Convert the Instagram account to a **Business** or **Creator** account.
2. Create a Meta app with the **Instagram API with Instagram Login** product, and generate an access token for the account with `instagram_business_basic` and `instagram_business_manage_messages`.
3. Expose the API publicly (e.g. `ngrok http 8000`) and set `PUBLIC_BASE_URL` to that URL.
4. In the app's webhook settings, set the callback URL to `https://<public-url>/webhooks/instagram` and the verify token to your `IG_VERIFY_TOKEN`. Subscribe to `messages` (and optionally `mentions`).
5. Set `IG_ACCESS_TOKEN`, `IG_APP_SECRET`, and `IG_ACCOUNT_ID` in `.env`.
6. Messaging users other than app testers requires **Meta App Review** (Advanced Access for messaging).

Platform constraints to know about:
- **24-hour window**: the bot can only reply within 24h of the user's last message. The flow is conversational, so this is normally fine.
- **Story mentions** (someone tags us in their story) arrive as DMs with a `story_mention` attachment and go through the normal flow.
- **Feed @mentions** can't be answered by DM, so they're analyzed and saved as `pending_review` for an admin to submit from the dashboard.
- **Location pins**: the parser reads Messenger-style `payload.coordinates`. If Instagram doesn't deliver pin coordinates to the webhook, users can still type the address; verify this once a real account is connected.

## API

Interactive docs (OpenAPI) at `/docs`.

### Webhooks

| Method | Path | Description |
|---|---|---|
| `GET` | `/webhooks/instagram` | Meta verification. Echoes `hub.challenge` when `hub.verify_token` matches. |
| `POST` | `/webhooks/instagram` | Receives DMs and mentions. Verifies the signature, stores each event (deduped by message id), queues it, and returns immediately. |

### Admin (used by the dashboard)

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/reports?status=&city=&issue_type=&limit=&offset=` | List reports, newest first. Returns `{items, total}`. |
| `GET` | `/api/reports/{id}` | Report with its conversation transcript. |
| `PATCH` | `/api/reports/{id}` | Correct `issue_type`, `severity`, `description`, `address` (re-geocoded), or `status`. Changing issue type or address re-runs routing. |
| `POST` | `/api/reports/{id}/submit` | Submit to Eaiser manually (for `pending_review`, `needs_location`, or `failed` reports). |
| `GET` | `/api/stats` | Counts by status, issue type, and city. |

### Dev only (`ENABLE_DEV_ENDPOINTS=true`)

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/dev/simulate` | Fake an inbound DM. Body: `{sender_id, text?, media_url?, media_type?, quick_reply_payload?, latitude?, longitude?}` |
| `POST` | `/api/dev/upload` | Upload a photo/video (multipart `file`) and get a url to pass as `media_url`. |
| `GET` | `/api/dev/conversation/{sender_id}` | Transcript, including the bot's replies in mock mode. |
| `DELETE` | `/api/dev/conversation/{sender_id}` | Reset that user's chat state. |

### Report statuses

`analyzing` → `awaiting_location` → `awaiting_confirmation` → `submitted`

Other end states: `cancelled` (user said no), `abandoned` (user sent a new photo mid-flow), `needs_location` (location couldn't be resolved), `unsupported_area` (outside covered cities), `pending_review` (from a feed mention), `failed` (media or submission error).

## Project layout

```
backend/app/
  main.py                 FastAPI app, routers, /media static files
  config.py               env settings
  models.py               reports, locations, agencies, conversations, instagram_events, message_log
  seed.py                 agency routing table (add cities here)
  queue.py                RQ enqueue (or inline in sync mode)
  workers/tasks.py        job entry point
  api/webhooks.py         Meta webhook
  api/reports.py          admin API
  api/dev.py              simulator endpoints
  services/conversation.py  the DM state machine
  services/vision.py      VisionProvider: Claude, OpenAI-compatible, mock
  services/media.py       media download, ffmpeg frame extraction
  services/geocoding.py   Google / Nominatim / mock + cache
  services/jurisdiction.py  (city, issue_type) -> agency
  services/eaiser.py      submit_report() (real or mock)
  services/instagram.py   webhook parsing, signature check, send API
frontend/src/
  pages/Reports.jsx       report table, filters, stats
  components/ReportDetail.jsx  media, AI result, routing, transcript, admin edits
  pages/Simulator.jsx     fake Instagram DM thread
```

## Adding a city

Add an entry to `AGENCIES` in `backend/app/seed.py` with a mapping for each issue type plus an `"other"` fallback, then restart the API (missing rows are inserted on startup; existing rows aren't overwritten). If the geocoder spells the city differently, add it to `CITY_ALIASES` in `services/jurisdiction.py`.

The department names in the seed data are best-effort and should be checked with each city before launch.

## Known MVP limitations

- **Run one worker.** The conversation relies on each user's messages being processed in order.
- **No dashboard auth.** Put it behind a VPN or auth proxy, or add auth, before exposing it.
- **No migrations.** Tables are created on startup with `create_all`. Add Alembic before the schema starts changing in production.
- **Eaiser payload shape is a placeholder** until the real API spec is available (`services/eaiser.py`).
- **One attachment per message.** Only the first photo or video in a DM is analyzed.
- **Nominatim is weak at intersections.** It falls back to the first street name. Use `GEOCODER=google` for production.
