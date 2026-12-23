"""The Claude client, checked against the documented request and response shapes."""

import json

import httpx
import pytest

from baitline.intel.extract import SCHEMA
from baitline.llm import Claude, LLMError, make_llm
from baitline.models import Channel

ANSWER = {
    "content": [
        {"type": "thinking", "thinking": ""},
        {"type": "text", "text": '{"tactic": "worry", "reply": "Oh no, dear."}'},
    ],
    "stop_reason": "end_turn",
    "usage": {"input_tokens": 700, "output_tokens": 40},
}


def claude(make_settings, answer, status=200):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(status, json=answer)

    s = make_settings(llm_provider="anthropic", llm_api_key="test-key")
    return Claude(s, httpx.AsyncClient(transport=httpx.MockTransport(handler))), seen


async def test_request_follows_the_documentation(make_settings):
    llm, seen = claude(make_settings, ANSWER)
    c = await llm.complete(
        [
            {"role": "system", "content": "Rules"},
            {"role": "assistant", "content": "Hello?"},
            {"role": "user", "content": "This is Kevin."},
        ],
        schema=SCHEMA,
    )
    assert json.loads(c.text)["reply"] == "Oh no, dear."
    assert (c.input_tokens, c.output_tokens) == (700, 40)
    (r,) = seen
    body = json.loads(r.content)
    assert str(r.url) == "https://api.anthropic.com/v1/messages"
    assert r.headers["authorization"] == "Bearer test-key"
    assert r.headers["anthropic-version"] == "2026-10-21"
    assert body["model"] == "claude-haiku-5-5" and body["system"] == "Rules"
    assert body["messages"] == [{"role": "user", "content": "This is Kevin."}]
    assert "temperature" not in body and "maxItems" not in json.dumps(body)
    assert body["output_config"]["format"]["type"] == "json_schema"


@pytest.mark.parametrize("reason", ["refusal", "max_tokens"])
async def test_unusable_answers_are_errors(make_settings, reason):
    llm, _ = claude(make_settings, {**ANSWER, "stop_reason": reason})
    with pytest.raises(LLMError, match=reason):
        await llm.complete([{"role": "user", "content": "Hi"}])


async def test_error_says_why_without_the_key(make_settings):
    llm, _ = claude(make_settings, {"error": {"message": "credit balance is too low"}}, 400)
    with pytest.raises(LLMError, match="credit balance is too low") as e:
        await llm.complete([{"role": "user", "content": "Hi"}])
    assert "test-key" not in str(e.value)


async def test_a_failing_model_falls_back_to_prepared_lines(make_engine, make_settings, chat):
    llm, seen = claude(make_settings, {}, 500)
    (r,) = await chat(await make_engine(llm=llm), ["Your computer has a virus."])
    assert r.text and seen


async def test_claude_never_writes_where_the_persona_hides_that_it_is_an_ai(
    make_engine, make_settings, chat
):
    llm, seen = claude(make_settings, ANSWER)
    e = await make_engine(llm=llm)
    text = ["Your computer has a virus."]
    (r,) = await chat(e, text, channel=Channel.EMAIL, provider="smtp", who="a@b.example")
    assert r.text and not seen
    (r,) = await chat(e, text, channel=Channel.TELEGRAM, provider="telegram", who="5")
    assert "AI assistant" in r.text and "Oh no, dear." in r.text and len(seen) == 1


def test_provider_setting(make_settings):
    assert isinstance(make_llm(make_settings(llm_provider="anthropic")), Claude)
    assert make_llm(make_settings()) is None
