# The plan: from today to the goal, with the POC marked

> Every yes takes something from something else you want. Jarvis shows you what, while you can still change it.

Status: approved by the owner on 17 December 2026, then widened the same day (see the next section). Why this is the goal: [What Jarvis is for](./README.md). The people and figures in the examples are invented.

This plan covers the whole goal. Each piece of work has a mark:

| Mark | Meaning |
| --- | --- |
| **POC** | Built for the proof of concept, and kept |
| **THROWAWAY** | Built quickly for the POC and replaced later, because waiting for the lasting version would delay learning |
| **LATER** | Not part of the POC |

**How we choose.** First: does it help prove that a real person finds this useful? If yes and the lasting version is slow to build, we take the throwaway. If both are about as quick, we take the lasting one. If it proves nothing about usefulness, it is LATER, unless people's safety or the privacy promise needs it.

## Changes since approval

The owner's point: **nobody connects mail and money to something they don't trust**, and the product needs both to be worth much. So mail and money join the POC, and privacy stops being a later stage.

- **Mail and money are read on the device.** The browser fetches mail straight from Google and works out balances, bills, income and bookings itself. Our server never touches mail, and mail never goes to Claude. The page's security policy only lets it talk to us and to Google, so the browser enforces this.
- **Sentences are read on the device first.** Claude is asked only when the device isn't sure. Amounts, names and places are hidden before the sentence leaves, and the person sees the exact copy that goes.
- **"Keep it" needs no account.** The key is made on the device and shown once as a code or QR. The server holds only locked records. Passkeys join when the final web address is chosen, because they are tied to it.
- **It lives apart from today's app:** branch `next`, folder `next/`, its own Cloudflare Worker on a temporary address.

Where the sections below differ, this section wins. The stages and the tests for continuing or stopping still hold.

| Was | Now |
| --- | --- |
| 5.1 Bank, card and booking mail, LATER | **POC**, read on the device instead of in the vault |
| 2.1, 2.2, 2.4 Calendar file, sharing, Google Calendar | **POC**, in the first release |
| 3.2, 3.3, 3.6 Encryption, vault, second device | **POC**, opened by a code instead of a sign-in |
| 3.4 Passkey and sign-in | After the final web address is chosen |
| 5.2 Google's review | Still needed before more than 100 people can connect mail. Whether device-only reading avoids the yearly outside assessment is for Google to confirm. |

## 1. The POC on one page

| Release | What a person can do | What we learn |
| --- | --- | --- |
| **R1 Try a yes** | Open a link, see the idea work on a sample week, then type their own wants and try one. No account. Their weeks stay in that browser. | Does it help with a real choice? |
| **R2 Weeks fill up** | Bring in a calendar file, or share a message straight into Jarvis | Is it more useful when they type less? |
| **R3 Keep it** | Keep their weeks safely and open them on a second device, with keys only their devices hold | Do they care enough to keep it? |

```mermaid
flowchart LR
  R1["R1 Try a yes"] --> R2["R2 Weeks fill up"]
  R1 --> R3["R3 Keep it: passkey and vault"]
  R2 --> S4["4 Plans stay true"]
  R3 --> S4
  S4 --> S5["5 Money from mail"]
  S4 --> S6["6 Agents ask first"]
  S5 --> S7["7 The new Jarvis replaces the old"]
  S6 --> S8["8 Two people, one weekend"]
  classDef poc fill:#6cc3c0,color:#131a22,stroke:#131a22
  class R1,R2,R3 poc
```

The coloured boxes are the POC. R2 and R3 are built side by side once R1 is out.

**Why keys come third.** The agreed design keeps each person's data on Cloudflare, encrypted, with keys only their devices hold. Setting up a passkey and a recovery key is the step where a curious friend is most likely to leave, and it says nothing about whether the idea helps. R1 avoids the problem by storing nothing on the server, so there is nothing there to encrypt. R3 then builds the agreed design. Most of R1 carries straight into it.

