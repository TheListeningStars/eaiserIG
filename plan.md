You are a senior full-stack engineer building an MVP for a civic reporting automation platform.

## Product Goal

Build an AI bot that receives Instagram photos/videos of civic issues (potholes, graffiti, broken streetlights, trash, flooding, damaged infrastructure, etc.), analyzes the issue, extracts location information, determines the correct government agency, and submits the report through the Eaiser.ai backend.

The user experience should be:

1. A resident sees a civic problem.
2. They send a photo/video to our Instagram account or tag our account.
3. The bot automatically analyzes the media.
4. The bot identifies:
   - what the issue is
   - severity
   - location
   - responsible government agency
5. The report is submitted automatically.
6. The user receives confirmation.

The key insight is that people already report problems through social media. We convert informal complaints into structured government service requests.

---

# Architecture

Build this as a modular backend.

## Tech Stack

Backend:
- Python FastAPI
- PostgreSQL database
- Redis queue for background processing

AI:
- Vision language model API for image/video understanding
- Use OpenAI API abstraction but make the model provider configurable

Maps:
- Geocoding API abstraction
- Convert Instagram locations into latitude/longitude
- Determine jurisdiction

Government routing:
- Eaiser.ai integration layer

Instagram:
- Meta Instagram Graph API webhook integration

---

# Core Workflow

## 1. Instagram Webhook Receiver

Create:

```
POST /webhooks/instagram
```

It should receive:
- incoming messages
- media IDs
- sender ID
- captions
- Instagram location information if available

Store the event in the database.

Do not process synchronously.

Push processing jobs into Redis.

---

# 2. Media Processing Pipeline

Create a worker that:

Input:
- image/video URL
- caption
- location metadata

Output:

```json
{
  "issue_type": "pothole",
  "confidence": 0.94,
  "severity": "high",
  "description": "Large pothole in roadway causing potential hazard",
  "needs_confirmation": false
}
```

Supported categories:

- pothole
- graffiti
- illegal dumping
- broken streetlight
- damaged traffic sign
- sidewalk damage
- flooding
- fallen tree
- abandoned vehicle
- other

For videos:
- extract frames every few seconds
- analyze multiple frames
- combine results

---

# 3. Location Extraction System

Location always comes from the user. Instagram strips EXIF GPS and doesn't expose location tags on DM'd media, so we don't rely on either.

## Path A: Location in the message text
If the user's caption or accompanying text includes a location (address, intersection, landmark, e.g. "pothole at Mission Blvd & Washington, Fremont"), extract it from the text and geocode it. If it geocodes cleanly to a supported city, skip asking.

## Path B: Chatbot asks for it
If no usable location is in the text, reply:

"Thanks for reporting this! Where is this issue located? You can share a location pin, or just type the address or nearest intersection."

Then wait for the user's next message in that conversation:
- Location pin: use its coordinates directly (if the Instagram webhook delivers pin coordinates; otherwise fall back to the pin's place name/text)
- Typed text: geocode it

If geocoding fails or is ambiguous, ask again with a hint ("I couldn't find that. Could you add a cross street or city?"). After 2 failed attempts, save the report as `needs_location` for admin review.

Track conversation state per user (`awaiting_location`, `awaiting_confirmation`) so the reply is matched to the right pending report.

---

# 4. Jurisdiction Engine

Create a routing module.

Input:

```json
{
"latitude":37.5,
"longitude":-121.9,
"issue_type":"pothole"
}
```

Output:

```json
{
"agency":"Fremont Public Works",
"department":"Street Maintenance",
"submission_method":"eaiser"
}
```

For MVP support:

- Fremont, CA
- San Jose, CA
- Milpitas, CA

Make this extensible.

---

# 5. Eaiser Integration

Create:

```
services/eaiser.py
```

with:

```python
submit_report(
    issue_type,
    description,
    location,
    image_url,
    agency
)
```

Return:

```json
{
"success":true,
"tracking_id":"ABC123"
}
```

If API credentials are unavailable, create a mock implementation.

---

# 6. User Confirmation

After processing:

Send Instagram reply:

Example:

"Detected: pothole

Location:
Mission Blvd, Fremont

Agency:
Fremont Public Works

Submit report?"

Buttons:

YES
NO
EDIT LOCATION

After confirmation submit.

---

# Database Schema

Create tables:

## reports

```
id
instagram_user_id
media_url
issue_type
severity
confidence
latitude
longitude
address
agency
status
tracking_id
created_at
```

## locations

```
id
instagram_location_id
name
latitude
longitude
jurisdiction
```

## agencies

```
id
city
issue_type
agency_name
submission_method
```

---

# Frontend

Create a minimal admin dashboard.

Features:

- view submitted reports
- see image/video
- see AI classification
- see agency routing
- see submission status

Use:
- React
- Tailwind

---

# Important Engineering Requirements

1. Write clean modular code.
2. Include environment variables.
3. Include Docker setup.
4. Include README with setup instructions.
5. Include API documentation.
6. Add error handling.
7. Mock external APIs where credentials are unavailable.
8. Prioritize a working MVP over perfect production code.

---

# Deliverables

Generate:

1. Backend FastAPI application
2. Database models
3. Instagram webhook handler
4. AI processing pipeline
5. Location extraction module
6. Jurisdiction routing module
7. Eaiser API integration
8. React dashboard
9. Docker compose
10. README

Start by creating the project structure, then implement each module.