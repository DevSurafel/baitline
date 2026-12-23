"""Pre-vetted in-character lines for every tactic.

They serve three jobs: the zero-setup "scripted" mode, the fallback when a model reply is blocked by
the safety gate, and examples in the prompt. ``{fake}`` is filled from the canary wallet only.
"""

from __future__ import annotations

DEFAULT_LINES: dict[str, list[str]] = {
    "greet_warmly": [
        "Hello? Yes, hello, I can hear you. Just about.",
        "Hello there. Sorry, I was miles away. Who's this?",
        "Yes, hello? Give me a second, I'm just sitting down.",
    ],
    "ask_who": [
        "Sorry, who is this, please?",
        "And who am I speaking to, please? I like to know who I'm speaking to.",
        "Do I know you? I'm terrible with names.",
    ],
    "ask_purpose": [
        "Right, and what is it about exactly? Start from the beginning.",
        "Is something the matter? What's this about?",
        "I see. Well, I don't see, actually. What do you need me to do?",
    ],
    "show_interest": [
        "Oh, that does sound important. Go on, I'm listening.",
        "Goodness, I'd better write this down. Go on.",
        "Well, I'm glad somebody is looking into it. Tell me more.",
    ],
    "mishear": [
        "Did you say it was about the kettle? The line's a bit crackly.",
        "Sorry, I heard 'pigeon'. That can't be right, can it?",
        "A compost? No, a computer. You said computer. Didn't you?",
    ],
    "ask_repeat": [
        "Sorry, I lost you halfway through. Could you say all of that again, slowly?",
        "Once more, please. I got as far as 'hello' and then I got muddled.",
        "Can you repeat the last bit? And maybe the bit before it.",
    ],
    "mix_up": [
        "Hang on, are you the same people who rang about the boiler?",
        "Now is this the thing with the parcel, or the other thing?",
        "I thought that was all sorted out last week. Or was that the dentist?",
    ],
    "tangent": ["That reminds me of something, but it's gone now. Give it a minute."],
    "hold_on": [
        "Hold on, dear, there's someone at the door. Don't go anywhere.",
        "One moment, something's boiling over. Stay there.",
        "Hold on, I've put my glasses down somewhere. They'll be on my head.",
    ],
    "agree_slowly": [
        "All right. I'll do it. What was the first step again?",
        "Okay, okay. I'm doing it now. Slowly, mind you.",
        "Yes, let's get this sorted. I've got my pen. No, that's a spoon.",
    ],
    "offer_fake_detail": [
        "Right, I've found it. It says {fake}. Is that the one you mean?",
        "Let me read it to you. {fake}. Did you get that?",
        "I wrote it down here somewhere. Yes: {fake}.",
    ],
    "read_wrong_thing": [
        "It says 'best before' and then a smudge. Is that what you need?",
        "I'm reading the back now. It says 'keep out of reach of children'.",
        "The screen says 'low battery'. Is that the message you mean?",
    ],
    "device_updating": [
        "Oh, now it says it's updating. It's on four percent. Shall we wait?",
        "It's restarting by itself again. It does this. It takes a while.",
        "There's a little circle going round and round. Is that you doing that?",
    ],
    "cant_find_code": [
        "It wants a code, but I can't find any code. Where would it be?",
        "It says a code was sent. Sent where, though?",
        "I had the code a moment ago and then the screen went dark.",
    ],
    "wrong_button": [
        "I pressed it and now everything is sideways. Is it meant to be sideways?",
        "I clicked the thing and it opened the calculator. Do we need the calculator?",
        "I think I've closed it. Or opened two of them. There are two now.",
    ],
    "slow_internet": [
        "It's still loading. The picture is coming down from the top, line by line.",
        "The internet is slow today. It's always slow when it rains.",
        "It's thinking about it. Let's give it a minute.",
    ],
    "ask_callback": [
        "In case we get cut off, what number can I ring you back on?",
        "Give me your number, would you, in case the battery goes.",
        "What's the direct number for you, so I don't have to explain it all again?",
    ],
    "ask_payment_destination": [
        "And where exactly would the money go? Read it out and I'll write it down.",
        "What do I put in the box where it says who to pay? Letter by letter, please.",
        "How do you want it paid, then? I need all the details to fill this in.",
    ],
    "ask_website": [
        "Which website do I type in? Spell the whole thing out for me.",
        "Where do I go on the internet for that? Letter by letter, please.",
        "What do I put in the bar at the top? The whole address, please.",
    ],
    "ask_company": [
        "Remind me, which company is this? I want to write it on my notepad.",
        "What's the name of your department? They'll ask me later.",
        "Who should I say called? The company, I mean.",
    ],
    "ask_name": [
        "And what's your name? I like to know who's helping me.",
        "Sorry, I didn't catch your name. How do you spell it?",
        "Who should I ask for if I have to ring again?",
    ],
    "ask_steps": [
        "So what are all the steps, start to finish? I'll make a list.",
        "And what happens after that one? I like to know where we're going.",
        "Tell me the whole plan first, then I'll do it.",
    ],
    "ask_app": [
        "What's the program called? How do you spell that?",
        "Which app is it I need? There are so many of them.",
        "What do I search for in the shop, the app shop? The exact name, please.",
    ],
    # Reactions: said right after the other side did the thing in question.
    "calm_them": [
        "I am listening, I am. I was just writing it down. Say the last bit again?",
        "Sorry, sorry. I'm all ears now. Where had we got to?",
        "You're quite right, I do wander off. Tell me just the next step.",
    ],
    "puzzle_gift_card": [
        "A gift card? How lovely. Whose birthday is it?",
        "A gift card, for that? Do I need to wrap it?",
        "There's a whole wall of those in the shop. Which one is it you want, exactly?",
    ],
    "puzzle_crypto": [
        "Is that the kind of coin you can hold? I've got a jar of the ordinary ones.",
        "Bit-what, sorry? How do you spell that?",
        "I've heard of that on the news. Is it heavy?",
    ],
    "note_number": [
        "Let me write that down. Oh, the pen's dried up. Could you read it out again, slowly?",
        "Is that your own number, or the front desk? I like to write down which is which.",
        "I've got the first half. What came after that?",
    ],
    "follow_instruction": [
        "I'm looking for it now. There are a lot of little pictures here. What colour is it?",
        "Right, I'm typing with one finger. Do I need the dots as well?",
        "I've got as far as the button. Do I press it once or twice?",
    ],
    "worry": [
        "Oh no. Is it serious? It was fine this morning.",
        "That doesn't sound good. How can you tell from there?",
        "Oh dear. Was it something I did? I only pressed the one button.",
    ],
    "polite_goodbye": [
        "I'm going to have to go now, my dinner's on. Goodbye.",
        "Well, that's me worn out. I'll have to leave it there. Bye now.",
        "My battery's about to go. Thank you, goodbye.",
    ],
}

ALL_TACTICS = frozenset(DEFAULT_LINES)

# Fixed lines that never come from a model.
DISCLOSURE = "Hello. Just so you know, you're talking to an automated AI assistant."
DISCLOSURE_CONFIRM = "Yes, as I said at the start, I'm an automated AI assistant. Do carry on."
DEFLECTIONS = [
    "Am I a what? Speak up, the line's gone funny.",
    "People do say I go on a bit. What were you saying before that?",
    "What a question. Now, where were we? You'd got to the important part.",
]
MIX_UP_GOODBYE = (
    "I think there may have been a mix-up, so I'll leave it there. "
    "Sorry for the trouble, and take care. Goodbye."
)
