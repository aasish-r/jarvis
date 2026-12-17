// Reading HTML, dates, calendar files, statements and mail files. All content invented.
import { describe, expect, it } from "vitest";
import { parseHeaders } from "../src/eml.ts";
import {
  foldSeries,
  htmlToText,
  readEml,
  readIcs,
  readLetter,
  readMbox,
  readStatement,
  signedBy,
} from "../src/index.ts";
import { figures } from "../src/money.ts";
import { dates } from "../src/when.ts";

describe("htmlToText", () => {
  it("never shows script, style or hidden text, and decodes entities", () => {
    const t = htmlToText(`<html><head><title>T</title><style>p{}</style><script>alert("x")</script></head>
<body><span style="display: none">secret preheader Rs 99,999</span><p hidden>also hidden</p>
<p>Paid &#8377;1,200 &amp; more&nbsp;today</p><!-- a comment Rs 5 --><img src=x onerror="bad()"></body></html>`);
    expect(t).toBe("Paid ₹1,200 & more today");
  });

  it("keeps table rows on their own lines and pairs a header row with its values", () => {
    const t = htmlToText(
      "<table><tr><th>Due</th><th>Minimum</th><th>By</th></tr><tr><td>Rs 10</td><td>Rs 1</td><td>5 Jan 2027</td></tr></table>",
    );
    expect(t).toBe("Due: Rs 10\nMinimum: Rs 1\nBy: 5 Jan 2027");
  });

  it("survives broken markup", () => {
    expect(htmlToText("<p>one<td>two<p>three <b>four")).toBe("one | two\nthree four");
    expect(htmlToText('<a href="x>y">link</a> < 5 and > 2')).toBe("link < 5 and > 2");
  });
});

describe("money figures", () => {
  it("reads rupees as written, and never a bare number, a unit or a foreign price as rupees", () => {
    const v = (t: string) => figures(t).map((f) => [f.value, f.foreign]);
    expect(v("Rs.1,23,456.50 and INR 500 and ₹ 2,000 and Rs 99/- and Rs. INR 1,06,621.62")).toEqual([
      [123456.5, false],
      [500, false],
      [2000, false],
      [99, false],
      [106621.62, false],
    ]);
    expect(v("card ending 5000, Mrs 500, 10 points, 12,345,67 Rs")).toEqual([]);
    expect(v("Total Due: Rs. 5,230.00 Min Due")).toEqual([[5230, false]]);
    expect(v("USD 12.99")).toEqual([[12.99, true]]);
    expect(v("balance 1,99,473.16")).toEqual([[199473.16, false]]);
  });
});

describe("dates", () => {
  it("reads every month the way Indian mail writes it", () => {
    const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    names.forEach((m, i) => {
      expect(dates(`on 03-${m.toUpperCase()}-26`, "2026-12-17")[0]?.day).toBe(
        `2026-${String(i + 1).padStart(2, "0")}-03`,
      );
    });
    expect(dates("on 5 September 2027", "2026-12-17")[0]?.day).toBe("2027-09-05");
    expect(dates("Sept 5, 2027", "2026-12-17")[0]?.day).toBe("2027-09-05");
  });

  it("reads day first, and guesses a missing year towards the side it is asked", () => {
    expect(dates("05/01/2027", "2026-12-17")[0]?.day).toBe("2027-01-05");
    expect(dates("Fri, 15 Jan", "2026-12-17", "future")[0]?.day).toBe("2027-01-15");
    expect(dates("on 15 Dec", "2026-12-17", "past")[0]?.day).toBe("2026-12-15");
    expect(dates("31/02/2027 and 10:30", "2026-12-17")).toEqual([]);
  });
});

