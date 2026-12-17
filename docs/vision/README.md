# What Jarvis is for

> Every yes takes something from something else you want. Jarvis shows you what, while you can still change it.

This is the goal of the product. It is the direction, not a description of today's app: today's Jarvis does not do this yet. Features are judged against it (see the last section).

Watch the explainer first if you prefer: [`jarvis-explainer.mp4`](./jarvis-explainer.mp4), about two minutes, computer-generated voice, with an invented person. Captions: [`captions.vtt`](./captions.vtt). How we get there, with the proof of concept marked: [the plan](./plan.md). The clickable screens are in [`prototype/weeks.html`](./prototype/weeks.html).

## Meera's evening

Meera is invented, to keep this concrete. She is opening a pottery shop on 28 February and running a half marathon on 21 February. On a Thursday evening her friend Ravi messages: "Goa, 15 to 17 January?"

**Without Jarvis.** She glances at her calendar. Mid-January looks empty, so she says yes. The cost turns up weeks later, in pieces. The long run she needed before the race was on the Goa Saturday, so it never happens. The five hours she meant to give the shop that day are gone. January's money turns out tight. Nothing was hidden. It was spread across places that never met at the moment she said yes.

**With Jarvis.** She sees her coming weeks, each colour a thing she cares about. She drops Goa on the weekend of 16 January and two things react. The long run moves to Tuesday. The shop hours have nowhere to go. A line underneath says January gets tight.

She tries the weekend of 30 January. The run and the shop stay put. January is still tight, because the same trip costs the same money in the same month. But she knows before she answers Ravi, not after.

Jarvis did not decide for her, warn her or score her. It showed what moves.

## Why it happens

The cost of a yes is real, but no single place can see it. Her calendar knows her days. Her bank knows her money. Neither knows that the empty Saturday was going to hold her long run, or that January's spare money was meant for the shop. Nothing knows what she wants.

This only has to work a few times a month. Most days hold no real choice. Now and then a trip, a big purchase or a promised weekend comes up, and those few choices move most of the money and time.

## The rules of the idea

- **Start from wants, not a balance.** The question is not "can I afford this?" but "what does this push out?" A want competes with other wants.
- **Show cost by things moving.** No alerts, scores, streaks or odds. Money appears only when a decision involves money.
- **A blank means "I don't know".** Never "free", never zero. An empty Saturday is not a promise.
- **Nobody logs everything.** Jarvis collects what it can before asking, asks only when the answer would change something, and shows what each claim rests on.
- **The person decides.** A plan never locks. Jarvis does not run errands: booking, buying and messaging belong to other agents.
- **A want is not always a purchase.** It can be a dated event, a project, or a rhythm such as a weekly run. Each shows what it displaces in its own way.

## What we tested, and what failed

An earlier version of the idea forecast a person's next two months and gave odds. We wrote the pass mark down first: hide 60 days of real records, forecast them, and beat the plain guess "same as last month" on at least three of four measures. It won two, so it failed.

So Jarvis gives no odds and makes no predictions about a person. It shows what is known and what moves.

## How the cost reaches someone who does not log

Nobody opens an app to say "I'm about to decide". The choice happens in a chat, at a counter, on a booking site. So the cost has to arrive by one of four routes:

1. **Already visible.** Her weeks show what is spoken for, so one glance at 16 January shows it is not empty.
2. **An agent asks first.** An agent booking Goa asks Jarvis before it pays. Jarvis puts the question to her with what moves.
3. **A trace arrives.** A confirmation or invite lands in her mail, and Jarvis speaks up while it can still be undone.
4. **She asks.** She types "what if Goa in mid-January?" or hands over a quote or an invite.

**Where it fails.** If none of these happens, Jarvis learns late, after the money has gone. It can still correct the plan from there, but the moment to choose has passed. Two limits are real today: route 1 needs Jarvis to know what is coming, and route 2 needs agents that ask, which nothing makes them do yet.

## Agents asking first

An agent sends an offer and up to three ways to pay. Jarvis answers with one of four words: yes, no, cheaper or wait. Meanwhile the person sees the offer as what each option moves.

"Wait" matters. An agent that gets instant answers can probe for a person's exact spendable amount by asking about different amounts. Holding the answer until the person decides closes that. Some things still leak: how fast she answers, which option she picks, her pattern of yeses over months. And nothing yet forces an agent to ask, so this is a proposal.

## Privacy, in true words

Privacy is the product's core promise, so the wording matters. This describes the design being built (issue #623). Today's app does not work this way yet: its server can read what people store in it.

- Keys are created and kept on the person's own devices, unlocked by a passkey, with a recovery key. The server stores ciphertext plus ids, dates and status.
- While a chat turn runs, the server does see the records the device granted for that turn, in memory, and drops them when done.
- Identifiers are masked before the model is called, so the model sees masked text. It still sees the substance of what was asked, and names Jarvis doesn't recognise are not masked.
- Never say "your data never leaves your device". Never say "anonymous". Shared debugging samples, if offered, are previewed exactly and still reveal something.

## Using the goal to judge a feature

Ask four plain questions:

1. Does it help someone see what a yes would take from something else they want, before they answer?
2. Does it work when they have logged nothing, treating gaps as "unknown" and not as "free"?
3. Does it show cost by what moves, with money only when money decides?
4. Does it keep the person in charge, without a new noun, score, odds or errand?

If the answer to the first is no, it is probably not what Jarvis is for. If the answer to any of the others is no, change the feature until it is yes.

## Status

The goal was adopted on 17 December 2026. The app today does not yet show what a yes displaces: it does not know enough about coming weeks, and the weeks screen is a prototype only.