## 2. The first five minutes (R1)

1. The link opens on a sample week: Meera, an invented person. The screen says "Meera wants to go to Goa. Put it on a weekend."
2. The visitor drops Goa on a weekend. The long run slides to another day and the shop hours lose their place. **That is the payoff, and it comes before any typing.**
3. "Now yours." A short notice says what happens to what they type (section 6).
4. "What do you want?" They type something like "run a half marathon on 21 Feb, long runs on Saturdays".
5. "What else is coming?" They type or paste: "cousin's wedding 23 and 24 Jan".
6. They try a real yes, such as a trip. Things move, or Jarvis says "It fits. Nothing I know of has to move."

Money stays out of sight unless the thing they are trying has a price. Only then does Jarvis ask what they have and when they are paid. Skipping it is fine: "I can't see January's money yet."

## 3. How it works

**One kind of item.** A want, a piece of a want and a dated event are the same record. What differs is when they happen.

| A want can be | Example | What a yes does to it |
| --- | --- | --- |
| Something with a date | A trip on 15 to 17 January | It takes those days. It never moves by itself. |
| A rhythm | Long run on Saturdays | One day moves within its week, or loses its place |
| A project | Opening a shop | Its pieces move or lose their place. With no pieces: "I can't see what this needs yet." |
| Something with no day | An important conversation | It waits, in the person's own words. Jarvis says it can't show its cost. |

**Who decides what.** Claude only turns words into items. Plain, tested code decides what moves and adds up the money. The person says yes or no. Nothing is written while they are trying.

**What Jarvis must admit.** A blank day means "nothing I know of", never "free". A vague date gets "When?". There are no odds, scores or streaks.