describe("readIcs", () => {
  const ics = `BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:yoga-1
DTSTART;TZID=Asia/Kolkata:20270105T070000
DTEND;TZID=Asia/Kolkata:20270105T080000
RRULE:FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20270331T000000Z
EXDATE;TZID=Asia/Kolkata:20270112T070000
SUMMARY:Yoga
END:VEVENT
BEGIN:VEVENT
UID:yoga-1
RECURRENCE-ID;TZID=Asia/Kolkata:20270114T070000
DTSTART;TZID=Asia/Kolkata:20270115T070000
DTEND;TZID=Asia/Kolkata:20270115T080000
SUMMARY:Yoga
END:VEVENT
BEGIN:VEVENT
UID:wedding-1
DTSTART;VALUE=DATE:20270123
DTEND;VALUE=DATE:20270125
SUMMARY:Cousin’s wedding\\, Pune
END:VEVENT
BEGIN:VEVENT
UID:call-1
DTSTART:20270108T033000Z
DTEND:20270108T050000Z
SUMMARY:Call with Ravi
END:VEVENT
BEGIN:VEVENT
UID:gone-1
DTSTART;VALUE=DATE:20270201
SUMMARY:Cancelled thing
STATUS:CANCELLED
END:VEVENT
BEGIN:VEVENT
UID:rent-1
DTSTART;VALUE=DATE:20270101
RRULE:FREQ=MONTHLY;BYMONTHDAY=1
SUMMARY:Pay rent
TRANSP:TRANSPARENT
END:VEVENT
BEGIN:VEVENT
UID:fortnight-1
DTSTART;TZID=Asia/Kolkata:20270104T180000
DTEND;TZID=Asia/Kolkata:20270104T190000
RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=MO
SUMMARY:Book club
END:VEVENT
END:VCALENDAR`;
  const facts = readIcs(ics, { timeZone: "Asia/Kolkata", from: "2027-01-01", to: "2027-02-14" });
  const byTitle = (t: string) => facts.filter((f) => f.kind === "event" && f.title === t);

  it("keeps a weekly rhythm as one rule, with its skipped and moved days", () => {
    const yoga = byTitle("Yoga");
    expect(yoga).toHaveLength(2);
    expect(yoga[0]).toMatchObject({
      from: "2027-01-05",
      hours: 1,
      repeats: { days: "-T-T---", until: "2027-03-31", skip: ["2027-01-12", "2027-01-14"] },
    });
    expect(yoga[1]).toMatchObject({ from: "2027-01-15", to: "2027-01-15", hours: 1 });
  });

  it("reads all-day spans, UTC times in the person's zone, and leaves cancelled events out", () => {
    expect(byTitle("Cousin’s wedding, Pune")[0]).toMatchObject({ from: "2027-01-23", to: "2027-01-24", hours: null });
    expect(byTitle("Call with Ravi")[0]).toMatchObject({ from: "2027-01-08", hours: 1.5 });
    expect(byTitle("Cancelled thing")).toHaveLength(0);
  });

  it("reads a time in a zone name it doesn't know as written, not as UTC", () => {
    const outlook =
      "BEGIN:VEVENT\nUID:o1\nDTSTART;TZID=India Standard Time:20270108T223000\nDTEND;TZID=India Standard Time:20270108T233000\nSUMMARY:Late call\nEND:VEVENT";
    expect(readIcs(outlook, { timeZone: "Asia/Kolkata" })[0]).toMatchObject({ from: "2027-01-08", hours: 1 });
  });

  it("takes no time for a transparent reminder, and writes out repeats the rules can't hold", () => {
    expect(byTitle("Pay rent")[0]).toMatchObject({ hours: 0, repeats: { at: 1 } });
    expect(byTitle("Book club").map((f) => f.kind === "event" && f.from)).toEqual([
      "2027-01-04",
      "2027-01-18",
      "2027-02-01",
    ]);
  });
});

describe("foldSeries", () => {
  it("folds weekly instances into a rule, with a missing week skipped and a moved one kept apart", () => {
    const w = (from: string, was?: string) => ({
      ref: `run@${from}`,
      series: "run",
      title: "Run club",
      from,
      to: from,
      hours: 1,
      ...(was ? { was } : {}),
    });
    const facts = foldSeries(
      [w("2027-01-06"), w("2027-01-13"), w("2027-01-21", "2027-01-20"), w("2027-02-03"), w("2027-02-10")],
      "Google Calendar",
      "2026-12-17",
      "2027-03-10",
    );
    expect(facts[0]).toMatchObject({
      repeats: { days: "--W----", until: "2027-02-10", skip: ["2027-01-20", "2027-01-27"] },
    });
    expect(facts[1]).toMatchObject({ from: "2027-01-21", title: "Run club" });
  });
});

