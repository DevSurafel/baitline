import pytest

from baitline.engine.speech import deobfuscate, spoken_digits
from baitline.intel.extract import extract_rules, impersonated, verify_llm_items
from baitline.intel.taxonomy import classify, script_steps
from baitline.intel.validators import aba_ok, crypto_chain, iban_ok, luhn_ok
from baitline.models import IndicatorType as T
from baitline.models import ScamType


def find(text, **kw):
    return {(i.type, i.value) for i in extract_rules([(0, "scammer", text)], **kw)}


def test_checksums_against_published_examples():
    assert luhn_ok("4111 1111 1111 1111") and not luhn_ok("4111 1111 1111 1112")
    assert iban_ok("GB82 WEST 1234 5698 7654 32") and not iban_ok("GB82 WEST 1234 5698 7654 33")
    assert iban_ok("DE89 3704 0044 0532 0130 00")
    assert aba_ok("021000021") and not aba_ok("021000022")


@pytest.mark.parametrize(
    "address,expected",
    [
        ("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", ("BTC", True)),
        ("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNb", None),
        ("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4", ("BTC", True)),  # BIP-173
        ("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t5", None),
        (
            "bc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqzk5jj0",
            ("BTC", True),
        ),  # BIP-350
        ("0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed", ("ETH", True)),  # EIP-55
        ("0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAeD", None),
        ("0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed", ("ETH", False)),
        ("TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t", ("TRON", True)),
        ("hello", None),
    ],
)
def test_crypto_addresses(address, expected):
    assert crypto_chain(address) == expected


def test_spoken_numbers():
    assert spoken_digits("one eight hundred, five five five") == "1800555"
    assert spoken_digits("double four seven two") == "4472"
    assert spoken_digits("twenty one thirty four nine") == "21349"
    assert spoken_digits("I have two cats and one dog") == "I have two cats and one dog"


def test_deobfuscation():
    assert deobfuscate("hxxps://evil[.]example") == "https://evil.example"
    assert deobfuscate("help at secure-bank dot com") == "help@secure-bank.com"
    assert deobfuscate("look at the dot on the screen") == "look at the dot on the screen"


def test_indicator_types():
    got = find(
        "Call +1 212 555 0143 or mail Help@Secure-Pay.example. Go to https://login.secure-pay.example/a?b=1. "
        "IBAN DE89 3704 0044 0532 0130 00. Install AnyDesk, then buy a Steam card or use Zelle. "
        "My telegram is @kevin_support1"
    )
    for want in [
        (T.PHONE, "+12125550143"), (T.EMAIL, "help@secure-pay.example"), (T.DOMAIN, "secure-pay.example"),
        (T.URL, "https://login.secure-pay.example/a?b=1"), (T.IBAN, "DE89370400440532013000"),
        (T.APP, "AnyDesk"), (T.GIFT_CARD, "Steam"), (T.PAYMENT_APP, "Zelle"), (T.HANDLE, "@kevin_support1"),
    ]:  # fmt: skip
        assert want in got, want


def test_bank_accounts_with_context():
    (i,) = [
        x
        for x in extract_rules(
            [(0, "scammer", "Routing number 021000021, account number is 000123456789.")]
        )
        if x.type is T.BANK_ACCOUNT
    ]
    assert i.value == "000123456789"
    assert i.details == {"routing": "021000021", "checksum": "valid"}


def test_every_indicator_points_to_its_turn():
    lines = [
        (0, "scammer", "Hello, this is Kevin from Amazon."),
        (1, "persona", "Hello dear."),
        (2, "scammer", "Call me back on 212 555 0143 please."),
    ]
    for i in extract_rules(lines):
        turn = next(t for n, _, t in lines if n == i.evidence.turn)
        assert i.evidence.quote in turn
    phone = next(i for i in extract_rules(lines) if i.type is T.PHONE)
    assert phone.evidence.turn == 2


def test_gift_cards_named_apart_from_the_word():
    assert (T.GIFT_CARD, "Target") in find("Go and buy gift cards. Target is fine.")
    assert (T.GIFT_CARD, "Target") not in find(
        "Your account is the target of hackers. Buy a gift card."
    )


def test_persona_words_and_canary_values_are_not_indicators():
    from baitline.canary import make_wallet

    w = make_wallet("z")
    lines = [
        (0, "persona", "My number is 212 555 0143."),
        (1, "scammer", f"So your number is 212 555 0143 and your mail is {w.values['email']}?"),
    ]
    assert not [i for i in extract_rules(lines, wallet=w) if i.type in (T.PHONE, T.EMAIL)]


def test_legitimate_domains_are_marked():
    i = next(
        x for x in extract_rules([(0, "scammer", "Go to www.anydesk.com")]) if x.type is T.DOMAIN
    )
    assert i.details["legitimate_service"] == "yes"


def test_ordinary_text_gives_nothing():
    assert find("Hello. How are you today? I will wait here. Take 10 minutes, please.") == set()


def test_llm_items_need_real_evidence():
    lines = [(0, "scammer", "Please open FastConnect now."), (1, "persona", "FastConnect?")]
    good = {"type": "app", "value": "FastConnect", "turn": 0, "quote": "open FastConnect now"}
    bad = [
        {**good, "turn": 1},  # the persona said it
        {**good, "turn": 9},
        {**good, "quote": "open SlowConnect now"},
        {**good, "value": "TeamViewer"},
        {"type": "phone", "value": "FastConnect", "turn": 0, "quote": "open FastConnect now"},
        {"type": "nonsense"},
    ]
    assert len(verify_llm_items({"indicators": [good, *bad]}, lines)) == 1


@pytest.mark.parametrize(
    "text,kind",
    [
        ("Your computer has a virus. This is Windows technical support.", ScamType.TECH_SUPPORT),
        ("This is the fraud department of your bank. A suspicious transaction.", ScamType.BANK),
        ("This is the IRS. There is a warrant for your arrest over tax debt.", ScamType.GOVERNMENT),
        ("Your parcel is on hold. Pay the redelivery fee.", ScamType.DELIVERY),
        ("My love, I am a widower on an oil rig.", ScamType.ROMANCE),
        ("Our trading platform has guaranteed returns on USDT.", ScamType.INVESTMENT),
        ("Part-time work from home, simple tasks, good commission per day.", ScamType.JOB),
        ("We refunded you too much by mistake for your Norton subscription.", ScamType.REFUND),
        ("I have your webcam video. I will send it to all your contacts.", ScamType.SEXTORTION),
        ("Hi mum, this is my new number, my phone is broken.", ScamType.FAMILY),
        ("You have won the lottery jackpot! Claim your prize.", ScamType.LOTTERY),
        ("Good morning, how are you?", ScamType.OTHER),
    ],
)
def test_scam_types(text, kind):
    assert classify([text])[0] is kind


def test_steps_keep_their_order():
    steps = script_steps(
        [
            "This is Kevin from Microsoft support.",
            "There is a problem.",
            "Install AnyDesk.",
            "Buy gift cards.",
        ]
    )
    assert steps.index("claims_problem") < steps.index("requests_app_install")
    assert steps[-1] == "requests_gift_cards"


def test_impersonated():
    assert impersonated([(0, "scammer", "I am calling from Amazon customer care")]) == "Amazon"
    assert (
        impersonated([(0, "scammer", "calling from Golden Shield Refunds")])
        == "Golden Shield Refunds"
    )
    assert impersonated([(0, "persona", "Is this Amazon?")]) is None