**Where the rules are still wrong.** The rules exist as a [sketch](./prototype/rules-sketch.js), not finished code. Known gaps: two long things on one Saturday both "fit"; a weekly rhythm can make every weekend cost the same (in the explainer's own story, once long runs and shop hours repeat every Saturday, 30 January costs as much as 16 January); spending before payday is ignored when looking for the lowest point. R1 says what it knows, and item 2.3 fixes the gaps that real use shows to matter.

## 4. The work

Sizes are S, M or L, as in the existing build plan. The letters and numbers in "Covers" are rows in that plan; "thin" means only the part needed now. Models are the ones doing the building, not the product's own.

### Stage 1: R1, "Try a yes"

| Id | What it delivers | Covers | Needs | Size | Model | How it is checked | Mark |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1.1 | New web app and Worker beside today's code; checks on every change; staging; strict browser security headers from the first day | F1 thin | – | M | Sonnet | Checks pass; headers tested | **POC** |
| 1.2 | The days rules: what moves, what loses its place, what the money says, when to say "I don't know" | F2 shape, D1 and D4 thin | – | M | Opus | Worked examples and random-case tests | **POC** |
| 1.3 | Words to items: one Claude call that proposes items, with identifiers masked first | F3, F12 and E1 thin | 1.1 | M | Opus | 40 graded sentences; planted private values never leave | **POC** |
| 1.4 | Invite code in the link, a daily limit per code, and the open endpoint that 1.3 sits behind | – | 1.1 | S | Haiku | Wrong code refused; limit holds | **THROWAWAY**, replaced by 3.4 and 3.5. Sign-in first would add a step before any value. |
| 1.5 | The weeks, the try sheet and the sample week, on phone and desktop | F5 thin | 1.1, 1.2 | M | Sonnet | Journeys at both sizes; accessibility checks | **POC** |
| 1.6 | First run, the say box, one want on its own, undo | F5 and F12 thin | 1.3, 1.5 | M | Sonnet | Journeys for the criteria in section 7 | **POC** |
| 1.7 | Weeks kept in this browser only, with "save a copy" and "open a copy" | – | 1.2 | S | Sonnet | Survives a reload; a copy restores everything | **THROWAWAY**, replaced by 3.3 and 3.6. The vault would hold up the first feedback. The record shape is the lasting one, so moving in is a copy. |
| 1.8 | Before the link goes out: the notice, "delete everything", "tell the maker" with an exact preview, and counts without text | F7 and Q3 thin | 1.4, 1.6, 1.7 | S | Sonnet | Planted values found in no log or count | **POC** |
| 1.9 | A hand check on a real Android phone, iPhone and desktop, including whether each supports passkey unlock | P0-1 and P0-4, part | 1.6 | S | Owner | Checklist | **POC** |

Order, at most four at once: 1.1 and 1.2, then 1.3, 1.4, 1.5 and 1.7, then 1.6, then 1.8 and 1.9.

### Stage 2: R2, "Weeks fill up"

| Id | What it delivers | Covers | Needs | Size | Model | How it is checked | Mark |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2.1 | Calendar file import, read on the device. Calendar ids stay inside the private part of the record. | D8 thin | 1.7 | S | Sonnet | Files from Google, Outlook and Apple | **POC** |
| 2.2 | Share a message into Jarvis on Android. The text is handled on the phone and never put in a web address. | B3 thin | 1.6 | S | Sonnet | A planted value appears in no request address or log | **POC** |
| 2.3 | Rule fixes that R1 shows to matter, "that week has room for one" for flexible rhythms, and what an earlier project date gives up | D1 and D4 thin | 1.2 | M | Opus | New worked examples | **POC** |
| 2.4 | Google Calendar read live in the browser, from a separate page that can't touch the person's weeks. Starts only if 2.1 proves a fuller calendar helps. | D8 thin | 2.1 | M | Opus | Journey with a test account | **POC** |

### Stage 3: R3, "Keep it"

This is the Cloudflare and keys design, in its first thin and lasting form.

| Id | What it delivers | Covers | Needs | Size | Model | How it is checked | Mark |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3.1 | The decision record: key names, recovery key strength, what the server may see, the web address passkeys are tied to | P0-3 | 1.9 | S | Opus | Owner approves | **POC** |
| 3.2 | The encryption package, lifted from the Phase 0 spike | F4 thin | 3.1 | S | Sonnet | Shared test vectors in browser and server | **POC** |
| 3.3 | The vault: one private store per person, holding locked records, plus the test that looks for leaks | F8 thin | 3.1 | M | Sonnet | No readable text in the store or logs | **POC** |
| 3.4 | Sign-in, passkey unlock and recovery key. Deleting an account or changing keys needs proof of the key, not only a Google sign-in. "Sign out everywhere" makes old copies unreadable. | F9, F14 thin | 3.2, 3.3 | L | Opus | With and without passkey support; a stolen session can't read or destroy anything | **POC** |
| 3.5 | Words to items inside the vault: the device lends keys for the want titles only, and they are dropped before Claude is called | F11, F12 thin | 1.3, 3.4 | M | Opus | No key is held while Claude is answering | **POC** |
| 3.6 | Moving in from the browser copy, a second device, full export, delete | F10, F14 thin | 3.4 | M | Sonnet | Everything arrives; nothing is left behind unsaid | **POC** |
| 3.7 | A fresh security review before anyone new is invited | H1 thin | 3.5, 3.6 | S | Opus | No serious finding open | **POC** |

### Stage 4: "My plans stay true while I live"

| Id | What it delivers | Covers | Needs | Size | Mark |
| --- | --- | --- | --- | --- | --- |
| 4.1 | Today: what's left, and a quiet "Run?" that one tap answers. Silence is fine. | D1, D9 thin | R3 | M | **LATER** |
| 4.2 | A missed piece looks for a new day, and shows what that would push | P1 thin | 4.1 | M | **LATER** |
| 4.3 | Jobs that run when a device is online and lends keys; content-free wake-ups | F11 in full | 3.5 | L | **LATER** |
| 4.4 | The Android app: share, voice, notifications, background helper | F13, P0-2, B3, B4 | 4.3 | L | **LATER** |
| 4.5 | A place for how you feel, kept in your words beside the want it is about | D2 | R3 | M | **LATER** |
| 4.6 | A log of what each answer read, removing one lost device, adding one by QR code | F9, F11 | 3.4 | M | **LATER** |

### Stage 5: "Money shows up without typing"

| Id | What it delivers | Covers | Needs | Size | Mark |
| --- | --- | --- | --- | --- | --- |
| 5.1 | Bank, card and booking mail read as a job under a key your device lends | D5, B9 | 4.3 | L | **LATER** |
| 5.2 | Google's review for reading mail, including a yearly outside security assessment | – | 5.1 | M | **LATER** |
| 5.3 | "This booking just landed on your shop weekend", while it can still be undone | P1, P2 | 5.1 | M | **LATER** |
| 5.4 | Share a misread mail safely: a made-up copy with the same fault, shown before it goes | E5 | 5.1 | M | **LATER** |

### Stage 6: "Agents ask me first"

| Id | What it delivers | Covers | Needs | Size | Mark |
| --- | --- | --- | --- | --- | --- |
| 6.1 | One question any assistant can ask before it books or buys. It hears yes, no, cheaper or wait, never why. | M1, M2 | 4.3 | L | **LATER** |
| 6.2 | Standing permission for small things, and limits on fishing for your balance | A2, M1 | 6.1 | M | **LATER** |
| 6.3 | Find out whether a payment can be made to need your yes. Today nothing forces an agent to ask. | new | 6.1 | S | **LATER** |

### Stage 7: "The new Jarvis replaces the old one"

| Id | What it delivers | Covers | Needs | Size | Mark |
| --- | --- | --- | --- | --- | --- |
| 7.1 | Health, focus, notes, journal and reflections rebuilt around wants. Each must pass the goal's test first. | D2, D3, D6, D7 | 4.3 | L | **LATER** |
| 7.2 | Answer quality measured on invented data; model chosen by results | E1 to E4 | 3.5 | M | **LATER** |
| 7.3 | Moving today's users across, each sealed to their own key; the old servers switched off | H1, H2 | 7.1 | L | **LATER** |

Today's Jarvis keeps running, unchanged, until 7.3.

### Stage 8: "Two people find the weekend that costs both least"

| Id | What it delivers | Covers | Needs | Size | Mark |
| --- | --- | --- | --- | --- | --- |
| 8.1 | Two Jarvises compare weekends; neither says why one is bad | B18, new | 6.1 | L | **LATER** |
| 8.2 | Running the model on your own devices, when that is good enough | B20, B21 | 7.2 | L | **LATER** |

## 5. What gets thrown away

Two small pieces, both in R1: the invite code with its open endpoint (1.4), and browser-only storage (1.7). The rules, the screens, the masking, the prompt and its graded sentences, and the record shape all carry on.

## 6. What we tell people, before they type

R1 shows this, and each claim must be true in the code before the link goes out:

> Your weeks stay in this browser. We don't keep a copy, so if the browser clears them they're gone. When you send a sentence, it and the names of your wants pass through our server to Claude, made by Anthropic, which turns them into plans. We hide card, bank account, ID and Indian phone numbers. Other names, places and amounts go as you typed them, so don't type passwords or codes. We don't store what you write. Anthropic may keep it for a limited time. We count taps, and read only what you choose to send us.

Before release, add Anthropic's published retention period. On an iPhone the browser may clear stored pages after a while without use, so R1 suggests saving a copy.

R3 changes the first lines: the server then holds a locked copy, only the person's devices hold the keys, and the server reads the names of their wants for a moment when they send a sentence. If they lose every way to unlock it, nobody can open it, including us.

We never say "your data never leaves your device" or "anonymous". Neither would be true.

## 7. R1 is done when

- **AC1:** When someone opens the link, Jarvis shows the sample week, and dropping the trip moves something, with no sign-in and no typing.
- **AC2:** When they type a dated want, a rhythm and a dated event, Jarvis puts all three in their weeks, and asks "When?" if a date is vague.
- **AC3:** When a yes lands on a piece of something else, Jarvis shows that piece move or lose its place. Yes keeps it, No changes nothing, undo puts it back.
- **AC4:** When nothing is in the way, Jarvis says "It fits. Nothing I know of has to move." It never calls a day free.
- **AC5:** When the thing being tried has no price, Jarvis shows no money. When it has one and Jarvis lacks the figures, it says it can't see that month's money.
- **AC6:** When a sentence contains a planted card, account, ID or phone number, that number reaches neither Claude nor our logs.
- **AC7:** When they reload, their weeks are still there. When they choose "delete everything", nothing is left in the browser.
- **AC8:** When the daily limit is reached, Jarvis says so in one line, and everything except new sentences still works.

## 8. What we learn, and what we do about it

Share R1 with 5 to 10 people. That is too few for percentages, so the evidence is a 15-minute talk with each after two weeks. The counts only help us ask better questions: opened the sample, typed something of their own, tried a yes, something moved, came back.

Big choices come up only a few times a month, so each person is also asked to bring one real choice they are facing.

| What we see | What we do |
| --- | --- |
| Three or more tried a real choice of their own, and two can name an answer or a date they changed | **Continue**: finish R2 and R3, then invite more people |
| They try it but nothing moves, because Jarvis knows too little | **Change**: put everything into R2 |
| Things move, but people say the moves are wrong | **Change**: fix the rules (2.3) before anything else |
| Sentences are often misread | **Change**: grow the graded sentences and improve 1.3 |
| Even with full weeks, nobody can name a choice it helped with | **Stop** and rethink the weeks before building R3 further |

**The riskiest assumption:** people will tell Jarvis enough about what's coming for a yes to move something. R1 tests it directly, and R2 is the answer if it fails.

**The second:** Haiku can turn casual sentences into correct dates and rhythms. No real Claude call has been made in the Phase 0 work yet, so 1.3 makes the first and grades 40 sentences before any screen depends on it.

## 9. Cost and limits

- Cloudflare's paid plan is $5 a month. A sentence costs well under a cent on Haiku 5.5. A limit of 40 a day per person keeps the worst case at a few cents each.
- Spending limits are set at both Cloudflare and Anthropic, and the invite code can be switched off at once.
- Reading Google Calendar caps an unreviewed app at 100 people and shows them a warning. Reading Gmail needs a yearly outside security assessment once it goes through our server. That is why mail is in stage 5.
- Passkey unlock works in Chrome and Edge on the desktop. Sources disagree about iPhones, so 1.9 checks a real one before 3.1 decides anything.

## 10. Proposed changes to the older build plan

The goal makes some earlier ideas unnecessary. Nothing is deleted until the owner agrees.

| Rows | Proposal | Why |
| --- | --- | --- |
| Day packer in D1, B10, B11, B13, B14 | Drop | Jarvis shows what a yes does; it doesn't fill your day |
| X4, B15, X6, P5 | Drop | They need complete records or forecasts. Most of life is never logged, and forecasting failed our test. |
| B19 | Drop | Other agents run errands; Jarvis is what they ask |
| F6, K1 to K4 | Much later | Arranging pages doesn't show what a yes costs |
| C1, C2, B5, B7, B12, B23, B24 | Much later | Useful, but none of them tests the goal |

## 11. Decisions for the owner

1. **Is it right that R1 has no account and no keys?** Recommended: yes. It gets to real feedback with the least in the way, and stores nothing on the server. The cost is that a person's weeks live in one browser until R3.
2. **Start R3 as soon as R1 is out, or wait for the two-week talks?** Recommended: start with 3.1 to 3.3 straight away, since they are needed whatever people say, and hold 3.4 onwards until the talks.
3. **Which web address will it live at?** Recommended: choose before 3.1. Passkeys are tied to it, so changing it later means everyone sets up again.
4. **Are the drops in section 10 right?** Recommended: yes. Anything you still want moves back to LATER.
