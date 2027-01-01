# Deploying Baitline

## What you need

- **Text channels only:** any small Linux server with Docker and 1 GB of memory. Set `BAITLINE_EXTRAS=` (empty) in `.env` to leave the voice packages out, then build.
- **Voice with cloud speech:** about 2 GB of memory, near your callers and your phone provider.
- **Voice with local speech:** 2 CPU cores and 4 GB of memory handled one call in our test, with replies starting after one to two and a half seconds ([results](../eval/RESULTS.md)). A useful local language model on top needs a GPU.
- A domain name for anything that receives webhooks (voice, SMS, WhatsApp). Telegram and email work without one.

## Steps

```bash
git clone https://github.com/DevSurafel/baitline && cd baitline
cp .env.example .env
perl -pi -e "s/^BAITLINE_ADMIN_TOKEN=.*/BAITLINE_ADMIN_TOKEN=$(openssl rand -hex 32)/" .env
perl -pi -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 16)/" .env
docker compose up -d --build
```

Open http://localhost:8000, sign in with the `BAITLINE_ADMIN_TOKEN` value from `.env`, and choose **Try it**.

On a server, port 8000 is open to the machine itself only. For a quick look from your computer:

```bash
ssh -L 8000:localhost:8000 you@your-server
```

### With a public address

1. Point a domain at the server.
2. In `.env`, set `BAITLINE_DOMAIN=bait.example.org` and `BAITLINE_PUBLIC_BASE_URL=https://bait.example.org`.
3. `docker compose --profile https up -d --build`

Caddy gets a certificate automatically. Then follow [PROVIDERS.md](PROVIDERS.md) for each channel and [LEGAL.md](LEGAL.md) before the first real conversation.

### With a language model

Without one, Baitline uses its library of prepared lines, which works but repeats itself in long chats. To use Ollama on the same machine:

```bash
ollama pull qwen3:4b-instruct
# in .env
BAITLINE_LLM_PROVIDER=openai_compatible
BAITLINE_LLM_BASE_URL=http://host.docker.internal:11434/v1
BAITLINE_LLM_MODEL=qwen3:4b-instruct
```

On Linux, Ollama must listen on the Docker bridge as well (`OLLAMA_HOST=0.0.0.0`). Block port 11434 from the internet with your firewall if you do this. For a cloud API, set its base URL, key, model and **prices**: the daily budget can only count prices you filled in.

To use Claude, make an API key in the [Claude Console](https://platform.claude.com/keys/api-keys), ideally in its own workspace with a monthly spend limit:

```bash
BAITLINE_LLM_PROVIDER=anthropic
BAITLINE_LLM_MODEL=claude-haiku-5-5
BAITLINE_LLM_API_KEY=your-key
# From https://platform.claude.com/docs/en/models/haiku-5-5/overview, read on 23 December 2026
BAITLINE_LLM_INPUT_USD_PER_MTOK=0.10
BAITLINE_LLM_OUTPUT_USD_PER_MTOK=0.50
```

Anthropic's [usage policy](https://www.anthropic.com/legal/aup) says people must be told they are talking to an AI. So Claude only writes in chats that open with the disclosure. Where the persona stays in character (email), Baitline uses its prepared lines, unless you set `BAITLINE_ALWAYS_DISCLOSE_AI=true`. The policy does not mention scambaiting, so read it yourself before you use this with real scammers. This connection has been used live with `claude-haiku-5-5` in short Telegram chats. The safety simulations have not been run with it.

## Operating it

- **Stop everything:** the red button in the dashboard, or `docker compose exec app baitline kill`. It stops live calls within about a second and refuses new contact until you switch it off (`baitline kill --off`).
- **Single process:** run one app container. Call tokens and the call registry live in memory.
- **Backups:** `docker compose exec db pg_dump -U baitline baitline > backup.sql`, and copy the `data` volume, which holds the signing key, recordings and clips.
- **Updates:** `git pull && docker compose up -d --build`. Tables are created automatically, but version 0.x has no migrations for changed tables, so read the release notes first.
- **Personas:** edited personas live in the `personas` volume. That volume is filled on first start, so new built-in personas from an update need copying in by hand.

## Without Docker

```bash
uv venv && uv pip install -e ".[voice]"     # or without [voice]
(cd dashboard && npm ci && npm run build)
cp .env.example .env                        # set BAITLINE_ADMIN_TOKEN
uv run --no-sync baitline serve
```

This uses SQLite in `./data`. You also need `ffmpeg` for video clips.
