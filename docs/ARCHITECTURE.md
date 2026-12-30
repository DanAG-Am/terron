# Terrón architecture

```text
Caller
  │ PSTN call
  ▼
Twilio number ──signed HTTP POST──► FastAPI /voice
                                        │ TwiML Connect
                                        ▼
                               Twilio Conversation Relay
                        speech recognition / TTS / barge-in
                                        │ signed WSS messages
                                        ▼
                                   FastAPI /ws
                                    │       │
                          Gemini API       ├── soil_test_guide()
                                            │
                                            └── send_plan_sms()
                                                  │ caller-only guard
                                                  ▼
                                        Twilio Messages API
                                                  │
                                                  ▼
                                          Caller receives plan
```

`/voice` verifies Twilio's request signature, applies a per-source rate limit,
and returns TwiML that routes the call to a `wss://` Conversation Relay URL.
`/ws` validates the Relay handshake signature, stores conversation history only
in call-scoped memory, sends final caller transcripts to the configured Gemini
model, and converts tool calls into either a local soil-test guide or a guarded
SMS request. Transcribed caller messages are sent to the configured Gemini
model for inference; phone numbers are not included in those model requests.

Conversation Relay performs speech-to-text, text-to-speech, and turn-taking.
The WebSocket handler cancels model work when Relay reports an interruption.
Brief progress speech is sent before tool work so the caller is not left waiting
through multiple model requests.
The model has a 2.5-second request timeout; Terrón speaks a brief wait message
and retries once, then offers the caller a chance to call again and ends the
session gracefully if the second attempt fails.

The SMS guard requires explicit permission and a spoken confirmation of the
call's caller ID. The destination must be the same E.164 number from the
current setup event. The content is fixed, generic, and shorter than 160
characters. At most one send attempt occurs per call to prevent duplicates.
No transcript or phone number is persisted to disk.

## External setup and limitations

The server needs an HTTPS/WSS public origin and the corresponding Twilio and
Gemini environment variables. Twilio's current official trial documentation
says Conversation Relay is not available on trial accounts and custom SMS
bodies are not supported on trial accounts. Therefore a trial account alone
cannot demonstrate the complete intended flow. No paid service is assumed;
confirm current account eligibility, model access, and quotas before deployment.

The in-process rate limiter is suitable for a single-instance prototype only.
Use a trusted edge rate limit or shared limiter before scaling horizontally.
