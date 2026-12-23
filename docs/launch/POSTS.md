# Launch post drafts

Nothing here has been posted. Before posting: make the repository public, finish a real test call, and replace anything in [brackets]. Use only numbers you measured yourself. Check each community's rules on the day; we could not read r/scambait's rules from our build machine.

## Hacker News

**Title:** Show HN: Baitline – Self-hosted AI decoys that keep scammers talking

> I built an open-source, self-hostable scambaiter. Scammers call, text or email a bait number or address, and a rambling AI character answers. Margaret, 74, would love to help, but the runner beans have gone berserk.
>
> The useful part is what comes out: a structured report for each conversation, with every phone number, domain or wallet linked to the exact line where the scammer said it.
>
> Some design choices I would like feedback on:
>
> - A state machine decides the tactic (confuse, comply badly, "it's updating", extract). The language model only writes the sentence, and it can be switched off.
> - Every reply passes a filter. Only generated fake details can be spoken: cards that fail Luhn, 555-01xx numbers.
> - It cannot start a conversation. Sending needs a one-time permit that only an inbound message can produce.
> - Phone numbers and bank accounts are never published, because they often belong to other victims.
> - Most phone providers' terms do not allow an AI that hides what it is, so on those channels the character says so first. I would like to hear how much that hurts, and whether any provider allows the alternative.
>
> It runs fully locally (Whisper, Kokoro or Piper, any OpenAI-compatible model). It has not been tested against real scammers at scale: the results in the repository are simulations and are labelled that way.
>
> Python, FastAPI, Pipecat, React. AGPL-3.0. https://github.com/DevSurafel/baitline

## Reddit (scambaiting communities)

Read the rules first. Many ban self-promotion, links or AI content. Ask the moderators before posting, and do not post if they say no.

**Title:** I made a free, open-source AI that wastes scammers' time. Looking for persona ideas

> Hi all. I am the developer, so this is my own project. It is free and open source, and there is nothing to buy.
>
> Baitline answers scam calls, texts and emails with AI characters who are friendly, confused and never quite manage the next step. It collects what the scammer reveals so it can be reported.
>
> It never calls anyone first, never insults anyone, and masks names and numbers in clips.
>
> What I would love from people who do this by hand: which stalls work best, and which characters keep them on the line longest?
>
> [link to the repository, if the rules allow it]

## LinkedIn

> People in the US reported losing about $16 billion to fraud in 2025, the highest figure the FTC has recorded.
>
> Banks and telecoms can already buy AI decoys that keep scammers busy and learn from them. Communities, universities and small organisations could not, so I built an open-source one.
>
> Baitline answers scam calls and messages with fictional characters. Each conversation becomes a structured report with evidence, which a person reviews before anything is shared. Bank accounts and phone numbers go only to trusted recipients, because they often belong to victims.
>
> It is an early release, tested in simulation so far. If you work in fraud prevention, telecom or research and would like to try it, I would be glad to talk.
>
> https://github.com/DevSurafel/baitline
>
> Source: https://www.ftc.gov/news-events/news/press-releases/2026/06/ftc-data-show-people-reported-losing-3-point-5-billion-imposter-scams-2025

## Outreach to scambaiting creators

> Subject: Open-source AI scambaiter, would you like to break it?
>
> Hi [name],
>
> I am Surafel, a software engineer. [One honest sentence about a video of theirs you actually watched.]
>
> I have built Baitline, a free and open-source project in which AI characters answer scam calls and keep them going. You can try it in a browser by playing the scammer yourself, with no phone needed.
>
> I am not asking for a promotion. You know how scammers really behave, and I would value ten minutes of you trying to break it, or telling me what a character should do differently. If you ever want to use it in a video, clips mask names and numbers automatically.
>
> https://github.com/DevSurafel/baitline
>
> Thank you, and thanks for the work you do,
> Surafel
