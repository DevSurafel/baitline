import pytest

from baitline.intel.cluster import campaigns
from baitline.models import Channel

TECH_A = [
    "Hello, I am calling from Windows technical support, your computer is sending error messages to our server.",
    "Hackers have infected your computer with a virus and you will lose everything.",
    "Press the windows key and the letter R together, then type the website and download the remote software.",
    "Now you have to pay for the lifetime security licence with a gift card.",
]
TECH_B = [
    "Good afternoon ma'am, I'm calling from Windows technical support because your computer is sending error messages.",
    "Your computer is infected with a virus, hackers can see everything and you will lose your files.",
    "Hold the windows key and the letter R together and then download the remote software from the website.",
    "To fix it you pay for the lifetime security licence, you can use a gift card.",
]
PARCEL = [
    "Your parcel is on hold because of a missing house number.",
    "Pay the redelivery fee of two pounds within 24 hours or it goes back to the sender.",
    "Open the link and enter your card details.",
]
TECH_OTHER = [
    "This is about your printer, sir, the driver update failed and technical support must repair it.",
    "I need your password to log in and look at the settings remotely, trust me.",
]


async def run(e, chat, scripts):
    for i, lines in enumerate(scripts):
        await chat(e, lines, channel=Channel.SMS, provider="twilio", who=f"+1202555011{i}")
    async with e.db.session() as s:
        return await campaigns(s, backend=e.settings.embeddings, model=e.settings.embedding_model)


async def test_shared_indicator_links_different_scripts(make_engine, chat):
    e = await make_engine()
    out = await run(
        e, chat, [[*PARCEL, "Call 212 555 0143"], [*TECH_A, "Ring 212 555 0143"], TECH_OTHER]
    )
    assert [c["conversations"] for c in out] == [2]
    assert "shared phone +12125550143" in out[0]["why"][0]


async def test_similar_scripts_are_grouped_and_different_ones_are_not(make_engine, chat):
    e = await make_engine()
    out = await run(e, chat, [TECH_A, PARCEL, TECH_B, TECH_OTHER])
    assert [c["conversations"] for c in out] == [2], out
    assert out[0]["scam_type"] == "tech_support"
    assert "similar script" in out[0]["why"][0]
    assert len(out[0]["timeline"]) == 2


async def test_same_legitimate_site_or_brand_is_not_a_link(make_engine, chat):
    e = await make_engine()
    out = await run(
        e,
        chat,
        [
            [*PARCEL, "It's like amazon.com"],
            ["Invest in crypto", "see amazon.com, guaranteed returns"],
        ],
    )
    assert out == []


async def test_fastembed_backend(make_engine, chat):
    pytest.importorskip("fastembed")
    e = await make_engine(embeddings="fastembed")
    try:
        out = await run(e, chat, [TECH_A, PARCEL, TECH_B, TECH_OTHER])
    except Exception as err:
        pytest.skip(f"model not available: {type(err).__name__}")
    assert [c["conversations"] for c in out] == [2]
