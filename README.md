# Terrón

**Llama y tu suelo te dice qué le pasa.**

Terrón is a Spanish-first soil-compaction triage hotline for home gardeners,
urban growers, and small farmers who do not have an agronomist nearby. A caller
answers three short questions, can be guided through a screwdriver field test,
and can request a concise three-step plan by SMS. There is no app or login.
Terrón provides general information, not a professional agronomic diagnosis.

## Status and access

- **Stage:** working local project; not deployed or submitted.
- **Public repository:** `TODO_REPOSITORY_URL`
- **Demo video (YouTube):** `TODO_YOUTUBE_URL`
- **Devpost:** prepared in [docs/DEVPOST.md](docs/DEVPOST.md); not submitted.
- **Judge phone number:** `TODO_PHONE_NUMBER`
- **Twilio path in this build:** Conversation Relay. No live call has been run.
- **Trial caveat:** the current Twilio rules say Conversation Relay is not
  available on trial accounts. Current trial documentation also says custom
  SMS bodies are not supported. Do not claim a working judge phone number or
  SMS delivery until an eligible account has actually passed an end-to-end
  call test. Terrón does not purchase or assume paid access.

## How it uses Twilio

Twilio Programmable Voice sends a signed webhook to `/voice`. Terrón returns
TwiML that connects the call to Twilio Conversation Relay. Relay handles
speech recognition, speech synthesis, and interruption signaling; the FastAPI
WebSocket at `/ws` runs the Spanish triage conversation and invokes the
configured Gemini model. After explicit caller consent and spoken confirmation
of the caller's own number, the Twilio Messages API can send the fixed action
plan.

## Run locally

Requirements: Python 3.10+ and a publicly reachable HTTPS/WSS URL for Twilio
webhooks. A free Cloudflare Tunnel can expose a local server; no tunnel or
telephony account is included in this repository.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Fill `.env` using values from your own accounts. Keep secrets out of source
control and submission text.

```dotenv
PUBLIC_BASE_URL=https://your-public-host.example
TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=
TWILIO_PHONE_NUMBER=
GEMINI_API_KEY=
GEMINI_MODEL=
VOICE_RATE_LIMIT_PER_MINUTE=5
```

`GEMINI_MODEL` is deliberately not preselected: model availability, free quota,
and terms change. Check the current [Gemini API pricing and free-tier
terms](https://aistudio.google.com/docs/pricing) before choosing a model. The
Google AI Studio free tier currently lists free token input/output for limited
model access, but quotas and model access vary.

Start the app:

```bash
uvicorn app.server:app --host 0.0.0.0 --port 8000
```

Configure your Twilio phone number's incoming Voice webhook to
`https://your-public-host.example/voice` using HTTP POST. The public base URL
must match the external HTTPS origin exactly so Twilio signature validation
works. The application also validates the `X-Twilio-Signature` on the Relay
WebSocket handshake.

Run tests:

```bash
pytest
```

## Privacy and safety

- Conversation history and caller number exist in process memory for one
  active call only; no transcripts or phone numbers are written to disk.
- Transcribed caller messages are sent to the configured Gemini API for
  responses. Review that provider's current data-use terms and disclose this
  processing before opening the hotline to callers.
- Phone numbers are not included in application log messages.
- SMS is gated on an explicit affirmative answer and an affirmative read-back
  confirmation of the number received in Twilio's call setup.
- The recipient must exactly match that call's caller ID in E.164 format.
- SMS contents are fixed and under 160 characters; model-generated SMS text is
  rejected. At most one SMS attempt is made per call to avoid duplicate texts.
  Trial accounts may reject custom SMS bodies.
- The `/voice` webhook is signature-validated and rate-limited per source IP
  in this process. Configure an additional edge rate limit for a public
  deployment; in-memory limits reset on restart and do not coordinate across
  replicas.
- Soil advice is generic. The agent does not recommend chemicals, guarantee
  yield, or claim to be a licensed agronomist.

## Hackathon materials

- [Architecture write-up](docs/ARCHITECTURE.md)
- [Devpost submission draft](docs/DEVPOST.md)
- [Demo script](docs/DEMO_SCRIPT.md)
- Architecture diagram: [docs/architecture.png](docs/architecture.png)

Build dates, repository publication, Twilio account status, call testing,
video publication, and Devpost submission must be completed and verified by a
human before claiming this is a submitted or working public hotline.

## License

[MIT](LICENSE)
