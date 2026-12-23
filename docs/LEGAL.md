# Legal checklist

**This is not legal advice.** The author is a software engineer, not a lawyer. Laws differ by country and state, and you, the operator, are responsible for following yours. Talk to a lawyer before you connect a phone number.

Baitline asks you to set two values: `BAITLINE_JURISDICTION` (for example `US-CA`, `GB`, `DE`, `ET`) and, after you have worked through this page, `BAITLINE_LEGAL_CHECKLIST_CONFIRMED=true`. Audio recording, clips and canary links stay off until you do.

## 1. Recording calls

Recording rules usually fall into two groups:

- **One-party consent.** One person in the call may record it. US federal law is an example: [18 U.S.C. § 2511(2)(d)](https://www.law.cornell.edu/uscode/text/18/2511). It has an exception for recordings made to commit a crime or tort.
- **All-party consent.** Everyone in the call must agree. Several US states and other countries work this way.

Why it matters:

- More than one law can apply to a single call, and you rarely know where a scammer really is. Many guides suggest following the strictest rule.
- Breaking these laws can be a crime, even when the other person is a scammer.
- An AI decoy taking part in a call is a new situation. Do not assume that "the bot is a party to the call" settles the question.
- Turning speech into a transcript may also count as recording or interception where you live. Ask about this specifically, because Baitline stores transcripts by default.

What Baitline does:

- It stores transcripts, not audio, by default.
- It refuses to start with `BAITLINE_STORE_AUDIO=true` unless a jurisdiction is set and this checklist is confirmed.
- Outside places listed as one-party, it also requires `BAITLINE_RECORDING_NOTICE`, which the persona's voice reads out at the start. A notice makes the call less convincing. That is your decision to make, not the software's.
- The starting list is in [`taxonomy/jurisdictions.yaml`](../taxonomy/jurisdictions.yaml). It is cautious and incomplete. Anything missing counts as "unknown" and is treated like all-party consent.

## 2. Saying that it is an AI

Some laws require telling people that they are talking to an AI, and the rules are changing quickly.

- **European Union.** Article 50(1) of the [AI Act](https://eur-lex.europa.eu/eli/reg/2024/1689/oj) covers AI systems that interact directly with people. It has applied since 2 August 2026. Its exception for detecting crime covers systems *authorised by law*, which a private hobby project should not assume it is.
- **United States.** Several states have bot-disclosure laws, often about sales, elections or customer service. California's [Business and Professions Code § 17941](https://leginfo.legislature.ca.gov/faces/codes_displaySection.xhtml?lawCode=BPC&sectionNum=17941) is one example.

What Baitline does: personas say that they are an AI at the start of every conversation on Twilio, Telnyx, WhatsApp and Telegram, and on all channels in EU countries. See [PROVIDERS.md](PROVIDERS.md) for the reasons and for how to record written permission.

## 3. Checklist

Recording and disclosure

- [ ] I know the consent rule for recording where I live, and I have considered the rule where callers may be.
- [ ] I have checked whether transcripts count as recordings there.
- [ ] I have checked whether an AI must be disclosed there.

Personal data

- [ ] I know which privacy law applies to me (GDPR, UK GDPR, CCPA or another). Scammers have rights to their personal data too.
- [ ] I have decided how long I keep transcripts. You can delete a conversation in the dashboard. Baitline does not delete anything on its own.
- [ ] I can answer a request from someone who was caught by mistake.

Limits

- [ ] I will not call or message anyone first.
- [ ] I will not publish anyone's name, number, address or bank details. Accusing the wrong person can be defamation, and many accounts and numbers belong to victims.
- [ ] I will not use bait numbers or addresses where ordinary people are likely to contact them.
- [ ] I have read the terms of my phone, messaging, email and AI providers.

Canary links, if you want them

- [ ] I understand that opening one logs the visitor's time, IP address and user agent on my server, and nothing else.
- [ ] I have checked whether logging IP addresses this way is allowed where I live.

Sharing

- [ ] I give bank accounts and phone numbers only to recipients I have verified, such as a bank's fraud team or the police.
- [ ] I have reviewed a clip from start to end before sharing it.

## 4. If a real person is on the line

Baitline ends politely and flags the conversation when it hears signs of a real customer, a wrong number, or someone who is being forced to work in a scam operation. It never contacts that person again unless you mark the conversation as a scam. Check flagged conversations every day. If somebody may be in danger, contact the police or an anti-trafficking organisation in your country.
