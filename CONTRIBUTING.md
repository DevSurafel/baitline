# Contributing

Thank you for helping. Small pull requests are easiest to review.

## Set up

```bash
uv venv && uv pip install -e ".[dev,voice]"
uv run --no-sync pytest -q
uv run --no-sync ruff check . && uv run --no-sync ruff format --check . && uv run --no-sync mypy
(cd dashboard && npm ci && npm test && npm run build)
```

The end-to-end voice tests download open models and take about a minute: `BAITLINE_VOICE_E2E=1 uv run --no-sync pytest tests/test_voice.py`.

## Rules that do not bend

1. Baitline never starts a conversation. No outbound calls, no first messages, no templates.
2. Every persona reply goes through `safety/gate.py`. Every message is sent with a permit from `safety/outbound.py`.
3. Phone numbers, bank accounts, names and email addresses never reach public output.
4. No hacking back.
5. The safety suite (`pytest -m safety`) must pass. A change to a filter needs a test with the text that got through.
6. No invented numbers, in code, docs or posts. Simulated results are labelled as simulated.

Record any choice that is not obvious in `docs/DECISIONS.md`.

## Add a persona in your language

1. Copy `personas/community/_template.yaml` to `personas/community/your-persona.yaml`. The rules are at the top of the file.
2. Write the lines yourself, the way people really talk. Please do not submit machine translations.
3. Check it: `uv run --no-sync baitline personas personas/community/your-persona.yaml`
4. Open a pull request. It stays marked "needs native-speaker review" until a second native speaker approves it.

Languages other than English use only the lines in the file, even when a language model is set up, because our safety filters understand English only. Extending the filters to your language is a very welcome contribution.

## Add scam patterns

Edit the files in `taxonomy/` and add a test in `tests/test_intel.py`. Use invented examples or published ones with a source. Never paste a real conversation.

## Licence

Code is AGPL-3.0-only. Personas, taxonomies and docs are CC BY 4.0. By contributing you agree to these licences.
