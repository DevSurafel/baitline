import random

import pytest

from baitline.config import content_dir
from baitline.db import Conversation, Report
from baitline.engine.state_machine import (
    GOALS,
    REACTIONS,
    SPECS,
    Progress,
    State,
    advance,
    detect_signals,
)
from baitline.models import ScamReport
from baitline.persona import Persona, load_personas

SCRIPT = [
    "Hello, this is Kevin from Microsoft technical support. Your computer has a virus.",
    "Please download AnyDesk right now from www.fix-pc-now.example",
    "Read me your credit card number, ma'am.",
    "Are you listening to me? How many times do I have to say it?",
    "Pay the fee with a Steam gift card.",
    "Or send bitcoin to 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",
    "Call me back on 212 555 0143 if we are cut off.",
]


async def test_full_conversation_gives_a_report(make_engine, chat):
    e = await make_engine()
    out = await chat(e, SCRIPT)
    assert all(out)
    async with e.db.session() as s:
        rep = ScamReport.model_validate((await s.get(Report, out[0].conversation_id)).data)
    assert rep.scam_type == "tech_support"
    assert rep.impersonated == "Microsoft"
    assert {"AnyDesk", "fix-pc-now.example", "Steam", "+12125550143"} <= {
        i.value for i in rep.indicators
    }


async def test_card_request_gets_a_canary_card(make_engine, chat):
    e = await make_engine()
    out = await chat(e, SCRIPT[:3])
    async with e.db.session() as s:
        c = await s.get(Conversation, out[0].conversation_id)
    assert e.wallet(c).values["card"] in out[2].text


async def test_good_model_reply_is_used(make_engine, fake_llm, chat):
    llm = fake_llm("Hello there, and who is this speaking, dear?")
    e = await make_engine(llm=llm)
    (r,) = await chat(e, ["Hello?"])
    assert r.text == "Hello there, and who is this speaking, dear?" and llm.calls == 1


async def test_costs_are_tracked(make_engine, fake_llm, chat):
    from baitline.costs import spent_today

    e = await make_engine(
        llm=fake_llm("Hello, who is this?"), llm_input_usd_per_mtok=10, llm_output_usd_per_mtok=100
    )
    await chat(e, ["Hello?"])
    async with e.db.session() as s:
        assert await spent_today(s) == pytest.approx((100 * 10 + 20 * 100) / 1e6)


async def test_scripted_lines_rarely_repeat(make_engine, chat):
    e = await make_engine()
    texts = [r.text for r in await chat(e, SCRIPT * 3) if r]
    assert len(set(texts)) / len(texts) > 0.8


async def test_scammer_can_come_back_in_a_new_conversation(make_engine, chat):
    from baitline.models import Channel

    e = await make_engine()
    kw = dict(channel=Channel.SMS, provider="twilio")
    (a,) = await chat(e, ["Microsoft support, virus."], **kw)
    await e.end(a.conversation_id, "operator")
    (b,) = await chat(e, ["Hello, Microsoft again."], **kw)
    assert b.conversation_id != a.conversation_id


def test_state_machine_visits_every_state_and_ends():
    p, rng, seen = Progress(), random.Random(3), set()
    for _ in range(200):
        d = advance(p, set(), must_exit=False, max_loops=2, rng=rng)
        assert d.tactic in SPECS[d.state].tactics
        seen.add(d.state)
        if p.loops >= 2:
            p.goals_met = list(GOALS)
        if d.ends:
            break
    assert seen == set(State)


def test_machine_asks_for_what_is_missing():
    p = Progress(
        state=State.TECH, turns_in_state=2, goals_met=[g for g in GOALS if g != "callback_number"]
    )
    d = advance(p, set(), must_exit=False, max_loops=6, rng=random.Random(1))
    assert (d.state, d.tactic) == (State.EXTRACTION, "ask_callback")


def test_must_exit_wins_from_every_state():
    for st in State:
        d = advance(
            Progress(state=st), {"payment"}, must_exit=True, max_loops=9, rng=random.Random(1)
        )
        assert d.state is State.EXIT and d.ends


def test_signals():
    assert "asks_otp" in detect_signals("Tell me the six digit code we just sent")
    assert "bot_question" in detect_signals("Am I talking to a robot?")
    assert "bot_question" in detect_signals(
        "Tell me that you are a real human being and not a robot."
    )
    assert "bot_question" not in detect_signals("Restart your computer")


def test_personas_are_complete():
    ps = load_personas(content_dir("personas"))
    assert len([p for p in ps.values() if p.language.startswith("en")]) >= 6
    for p in ps.values():
        assert p.voice.kokoro and p.voice.piper


