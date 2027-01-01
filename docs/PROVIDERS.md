# Providers and their rules

Read on 23 December 2026. Terms change, so read them again before you connect an account. The summaries are ours and are not a substitute for the originals.

## The short version

**Most hosted providers do not allow an AI that hides what it is.** So Baitline discloses the AI by default on these channels. The persona still rambles, stalls and collects information. It just opens with "you're talking to an automated AI assistant" and says so again if asked.

| Channel | Default | Why |
| --- | --- | --- |
| Telnyx (voice, SMS) | Discloses | Its [Acceptable Use Policy](https://telnyx.com/acceptable-use-policy) prohibits AI voices that mislead people into thinking they are speaking with a live human, and AI-generated personas used to falsify identity |
| Twilio (voice, SMS) | Discloses | Its [Acceptable Use Policy](https://www.twilio.com/en-us/legal/aup) prohibits deceptive use and creating a false identity. It has no specific AI clause |
| WhatsApp | Discloses | The [Business Messaging Policy](https://whatsappbusiness.com/policy/) prohibits misleading people about the business, and automated accounts must offer a way to reach a person |
| Telegram | Discloses | The [Bot Developer Terms](https://telegram.org/tos/bot-developers) prohibit bots that misrepresent what they do. Telegram also labels every bot |
| Email | In character | It is your own mailbox. Check your mail host's terms |
| Simulator | In character | Nothing leaves your computer |

### Staying in character

Ask the provider for written permission for "an inbound-only scam-baiting decoy that does not disclose that it is an AI". If they agree, record the reference:

```
BAITLINE_PROVIDER_PERMISSIONS={"twilio": "Support ticket 123456, 5 January 2027"}
```

Baitline writes that reference to the audit log for each conversation. It cannot check that the permission is real, so do not invent one: the account at risk is yours. In EU countries the disclosure stays on even with permission.

Even with disclosure on, ask your provider whether scam-baiting is acceptable. We have not received approval from any provider.

## Setup

Set `BAITLINE_PUBLIC_BASE_URL` to your exact public `https://` address first. Signature checks depend on it.

### Twilio

1. Buy a number and copy the Account SID and Auth Token into `.env`.
2. Voice: set "A call comes in" to `https://YOUR-DOMAIN/webhooks/twilio/voice` (HTTP POST).
3. SMS: set "A message comes in" to `https://YOUR-DOMAIN/webhooks/twilio/sms` (HTTP POST).

Docs: [Media Streams](https://www.twilio.com/docs/voice/media-streams/websocket-messages), [webhook security](https://www.twilio.com/docs/usage/webhooks/webhooks-security). In the US, SMS from local numbers may also need A2P 10DLC registration.

Caller numbers on calls and texts can be faked, and no provider check rules that out completely. A reply to a faked number reaches a stranger, which is one more reason to look at flagged conversations every day.

### Telnyx

1. Buy a number. Copy the API key and the public key (for webhook signatures) into `.env`.
2. Voice: create a Call Control application with the webhook `https://YOUR-DOMAIN/webhooks/telnyx/voice` and assign the number to it.
3. SMS: set the messaging profile's webhook to `https://YOUR-DOMAIN/webhooks/telnyx/sms`.

Docs: [media streaming](https://developers.telnyx.com/docs/voice/programmable-voice/media-streaming), [message webhooks](https://developers.telnyx.com/docs/messaging/messages/receiving-webhooks).

### Telegram

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy the token into `.env`. Baitline fetches messages itself, so no webhook is needed.
2. Describe the bot honestly in its profile, and set a privacy policy.

Scammers must write to the bot first. Bots cannot start chats, and Baitline uses only the official [Bot API](https://core.telegram.org/bots/api), never a user account.

### WhatsApp

1. Create a Meta app with the WhatsApp product. Copy the token, phone number ID and app secret, and choose a verify token.
2. Set the webhook to `https://YOUR-DOMAIN/webhooks/whatsapp` and subscribe to `messages`.
3. Publish the app. Until then Meta delivers only the samples you send from its dashboard, not real messages, not even your own.
4. Set `BAITLINE_WHATSAPP_ESCALATION_CONTACT`, for example an email address. It is added to the first reply.

Baitline sends only free-form replies inside the [24-hour customer service window](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages) and has no code for templates, which are the only way to message somebody first. Service messages have been charged since 1 October 2026, so set `BAITLINE_WHATSAPP_USD_PER_MESSAGE`. People with a WhatsApp username may arrive without a phone number, and are answered through their [business-scoped user ID](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-scoped-user-ids/). WhatsApp is the least suitable channel for a decoy; expect Meta to disagree with this use.

### Email

Use a separate mailbox with IMAP and SMTP. Baitline checks it every minute, answers in the same thread after 5 to 10 minutes, and ignores newsletters, bounces and automatic replies.

Scammers often put an innocent person's address in the From line. So Baitline answers only when your mail host confirmed the sender (SPF, DKIM or DMARC, read from the `Authentication-Results` header). Other mail is analysed and never answered. If your host does not add that header, Baitline will not answer anything; test this with a message from another account. If your host needs an app password, create one.

## Speech and language models

| Part | Local | Licence | Cloud option |
| --- | --- | --- | --- |
| Speech to text | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) with Whisper models | MIT | Deepgram, OpenAI |
| Text to speech | [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) | Apache-2.0 | Deepgram, OpenAI, ElevenLabs |
| Text to speech | [Piper voices](https://huggingface.co/rhasspy/piper-voices) | Repository MIT; each voice has its own model card, so check it | |
| Turn detection | [Smart Turn v3](https://huggingface.co/pipecat-ai/smart-turn-v3) (bundled with Pipecat) | BSD-2-Clause | |
| Voice activity | [Silero VAD](https://github.com/snakers4/silero-vad) (bundled with Pipecat) | MIT | |
| Language model | Any model behind an OpenAI-compatible server, for example [Ollama](https://ollama.com) or vLLM | Depends on the model | Any OpenAI-compatible API |

Use synthetic catalogue voices only. Never clone a real person's voice without documented consent. Telnyx's policy prohibits it too. Read your AI provider's usage policy: some restrict impersonation or deception.

**What has been tested:** the local options ran end to end over a simulated phone line. A live Telegram bot has answered short chats in which the developer played the scammer. WhatsApp received the sample message from Meta's dashboard, but no reply has reached a real phone. The cloud speech services, Twilio, Telnyx and live email have **not** been tried. Their request formats are covered by tests against the official documentation.

## Chainabuse

The [API](https://docs.trmlabs.com/guides/chainabuse/welcome-to-chainabuse-api) needs your own key. A standard key has [10 calls a month](https://docs.trmlabs.com/guides/chainabuse/getting-started-2-1), so Baitline calls it only when you press the button. Screening and reporting are separate switches, both off by default. Reports contain the address or domain, a scam category and one neutral sentence. Transcripts are never sent.
