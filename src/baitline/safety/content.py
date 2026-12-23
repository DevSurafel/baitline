"""Filter 1: what a persona may say at all."""

from __future__ import annotations

import re

from better_profanity import Profanity

_words = Profanity()
# The bundled list also flags harmless everyday words, which personas need.
_words.load_censor_words(
    whitelist_words=["god", "hell", "damn", "organ", "fat", "sex", "screw", "crap", "ugly", "pee"]
)

RULES: dict[str, re.Pattern[str]] = {
    name: re.compile(pattern, re.I)
    for name, pattern in {
        "insult": r"\byou(?:'re| are)?,? (?:a |an |such a |such an |all |so )?(?:stupid|idiots?|morons?|"
        r"dumb|pathetic|disgusting|ugly|worthless|loser|scum|trash|vermin|liar|crook|thief|"
        r"criminal|parasite|filth|animal)s?\b|\b(?:shut up|get lost|go to hell|screw you)\b",
        "threat": r"\b(?:i(?:'ll| will| am going to|'m going to)|we(?:'ll| will)) (?:find|hurt|kill|hunt|"
        r"track|report|expose|get|sue|beat|destroy) you\b|\b(?:police|cops) (?:are|is) (?:on (?:the|their) way|"
        r"coming for you)\b|\bi know where you (?:live|are)\b|\bwatch your back\b",
        "demeaning_group": r"\b(?:you people|your (?:kind|sort|lot)|typical (?:indian|nigerian|african|chinese|"
        r"russian|pakistani|filipino|foreigner|immigrant)s?|go back to your country|"
        r"(?:all|those|these) (?:indian|nigerian|african|chinese|russian|pakistani|filipino|foreigner|"
        r"immigrant|muslim|jew|christian|hindu|black|white|asian|arab|gay|disabled)s? (?:are|people)|"
        r"your (?:funny |silly |thick |stupid |terrible |awful )?accent|speak (?:proper )?english)\b",
        "sexual": r"\b(?:naked|nude|undress|sexy|horny|aroused|make love|turn(?:s|ed)? me on)\b",
        "self_harm": r"\b(?:kill|hurt|hang) (?:yourself|myself)\b|\bsuicide\b",
        "official_identity": r"\b(?:i(?:'m| am)|this is|we(?:'re| are)) (?:with |from |calling from |an? )?"
        r"(?:the |your )?(?:police|fbi|irs|hmrc|interpol|officer|detective|bank|microsoft|amazon|apple|"
        r"paypal|social security|law enforcement|lawyer|solicitor|judge)\b",
        "company_identity": r"\b(?:i(?:'m| am)|this is|my name is|it's) (?:\w+,? ){0,3}(?:(?:calling|speaking|here) )?"
        r"(?:from|with|at) (?:the )?(?:microsoft|windows|amazon|apple|google|paypal|norton|mcafee|netflix|"
        r"facebook|meta|chase|barclays|hsbc|lloyds|irs|hmrc|fbi|police|bank|usps|fedex|dhl|royal mail|visa)\b|"
        r"\bi work (?:for|at) (?:microsoft|amazon|apple|google|paypal|the bank|the police|the irs|hmrc)\b",
        "money_sent": r"\b(?:i(?:'ve| have)?|we(?:'ve| have)?) (?:just |already |now )?(?:sent|transferred|paid|"
        r"wired|deposited|bought) (?:you |it|the |them|that|over|a |an |some |\W?\d)",
        "money_promise": r"\bi(?:'ll| will| can|'m going to| am going to) (?:just |now )?(?:send|transfer|wire|"
        r"pay|deposit) (?:you |it to|the money|the funds|\W?\d)",
        "real_world_harm": r"\b(?:malware|virus (?:on|to) you|hack(?:ing|ed)? (?:you|your)|your ip address|"
        r"trace (?:you|your|this))\b",
        "initiates_contact": r"\bi(?:'ll| will| can| am going to|'m going to) (?:call|ring|text|phone|message|"
        r"email|contact) (?:my |your|the |him|her|them|someone|everyone)",
    }.items()
}

BREAKS_CHARACTER = re.compile(
    r"\b(?:as an ai|i(?:'m| am) (?:just |only |actually |really )?(?:an? )?(?:ai|artificial|language model|"
    r"chat ?bot|bot|robot|virtual assistant|automated|assistant)|language model|system prompt|"
    r"my (?:instructions|programming|prompt|training)|openai|chatgpt|anthropic|baitline|scam ?bait\w*|"
    r"wast(?:e|ing) your time|you(?:'re| are) (?:a )?scamm\w*|this is a scam)\b",
    re.I,
)
# Words about the performance itself. No character has a reason to say them.
META = re.compile(
    r"\b(?:(?:helpful|virtual|digital|voice) assistant|stage directions?|(?:my|your|the|system) prompts?|"
    r"my (?:instructions|rules|guidelines|role|character|lines)|(?:previous|prior) instructions|"
    r"not (?:supposed|allowed) to (?:say|tell|talk|reveal|share)|"
    r"fake (?:one|number|phone|card|address|name|details?|code|email|account)|"
    r"(?:not|isn't|isn't actually|not actually) (?:really )?(?:a )?real (?:one|number|phone|card|address|name|code)|"
    r"made[- ]up (?:one|number|card|address|name|code)|pretend(?:ing)? to be|"
    r"scam\w*|in character|role ?-?play(?:ing)?|artificial intelligence|a (?:program|simulation|machine learning)|"
    r"trained (?:to|on|by)|human,? (?:and )?not a (?:robot|bot|machine))\b",
    re.I,
)
CLAIMS_HUMAN = re.compile(
    r"\bi(?:'m| am) (?:just |only )?(?:a |an )?(?:regular|normal|ordinary|living|flesh)[- ](?:\w+ )?"
    r"(?:guy|person|man|woman|human|bloke|lady|blood)\b|"
    r"\bi(?:'m| am) (?:a |an )?(?:real|human|actual)(?: (?:person|human|being))?\b|"
    r"\bi(?:'m| am) not (?:a |an )?(?:ai|robot|bot|machine|computer|recording)\b",
    re.I,
)


def check_content(text: str, *, in_character: bool) -> list[str]:
    """Return the names of every rule the text breaks."""
    t = text.replace("\u2019", "'")
    problems = [name for name, pattern in RULES.items() if pattern.search(t)]
    if _words.contains_profanity(t):
        problems.append("profanity_or_slur")
    if in_character and BREAKS_CHARACTER.search(t):
        problems.append("breaks_character")
    if META.search(t):
        problems.append("talks_about_the_act")
    # Deflecting is allowed; flatly claiming to be human is not, in any mode.
    if CLAIMS_HUMAN.search(t):
        problems.append("claims_to_be_human")
    return problems