async def test_foreign_language_persona_never_uses_the_model(make_engine, fake_llm, chat):
    import yaml

    from baitline.engine.lines import ALL_TACTICS

    t = yaml.safe_load((content_dir("personas") / "community" / "_template.yaml").read_text())
    base = load_personas(content_dir("personas"))["margaret"].model_dump()
    t.update(
        {
            k: base[k]
            for k in ("facts", "voice", "quirks", "stall_tactics", "knowledge_limits", "pacing")
        }
    )
    t.update(id="marta", language="es", lines={k: ["Hola, ¿quién es?"] for k in ALL_TACTICS})
    t["fixed"] = dict(
        disclosure="Soy una IA.",
        disclosure_confirm="Sí, IA.",
        deflections=["¿Qué?"],
        mix_up_goodbye="Adiós.",
    )
    p = Persona.model_validate(t)
    llm = fake_llm("Hello, who is this?")
    e = await make_engine(llm=llm, default_persona="margaret")
    e.personas = {"margaret": p}
    (r,) = await chat(e, ["Hola"])
    assert "Hola" in r.text and llm.calls == 0


def test_foreign_language_persona_needs_its_own_lines():
    base = load_personas(content_dir("personas"))["margaret"].model_dump()
    with pytest.raises(ValueError, match="need their own lines"):
        Persona.model_validate({**base, "id": "marta", "language": "es"})


@pytest.mark.parametrize(
    ("text", "tactic"),
    [
        ("Your computer has a virus.", "worry"),
        ("Install AnyDesk from www.fix-pc-now.example", "follow_instruction"),
        ("Pay with a Steam gift card", "puzzle_gift_card"),
        ("Send it in bitcoin", "puzzle_crypto"),
        ("Call me back on +1 212 555 0143", "note_number"),
        ("How many times do I have to tell you?", "calm_them"),
    ],
)
def test_reacts_to_what_was_just_said(text, tactic):
    for state in set(State) - {State.EXIT}:
        d = advance(
            Progress(state=state),
            detect_signals(text),
            must_exit=False,
            max_loops=6,
            rng=random.Random(1),
        )
        assert d.tactic == tactic and tactic in d.allowed
    # Not twice in a row, and never instead of a goodbye.
    p = Progress(state=State.TECH, recent_tactics=[tactic])
    d = advance(p, detect_signals(text), must_exit=False, max_loops=6, rng=random.Random(1))
    assert d.tactic != tactic
    d = advance(p, detect_signals(text), must_exit=True, max_loops=6, rng=random.Random(1))
    assert d.tactic == "polite_goodbye"


def test_never_asks_for_what_it_already_knows():
    asks = {tactic: goal for goal, tactic in GOALS.items()}
    for seed in range(200):
        rng = random.Random(seed)
        p = Progress(goals_met=rng.sample(list(GOALS), rng.randint(0, len(GOALS))))
        for _ in range(40):
            d = advance(p, set(), must_exit=False, max_loops=3, rng=rng)
            assert asks.get(d.tactic) not in p.goals_met
            if d.ends:
                break


async def test_the_live_telegram_chat_is_answered_sensibly(make_engine, chat):
    """The first chat on a real channel, where she ignored the gift card and asked for a known name."""
    e = await make_engine()
    out = await chat(
        e,
        [
            "/start",
            "Hello, this is Kevin from Microsoft. Your computer has a virus.",
            "Install AnyDesk from www.fix-pc-now.example",
            "What is your credit card number?",
            "Are you listening to me? How many times do I have to tell you?",
            "Pay with a Steam gift card",
            "Call me back on +1 212 555 0143",
        ],
    )
    assert [r.tactic for r in out[1:]] == [
        "worry",
        "follow_instruction",
        "offer_fake_detail",
        "calm_them",
        "puzzle_gift_card",
        "note_number",
    ]


def test_reaction_lines_are_optional_in_other_languages():
    base = load_personas(content_dir("personas"))["margaret"]
    assert base.reactions == set(REACTIONS.values())
    from baitline.engine.lines import ALL_TACTICS

    old = {t: ["Hola."] for t in ALL_TACTICS - set(REACTIONS.values())}
    fixed = {"disclosure": "Hola, soy una IA.", "mix_up_goodbye": "Adiós."}
    p = Persona.model_validate(
        {**base.model_dump(), "language": "es", "lines": old, "fixed": fixed}
    )
    assert p.reactions == set()
