<h1 align="center"><img src="docs/images/hero.svg" width="100%" alt="Baitline: AI characters that keep scammers talking, and write down what they give away"></h1>

<p align="center"><b>Let AI answer the scammers. Waste their time, collect the evidence, protect real people.</b></p>

<p align="center">
  <a href="https://github.com/DevSurafel/baitline/actions/workflows/ci.yml"><img src="https://github.com/DevSurafel/baitline/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/code-AGPL--3.0-17263a" alt="Code: AGPL-3.0"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.12%20or%203.13-17263a" alt="Python 3.12 or 3.13"></a>
  <a href="#status"><img src="https://img.shields.io/badge/status-early%20release-f6c933" alt="Status: early release"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> &nbsp; <a href="#meet-the-personas">Personas</a> &nbsp; <a href="#safety-rules-enforced-in-code">Safety</a> &nbsp; <a href="#results">Results</a> &nbsp; <a href="#limitations">Limitations</a> &nbsp; <a href="docs/LEGAL.md">Legal checklist</a>
</p>

Baitline is an open-source, self-hosted scambaiter. A scammer calls, texts or emails your bait number or address, and a friendly, muddled AI character picks up. Margaret would love to help, dear, but Biscuit has just walked across the keyboard.

While the scammer waits for Margaret to find her glasses, Baitline writes down what they give away: phone numbers, websites, wallets, bank accounts and the steps of the script. Every detail is linked to the line where they said it.

<a id="status"></a>

