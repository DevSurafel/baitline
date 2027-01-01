# Decisions

One line each: the decision, why, and how to change it. Sources were read on 23 December 2026.

## Decisions that differ from the original brief

| Decision | Why | To change it |
| --- | --- | --- |
| **On Twilio, Telnyx, WhatsApp and Telegram the persona says at the start that it is an AI.** The brief wanted it never to reveal this | The same brief requires staying inside provider policies, and their terms bar misleading AI voices, identities or bots ([Telnyx](https://telnyx.com/acceptable-use-policy), [Twilio](https://www.twilio.com/en-us/legal/aup), [WhatsApp](https://whatsappbusiness.com/policy/), [Telegram](https://telegram.org/tos/bot-developers)). EU law adds its own duty from August 2026 | Get written permission and set `BAITLINE_PROVIDER_PERMISSIONS`; see `src/baitline/policy.py` |
| Asked "are you a bot?" in character, the persona dodges the question but never claims to be human | A dodge keeps the character. A flat lie is the clearest breach of disclosure laws | `CLAIMS_HUMAN` in `safety/content.py` |
| Forwarded emails and messages are analysed but never answered | The scammer contacted the user, not Baitline, so writing to them would be starting contact | None on purpose |
| "Listen in" is a live transcript, not live audio | The brief allows either. Reading along works the same on every channel and needs no extra audio stream | Add an audio tap in `voice/pipeline.py` |
| "One tap" forwarding is left to the phone's own call forwarding | It needs a mobile app, which is on the roadmap | Roadmap |
| ScamBuster is described as released, under MIT | The brief said "announced". It was [released at Black Hat in August 2026](https://meshworld.in/blog/ai/security/scambuster-ai-phishing-defense-black-hat-2026/) | README |
| UK reports go to "Report Fraud" | It [replaced Action Fraud](https://www.gov.uk/government/news/report-fraud-new-service-from-city-of-london-police) on 4 December 2025 | `sharing/templates.py` |

## Safety

| Decision | Why | To change it |
| --- | --- | --- |
| Messages need a one-time permit tied to one recipient and one exact text | It makes "inbound only" and "only checked text" properties of the code, not habits | `safety/outbound.py` |
| One reply per inbound message | No follow-up nagging, and it rules out mail loops | `OutboundGuard.permit` |
| Card numbers, codes and identity numbers are never repeated, even if the scammer said them first | They may hold a real victim's details, and a "yes, that's right" would confirm them | `safety/realdata.py` |
| Links are repeated only inside a question | The persona may check a link's spelling but must not send anyone to it | `safety/realdata.py` |
| Fake cards fail the Luhn check; routing numbers fail the ABA checksum; IBANs fail mod-97 | Numbers like that cannot be real accounts | `canary.py` |
| Fake phone numbers use [555-0100 to 555-0199](https://www.nanpa.com/numbering/555-line-numbers) and [Ofcom's drama range](https://www.ofcom.org.uk/phones-and-broadband/phone-numbers/numbers-for-drama) | Reserved, so nobody owns them | `canary.py` |
| Fake SSNs start with 000 and emails default to example.com | SSA does not issue area 000; example.com is [reserved](https://www.rfc-editor.org/rfc/rfc2606) | `BAITLINE_CANARY_EMAIL_DOMAIN` |
| Email is answered only when the sender was authenticated | Scammers put innocent people in the From line, and a reply would reach the victim | `BAITLINE_EMAIL_REQUIRE_AUTH` |
| Replies go to the From address, never to Reply-To | The same reason | `channels/email.py` |
| "Wrong number" ends the chat, although romance scams often open that way | Letting a scammer go costs less than baiting a real person | `safety/victim.py` |
| No sign of a scam after 6 messages ends the chat politely | The other side may be an ordinary person | `BAITLINE_NO_SIGNAL_TURNS` |
| Coerced scam workers are flagged as urgent | Many people in scam compounds are trafficking victims | `safety/victim.py` |
| Profanity comes from [better-profanity](https://pypi.org/project/better-profanity/) 0.7.0 (MIT) plus our own rules | A maintained word list, with everyday words such as "organ" allowed again | `safety/content.py` |
| Personas in other languages use only their written lines | The filters understand English only, so model text could slip through | Extend the filters, then `Persona.scripted_only` |

## Engine and voice

| Decision | Why | To change it |
| --- | --- | --- |
| [Pipecat](https://docs.pipecat.ai) 1.x, not LiveKit | Its Twilio and Telnyx serializers and local speech services fit, and it is BSD-2-Clause. It also avoids LiveKit's separately licensed turn detector | `voice/pipeline.py` |
| The state machine picks the tactic and the model only words it | Predictable, testable, and works without a model | `engine/state_machine.py` |
| What the other side just said (install this, buy a gift card, call this number) wins over the state's own tactics, and the persona never asks for a detail it already has | In the first live chat she ignored the gift card and asked for a name she had been given | `REACTIONS` in `engine/state_machine.py` |
| Claude has its own client, and writes only in chats that open with the AI disclosure | Its [OpenAI-compatible layer](https://platform.claude.com/docs/en/cli-sdks-libraries/libraries/openai-sdk) is not meant for production and current models reject our temperature. The [usage policy](https://www.anthropic.com/legal/aup) requires disclosure. Also read: [structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs/raw-json-schema), [effort](https://platform.claude.com/docs/en/build-with-claude/effort), [keys](https://platform.claude.com/docs/en/manage-claude/api-keys) | `Claude` in `llm.py` |
| Invented scam sites in tests, scenarios and pictures end in `.example`, and phone numbers use 555-01xx | Both are reserved, so an innocent owner is never shown as a scammer | `_tld` in `intel/extract.py` accepts `.example` |
| The access log leaves out query strings | Meta sends the webhook verify token in one | `hide_query` in `cli.py` |
| "scripted" mode needs no model and is the default | A new user can try everything in a minute, free. It is also the fallback when a reply is blocked | `BAITLINE_LLM_PROVIDER` |
| Any OpenAI-compatible endpoint, no vendor SDKs | Covers Ollama, vLLM, llama.cpp and most cloud APIs with one small client | `llm.py` |
| On calls, a reply that takes over 6 seconds is replaced by a prepared line | Silence ends calls | `BAITLINE_VOICE_REPLY_TIMEOUT_S` |
| Piper is the default voice, not Kokoro | On a CPU it answers in 1.2 s instead of 3.0 s (see `eval/RESULTS.md`). Kokoro sounds more natural and suits a GPU | `BAITLINE_TTS_PROVIDER` |
| Messages that try to steer the model never reach it; a prepared line answers | In simulations a small model gave in to some of them | `INJECTION` in `engine/state_machine.py` |
| Background sounds are generated by code | Nothing to license | `voice/ambience.py` |
| One server process | Call tokens and the call registry are in memory | Would need Redis |
| No Redis | One process does not need a queue | Same |
| Tables are created at start, without a migration tool | Simple for 0.x. The first release that changes a table must add Alembic | `db.py` |

## Intelligence and sharing

| Decision | Why | To change it |
| --- | --- | --- |
| By default a person must approve every indicator. Repeated sightings alone are not enough | Somebody could call from three numbers to get an innocent domain published | `BAITLINE_REVIEW_MODE=either` |
| Sightings from one counterpart count once | The same reason | `intel/confidence.py` |
| Public output is an allow-list: scam domains and checksum-valid crypto addresses, plus patterns seen three times or more | New indicator types stay private until someone decides otherwise | `PUBLIC_TYPES` in `sharing/feed.py` |
| Well-known legitimate sites are never exported as scam domains | Scammers mention them all the time | `benign_domains` in `taxonomy/names.yaml` |
| A model may only add app, name, handle, payment app and gift card indicators, each with a quote we can find in the transcript | Numbers and addresses need checksums, not guesses | `LLM_TYPES` in `intel/extract.py` |
| Text chats count at most 5 minutes per reply as wasted time | We cannot know what the scammer did between messages. It is labelled as an estimate | `TEXT_GAP_CAP_S` in `intel/report.py` |
| Clustering uses a small hashing embedding by default, or [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) (Apache-2.0) through fastembed | The default needs no download. Thresholds (0.55 and 0.80) were chosen on the five made-up scripts in `tests/test_cluster.py`, so expect to tune them | `BAITLINE_EMBEDDINGS`, `THRESHOLD` |
| STIX uses a custom `x-baitline-crypto-address` object | [STIX 2.1](https://docs.oasis-open.org/cti/stix/v2.1/os/stix-v2.1-os.html) has no crypto address type | `sharing/feed.py` |
| Exports are signed with Ed25519 | Recipients can check the origin with one public key | `sharing/trusted.py` |
| Chainabuse calls happen only on a button press | A standard key has [10 calls a month](https://docs.trmlabs.com/guides/chainabuse/getting-started-2-1) | `sharing/chainabuse.py` |

## Clips

| Decision | Why | To change it |
| --- | --- | --- |
| Clip audio is an allow-list: silent unless a turn has timing and nothing was masked in it | A mistake then costs a joke, not somebody's phone number | `safe_audio` in `highlights/render.py` |
| A turn with a masked detail is beeped for its whole length | Word timings from speech recognition are not reliable enough to cut inside a sentence | Same |
| A person must mark the conversation as a scam before any clip | "Never real victims" cannot be left to a detector | `check_allowed` |

## API documentation used

- Twilio: [media stream messages](https://www.twilio.com/docs/voice/media-streams/websocket-messages), [`<Stream>`](https://www.twilio.com/docs/voice/twiml/stream), [webhook signatures](https://www.twilio.com/docs/usage/webhooks/webhooks-security)
- Telnyx: [media streaming](https://developers.telnyx.com/docs/voice/programmable-voice/media-streaming), [answer](https://developers.telnyx.com/api-reference/call-commands/answer-call), [reject](https://developers.telnyx.com/api-reference/call-commands/reject-a-call), [message webhooks](https://developers.telnyx.com/docs/messaging/messages/receiving-webhooks), [send a message](https://developers.telnyx.com/docs/messaging/messages/send-message)
- WhatsApp: [sending messages](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages), [webhook signatures](https://developers.facebook.com/docs/graph-api/webhooks/getting-started)
- Telegram: [Bot API](https://core.telegram.org/bots/api)
- Chainabuse: [get reports](https://docs.trmlabs.com/api/chainabuse/reports/get-reports), [contribute reports](https://docs.trmlabs.com/api/chainabuse/reports/contribute-reports), [authentication](https://docs.trmlabs.com/guides/chainabuse/getting-started)
- Reporting bodies: [FTC](https://reportfraud.ftc.gov/), [IC3](https://www.ic3.gov/), [Report Fraud](https://www.reportfraud.police.uk/news/report-fraud-service-goes-live/), [Scamwatch](https://www.scamwatch.gov.au/report-a-scam), [ReportCyber](https://www.cyber.gov.au/report-and-recover/report). Some of these sites block automated visits, so open each link once yourself. The ReportCyber address in particular could not be loaded from our build machine

## Licences

- Piper is GPL-3.0-or-later, which can be combined with AGPL-3.0 code. It is installed only with the `voice` extra.
- Code: **AGPL-3.0-only**, so that anyone who runs a modified public service shares their changes. Personas, taxonomies and docs: **CC BY 4.0**.
