# masking

Hides private details before anything leaves the device, and checks on the server that nothing private is left.

| Export                 | What it does                                                                                                                                                                                                                   |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `masker(choices)`      | One session. `mask(text)` gives the outgoing copy and its `segments`; `values` maps each placeholder to its real value, in memory on the device. The same value gets the same placeholder across the sentence and want titles. |
| `unmask(text, values)` | Real values back in. `null` if the text holds a placeholder this session never made.                                                                                                                                           |
| `leaks(text)`          | What a copy still gives away, ignoring placeholders: contacts, codes, long numbers, money figures. The server refuses a request when this is not empty.                                                                        |
| `findAmounts(text)`    | Money in a sentence: `28k`, `1.5 lakh`, `₹1,20,000`, `$2,000`, `3-5k`, and bare figures of three or more digits. Shared with the reader, so what the reader treats as money is what gets hidden.                               |
| `detect(text)`         | Never-send detectors from the PII spike: Aadhaar, VID, PAN, card, IFSC, UPI, email, account number, vehicle, phone, OTP, password.                                                                                             |

## What is hidden

| Placeholder               | What                                                                                                                                                                                       | Can the person show it?           |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------- |
| `[[AMT1]]`                | Money                                                                                                                                                                                      | No                                |
| `[[NUM1]]`                | Cards, accounts, ids, and any other run of three or more digits that is not a date, time or year                                                                                           | No                                |
| `[[CONTACT1]]`            | Phones (any country), emails, UPI ids                                                                                                                                                      | No                                |
| `[[SECRET1]]`             | OTPs, PINs, passwords                                                                                                                                                                      | No                                |
| `[[NAME1]]`, `[[PLACE1]]` | Capitalised words that are not everyday words, months or weekdays; lower-case words straight after "with", "to", "in", "at", "from", "visit", "meet" and the like; a possessive ("ravi's") | Yes, by tapping (`choices.shown`) |
| `[[HIDDEN1]]`             | Any word or phrase the person tapped to hide (`choices.hidden`), wherever it appears                                                                                                       | Yes                               |

Dates, times, small counts and years stay: Claude needs them to place things.

## What it gets wrong, honestly

- **A lower-case name with no clue around it goes out as typed.** "goa trip, ravi is coming" leaves as written. There is no list of every name, and guessing at every unknown word would hide "pottery" and "kiln" too. The person sees the exact copy and can tap any word.
- **It over-hides.** A capitalised everyday word missing from `src/words.ts` becomes `[[NAME1]]`. That costs Claude some meaning, never privacy.
- **Shapes, not meaning.** A courier number shaped like a phone is hidden as a contact; an order id that passes the card checksum as a card. Both are still hidden, just named oddly.

## Fixed from the spike (`spikes/pii/FINDINGS.md`)

- The OTP phrasing it missed, "The OTP for your … login is 552901", is caught: a few words may sit between "OTP" and "is", but no digits, so "OTP … INR 1299" stays out.
- Phones outside India: country codes (`+44 7700 900123`, `+1 (415) 555-0123`, `+971 50 123 4567`), North American `(415) 555-0123` and `415-555-0123`, and national numbers with a trunk 0 (`020 7946 0958`).
- Overlapping hits now merge into one hidden stretch, so no end of a figure is left in clear.
- After masking, the copy is looked at again as it will read, until nothing new turns up: hiding one stretch can expose a neighbour ("ravi.k@example.com98 76 54" reads as an email once the digits go).
- The spike's people registry and session classes are gone: this product has no contact list to match, and plain functions do the job.

`test/mask.test.ts` plants a card, an account, phones from three countries, an email, an OTP, a name and an amount and checks none of them leave in any form, digits-only included. A property test glues risky pieces together in random orders and checks `leaks` finds nothing in the masked copy. Heavier runs of the same (20,000 cases, glued with spaces, commas and dashes) pass; the property test itself found three faults (a figure glued to a phone, an email glued to digits, a phone-shaped run overlapping a figure), all fixed above.