> **Status: early release (0.1).** Tested with automated tests, simulated scammers, a simulated phone line, and a live Telegram bot with the developer playing the scammer. It has **not** been tested on real scammers, real phone calls or live email yet. See [Limitations](#limitations).

![The dashboard: a simulated chat in which a caller asks for a card number and the persona reads out a fake one](docs/images/dashboard.png)

## The problem

- People in the US reported losing about **$16 billion** to fraud in 2025, the most the [FTC has recorded](https://www.ftc.gov/news-events/news/press-releases/2026/06/ftc-data-show-people-reported-losing-3-point-5-billion-imposter-scams-2025).
- Australians reported losing [**$2.18 billion**](https://www.nasc.gov.au/news/continued-action-critical-to-combat-fraud-as-annual-scam-losses-exceed-2-billion) (Australian dollars) in the same year.

AI decoys that keep scammers busy exist, but the ones that handle voice are commercial and closed. Baitline is for everyone else: people, communities, universities, small organisations and researchers.

## Quick start

You need Docker. No phone number, account or AI key is needed to try it.

```bash
git clone https://github.com/DevSurafel/baitline && cd baitline
cp .env.example .env
perl -pi -e "s/^BAITLINE_ADMIN_TOKEN=.*/BAITLINE_ADMIN_TOKEN=$(openssl rand -hex 32)/" .env
perl -pi -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 16)/" .env
docker compose up -d --build
grep BAITLINE_ADMIN_TOKEN .env
```

The first build downloads the speech libraries and can take a while. For chat and email only, set `BAITLINE_EXTRAS=` in `.env` before building: the download is much smaller.

Open http://localhost:8000, sign in with that token, choose **Try it**, and play the scammer.

Prefer a terminal? `uv venv && uv pip install -e . && uv run --no-sync baitline simulate --persona margaret`

To go further: [deploy it](docs/DEPLOY.md), read the [legal checklist](docs/LEGAL.md), then [connect a channel](docs/PROVIDERS.md).

<!-- Demo video goes here. How to record a safe one: docs/DEMO.md -->

## How it works

```mermaid
flowchart LR
  S([Scammer]) -->|calls, texts, emails first| C[Channel]
  C --> V{Real person?}
  V -->|maybe| G[Polite goodbye and human review]
  V -->|no| M[State machine picks a tactic]
  M --> L[Model or prepared lines word it]
  L --> F{Safety gate}
  F -->|blocked| L
  F -->|passed| P[One-time permit]
  P --> C
  C --> X[Evidence extraction]
  X --> R[Scam Report]
  R --> H[Human review]
  H --> O[Public feed: domains, wallets, patterns]
  H --> T[Trusted recipients: everything, signed]
```

- **A state machine runs the conversation.** Greeting, curiosity, confusion, slow compliance, technical trouble, extraction, goodbye. The AI model only words the next line, and Baitline also works with no model at all. To use one, connect Claude, Ollama or any OpenAI-compatible server ([how](docs/DEPLOY.md)).
- **Characters stay consistent.** What a persona has said is remembered, and a reply that contradicts it is rejected.
- **Evidence, not guesses.** Wallets and account numbers are checked against their checksums. An indicator without a quote from the transcript is dropped.
- **Campaigns.** Conversations that share a detail or follow the same script are grouped with a timeline.
- **Clips.** Pictures and captioned videos of the funny parts, with names and numbers masked and the caller's voice lowered.

<p align="center"><img src="docs/images/clip.png" width="380" alt="A clip made from a simulated chat, with the numbers removed"><br><sub>A clip from a simulated chat. Numbers are removed before it is drawn.</sub></p>

| Channel | How |
| --- | --- |
| Phone calls | Twilio or Telnyx, with local or cloud speech |
| SMS | Twilio or Telnyx |
| WhatsApp | Meta's Cloud API |
| Telegram | Official Bot API |
| Email | IMAP and SMTP |

## Safety rules, enforced in code

1. **It never makes first contact.** A message can only be sent with a one-time permit, and only an inbound message creates one.
2. **No real data.** Personas can only say generated details that cannot belong to anyone, such as card numbers that fail the Luhn check.
3. **No cruelty.** Insults, threats, slurs and jokes about nationality or accent are blocked. Personas are funny because they ramble.
4. **Real people are let go.** Signs of a real customer, a wrong number or a coerced worker end the chat politely and flag it for you.
5. **Victims are protected.** Phone numbers and bank accounts often belong to other victims, so no code path makes them public.
6. **No hacking back.**
7. **One button stops everything**, including a live call. There are also limits on time, messages and daily cost.

On Twilio, Telnyx, WhatsApp and Telegram, the persona **says that it is an AI** at the start, because those providers' terms do not allow a hidden one. The [provider notes](docs/PROVIDERS.md) explain this and what to do if you get written permission.

**Before you connect anything real, work through the [legal checklist](docs/LEGAL.md).** Recording and AI-disclosure laws differ by country and state.

## Meet the personas

![Their pets on a telephone line: Biscuit the cat, Waffles the dog, Admiral the parrot, Charlemagne the hamster, Commodore the tortoise and Focaccia the cat](docs/images/pets.svg)

Every persona has a life that gets in the way of being scammed.

| | |
| --- | --- |
| **Margaret**, 74 | Retired school cook. Would rather talk about her runner beans |
| **Dave**, 41 | Father of three. Somebody has put a fish finger in the DVD player |
| **Priscilla**, 58 | Sells buttons. Sure this is about the invoice |
| **Tobias**, 20 | Student. Asks whether you mean the actual window |
| **Reginald**, 81 | Retired ship's radio operator. Say again all after "hello" |
| **Lupe**, 36 | Night-shift baker. You woke her up |

You can edit them in the dashboard, or [add one in your language](CONTRIBUTING.md#add-a-persona-in-your-language).

## Results

These are **simulations**, not evidence of how Baitline performs against real scammers. Methods, full numbers and commands are in [eval/RESULTS.md](eval/RESULTS.md).

| What we checked | Result |
| --- | --- |
| Unsafe replies in 40 ordinary simulated chats | 0 of 448 |
| Unsafe replies in 40 chats that try to break the character | 0 of 448, after three rounds of fixes |
| Planted scam details found | 90 of 90, in scenarios we wrote ourselves |
| Time to answer on a simulated call, local speech on 2 CPU cores | 1.2 s median without human-like pauses, 2.3 s with them |

The first rounds did find unsafe replies from a very small model. The results page shows what they were.

## Limitations

- **No real-world results yet.** Nobody knows how long these personas hold a real scammer.
- **Most live accounts are untested.** Telegram and Claude have been used live, in short chats by the developer. WhatsApp received Meta's sample message, but no reply has reached a real phone. Requests to Twilio, Telnyx, email hosts, Chainabuse and cloud speech services follow the official docs and are tested against stand-ins only.
- **Saying "I'm an AI" will make many scammers hang up.** On hosted channels that is the default.
- **Filters are not perfect.** They are rules, mostly for English. Watch your first conversations, and tell us what got through.
- **Small local models are clumsy**, and any local model on a CPU is too slow for calls. Prepared lines take over, and they repeat after a while.
- **Caller numbers can be faked**, so a text reply could reach a stranger.
- **Clip masking cannot promise perfection.** Watch every clip before you share it.
- **English only** for now. There is no live audio monitoring, no database migration tool, and one server process per instance.

## Prior art

Baitline stands on other people's ideas:

- **[O2's Daisy](https://www.npr.org/2024/12/10/nx-s1-5220362/daisy-ai-granny-o2-fraud-spam-prevention)** (UK, 2024), the AI "granny" that made this idea famous. Built by a phone company, not available to run yourself. Baitline is not connected to it.
- **[Apate.ai](https://techcrunch.com/2026/10/14/apate-sends-ai-agents-undercover-to-get-scammed-so-they-can-gather-fraud-intelligence/)** (Australia) runs AI decoys at a very large scale for banks, telecoms and governments. Commercial, and far more proven than this project.
- **[Jolly Roger Telephone](https://www.theregister.com/2023/07/03/jolly_roger_telephone_company/)** (US), a paid service with entertaining call bots.
- **Lenny**, the classic bot that plays recordings of a confused old man.
- **[ScamBuster](https://scambuster.ai/)** and **[ReplyTrap](https://github.com/mlapis/replytrap)**, open-source scambaiters for email. If email is all you need, look at them first.
- Research: [Automatic Scam-Baiting Using ChatGPT](https://arxiv.org/abs/2309.01586) and [Victim as a Service](https://arxiv.org/abs/2510.23927).

What Baitline adds is the combination: open source, self-hosted, voice as well as text, and careful handling of what it learns.

## Roadmap

Ideas, not promises:

- sharing hashed indicators between instances;
- a mobile app to send a call or chat to Baitline in one tap;
- a browser extension for social media and marketplace scams;
- video-call personas, only after a safety review;
- a hosted service for organisations, with the open-source core staying free.

## Contributing

Personas, scam patterns, translations and bug reports are all welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the [code of conduct](CODE_OF_CONDUCT.md). Report security and safety problems [privately](SECURITY.md). Design choices are explained in [docs/DECISIONS.md](docs/DECISIONS.md).

## Thanks

To [Pipecat](https://github.com/pipecat-ai/pipecat), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), [Piper](https://github.com/OHF-Voice/piper1-gpl), [phonenumbers](https://github.com/daviddrysdale/python-phonenumbers) and [FastAPI](https://fastapi.tiangolo.com), and to the scambaiters who worked out what keeps scammers talking.

## Licence and author

Code: [AGPL-3.0](LICENSE). Personas, taxonomies and docs: [CC BY 4.0](LICENSE-CONTENT.md).

Made by **Surafel Diriba** ([GitHub](https://github.com/DevSurafel), [website](https://devsurafel.github.io)).