describe("readStatement", () => {
  it("reads an export with withdrawal and deposit columns and a preamble", () => {
    const csv = `Account Statement,,,,,,
Account No: XXXXXXXX4821,,,,,,
,,,,,,
Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance
01/12/26,UPI-ASHA RENTALS-asha@okaxis-ref123,000123,01/12/26,"25,000.00",,"60,500.00"
03/12/26,NEFT CR-NORTHWIND TECH SALARY,000124,03/12/26,,"84,500.00","1,45,000.00"
05/12/26,POS CAFE AROMA,000125,05/12/26,640.00,,"1,44,360.00"
06/12/26,CC PAYMENT HDFC CARD,000126,06/12/26,"12,000.00",,"1,32,360.00"
,Opening balance,,,,,
`;
    const r = readStatement(csv, { ref: "hdfc-dec", account: "HDFC Bank account ••4821" });
    expect(r.why).toBeUndefined();
    expect(r.facts.map((f) => [f.kind, "amount" in f ? f.amount : 0, f.on])).toEqual([
      ["spent", 25000, "2026-12-01"],
      ["income", 84500, "2026-12-03"],
      ["spent", 640, "2026-12-05"],
      ["paid", 12000, "2026-12-06"],
      ["balance", 132360, "2026-12-06"],
    ]);
    expect(r.facts[1]).toMatchObject({ salary: true, from: "Salary" });
  });

  it("reads a signed amount with a Dr/Cr column", () => {
    const csv =
      "Sl. No.\tTransaction Date\tValue Date\tDescription\tChq / Ref No.\tAmount\tDr / Cr\tBalance\tDr / Cr\n1\t14-12-2026\t14-12-2026\tUPI/RAVI S/ravi@okicici\t1\t450.00\tDR\t9,550.00\tCR\n2\t15-12-2026\t15-12-2026\tIMPS/MEERA K\t2\t1,000.00\tCR\t10,550.00\tCR\n";
    const r = readStatement(csv);
    expect(r.facts.map((f) => f.kind)).toEqual(["spent", "income", "balance"]);
    expect(r.facts[0]).toMatchObject({ amount: 450, where: "Ravi S" });
  });

  it("names a payee in words, without the bank's codes", () => {
    const csv = [
      "Date,Narration,Withdrawal,Deposit,Balance",
      "15/12/26,BIL*TATAPOWER ELECTRICITY,1800.00,,103300.00",
      "16/12/26,POS 4111XXXX1111 LARKSPUR FOODS,640.00,,102660.00",
      "16/12/26,UPI-RAVI S-ravi@okicici-123456789012,300.00,,102360.00",
      "17/12/26,NEFT-HDFC0001234-MEERA IYER,,5000.00,107360.00",
    ].join("\n");
    const names = readStatement(csv).facts.flatMap((f) =>
      f.kind === "spent" ? [f.where] : f.kind === "income" ? [f.from] : [],
    );
    expect(names).toEqual(["Tatapower Electricity", "Larkspur Foods", "Ravi S", "Meera Iyer"]);
  });

  it("says why instead of guessing when columns or dates are unclear", () => {
    expect(readStatement("foo,bar\n1,2\n").why).toMatch(/columns/);
    const mixed = "Date,Description,Amount\n13/01/2027,A,-5\n01/13/2027,B,-6\n";
    expect(readStatement(mixed)).toEqual({ facts: [], why: expect.stringMatching(/day-first or month-first/) });
  });
});

describe("mail files", () => {
  const eml = [
    "Authentication-Results: mx.example.net; dkim=pass header.d=hdfcbank.net; spf=pass",
    "Authentication-Results: fake; dkim=pass header.d=evil.example",
    "From: HDFC Bank InstaAlerts <alerts@hdfcbank.net>",
    "Subject: =?UTF-8?B?4p2XIFlvdSBoYXZlIGRvbmUgYSBVUEkgdHhu?=",
    "Date: Tue, 8 Dec 2026 23:40:00 +0530",
    "Message-ID: <abc123@example>",
    'Content-Type: multipart/alternative; boundary="b1"',
    "",
    "--b1",
    "Content-Type: text/plain; charset=utf-8",
    "Content-Transfer-Encoding: quoted-printable",
    "",
    "Rs.450.00 has been debited from account 4821 to VPA ravi.s@okicici RAVI S o=",
    "n 08-12-26.",
    "--b1",
    "Content-Type: text/html; charset=utf-8",
    "Content-Transfer-Encoding: base64",
    "",
    btoa("<p>Rs.450.00 has been debited from account 4821 to VPA ravi.s@okicici RAVI S on 08-12-26.</p>"),
    "--b1--",
    "",
  ].join("\r\n");

  it("reads headers, parts and the top signer only", () => {
    const l = readEml(eml);
    expect(l).toMatchObject({
      id: "abc123@example",
      subject: "❗ You have done a UPI txn",
      on: "2026-12-08",
      signedBy: "hdfcbank.net",
    });
    expect(l?.text).toContain("RAVI S on 08-12-26.");
    expect(l?.html).toContain("<p>");
    expect(readLetter(l as NonNullable<typeof l>)[0]).toMatchObject({ kind: "spent", amount: 450 });
  });

  it("puts the day in the person's zone when asked", () => {
    expect(readEml(eml, { timeZone: "UTC" })?.on).toBe("2026-12-08");
    expect(readEml(eml.replace("23:40:00 +0530", "23:40:00 +0000"), { timeZone: "Asia/Kolkata" })?.on).toBe(
      "2026-12-09",
    );
  });

  it("splits an mbox", () => {
    const box = `From 1@xxx Mon Dec 07 10:00:00 2026\n${eml.replace("abc123", "one")}\nFrom 2@xxx Mon Dec 07 10:00:00 2026\n${eml.replace("abc123", "two")}`;
    expect(readMbox(box).map((l) => l.id)).toEqual(["one@example", "two@example"]);
  });

  it("trusts no signer when the provider's own line has none", () => {
    expect(signedBy(parseHeaders("Authentication-Results: mx; dkim=fail header.d=hdfcbank.net"))).toBeUndefined();
  });
});
