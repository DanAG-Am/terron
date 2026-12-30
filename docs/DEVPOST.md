# Devpost submission draft

This is a draft only. Do not submit until the live call, repository, phone
number, video, eligibility, and account-access items are verified.

- **Project name:** Terrón
- **Tagline:** Llama y tu suelo te dice qué le pasa.
- **Track:** Track 1, Voice AI Agent
- **Public repository:** `TODO_REPOSITORY_URL`
- **Demo video (YouTube):** `TODO_YOUTUBE_URL`
- **Testing access:** `TODO_PHONE_NUMBER` (not provisioned or tested)

## What it does

Terrón is a Spanish-speaking phone hotline for gardeners and small farmers.
Call a number, answer three quick questions, and the agent guides you through a
screwdriver test to check for soil compaction. With permission, it can text a
three-step plan. The intended voice path uses Twilio Conversation Relay, with
a configurable Gemini model for triage and tool calls.

## Who it's for

Home gardeners, urban growers, and small farmers without access to an
agronomist, especially people who prefer a voice call over an app.

## How it uses Twilio

Twilio Programmable Voice and a signed TwiML webhook connect incoming calls to
Conversation Relay for speech recognition, text-to-speech, turn-taking, and
barge-in. The Twilio Messages API is used for the SMS plan after caller consent
and number confirmation.

## What's next

Add more languages, a regional soil knowledge base, and a call-back option.

## Required honesty note

**Current implementation path:** Conversation Relay is implemented in the
repository, but no live Twilio call has been run. The current hackathon rules
say Conversation Relay is unavailable on trial accounts. Trial accounts also
do not support custom SMS message bodies according to current Twilio trial
documentation. The Twilio account and promo-code status are unverified:
`TODO_PROMO_CODE_STATUS`. No paid service has been used by this local build.
Update this note only after verifying the actual account and testing the
deployed call.

## Outstanding human checks

- Publish the repository publicly and ensure the MIT license appears in its
  About section.
- Confirm entrant eligibility, register on Devpost, and accept the rules.
- Request the hackathon promo code if appropriate, before the published
  deadline; a request is not a guarantee.
- Provision a judge-callable number on an eligible account and test an inbound
  call, barge-in, and actual SMS delivery.
- Record and publicly post a demo video under three minutes. Show a live call
  in its first 10–15 seconds, hide third-party logos, and use no copyrighted
  music.
- Replace every `TODO_*` placeholder with verified values.
