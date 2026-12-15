// Hand-labelled sample for detector precision/recall. All values synthetic.
// Each line: [text, expected hits as [type, exact value]]. "name" = registry hit.
export const SAMPLE: [string, [string, string][]][] = [
  // --- positives: bank / UPI alerts
  ["Rs.1,299.00 debited from HDFC Bank Card 4110739000499717 at SWIGGY on 14-12-26.", [["card", "4110739000499717"]]],
  ["Your a/c no. 50100482193377 is credited by Rs.25,000.00 on 01-Dec-26 by NEFT.", [["account_number", "50100482193377"]]],
  ["Sent Rs.500.00 From HDFC Bank A/C *3377 To meera.k92@okhdfcbank On 13/12/26 Ref 634812998812", [["upi", "meera.k92@okhdfcbank"]]],
  ["UPI/DR/634812998812/SURESH NAIK/YESB/suresh.naik@ybl/Plumbing", [["name", "SURESH NAIK"], ["upi", "suresh.naik@ybl"]]],
  ["482193 is your OTP for txn of INR 1299.00 at Amazon Pay. Valid 5 mins. Do not share.", [["otp", "482193"]]],
  ["Use OTP 7731 to log in to BESCOM. Never share it.", [["otp", "7731"]]],
  ["Dear Customer, your verification code is 90817263.", [["otp", "90817263"]]],
  ["IMPS to a/c 918020034567812 IFSC HDFC0004821 successful.", [["account_number", "918020034567812"], ["ifsc", "HDFC0004821"]]],
  ["Card 5860 4456 9381 3110 blocked as requested.", [["card", "5860 4456 9381 3110"]]],
  ["Card ending 9717 used at BESCOM for Rs 1,870.", []],
  ["Your Amex 378282246310005 statement is ready.", [["card", "378282246310005"]]],
  // --- identity documents
  ["Aadhaar 2621 6900 1444 linked with PAN BQKPR4821K.", [["aadhaar", "2621 6900 1444"], ["pan", "BQKPR4821K"]]],
  ["UIDAI: Aadhaar XXXX XXXX 1444 authenticated at 10:42.", [["aadhaar_masked", "XXXX XXXX 1444"]]],
  ["My aadhaar is 343069659851, pan bqkpr4821k", [["aadhaar", "343069659851"], ["pan", "bqkpr4821k"]]],
  ["Aadhaar number 3430-6965-9851 for the gas connection", [["aadhaar", "3430-6965-9851"]]],
  ["GSTIN 29BQKPR4821K1Z5 on the Swiggy invoice", []],
  // --- contact
  ["Call Rohan on +91 98450 12347 tonight", [["name", "Rohan"], ["phone", "+91 98450 12347"]]],
  // Relabelled after the first run: a personal landline is a phone number too, dropping it is right.
  ["ph: 9845012347 / alt 08041234567", [["phone", "9845012347"], ["phone", "08041234567"]]],
  ["Priyanka's number is 7012345678.", [["name", "Priyanka"], ["phone", "7012345678"]]],
  ["Mail meera.krishnan92@example.com the Goa photos", [["email", "meera.krishnan92@example.com"]]],
  ["Kavya <kavya.r@example.org> replied", [["name", "Kavya"], ["email", "kavya.r@example.org"]]],
  // --- vehicles
  ["FASTag: KA05MX4821 crossed Electronic City toll, Rs 75 deducted.", [["vehicle", "KA05MX4821"]]],
  ["Service booked for 22BH4821AA on Saturday.", [["vehicle", "22BH4821AA"]]],
  ["Challan for MH 12 AB 1234 at Hinjewadi", [["vehicle", "MH 12 AB 1234"]]],
  ["Parked DL-3C-AS-7654 at the mall", [["vehicle", "DL-3C-AS-7654"]]],
  // --- passwords in context
  ["wifi password: sunflower42 for the guests", [["password", "sunflower42"]]],
  ["my netbanking pin is 4821", [["password", "4821"]]],
  // --- journal with names
  ["Coffee with Priyanka Deshpande, she is moving to Pune.", [["name", "Priyanka Deshpande"]]],
  ["Meera finished the 10k run in 58 minutes.", []],
  ["kavya and rohan iyer came over for dinner", [["name", "kavya"], ["name", "rohan iyer"]]],
  // --- negatives
  ["Swiggy order #1029384756 delivered at 21:10.", []],
  ["Paid Rs 1,29,900 for the laptop on 2026-12-15.", []],
  ["Flight 6E 2131 BLR to GOI departs 06:45, PNR X7YZ2Q.", []],
  ["Event ts=1765790000000 seq=42 status=done", []],
  ["Steps 12,431 · sleep 7h 12m · resting HR 58", []],
  ["Pincode 560038, Indiranagar, Bengaluru", []],
  ["Amazon Pay balance Rs 2,000; BESCOM due Rs 1,870 on 20-Dec", []],
  ["Model claude-haiku-5-5 returned 512 tokens", []],
  ["Meeting at 9:30 in room B-204, dial-in code 846 2210", []],
  ["UPI Ref No 634812998812 for Rs 250.", []],
  ["Order id 4000123412341234 is not a card", []],
  ["Tracking AWB 7845123690 shipped via BlueDart", []],
  ["Read chapter 12 of the Rust book; 300 pages to go", []],
  ["Bought ABCDE stock at 1234 on NSE", []],
  ["Swiggy Instamart: 2x milk, 1x bread, total Rs 96", []],
];

// Held out: written after the detectors were tuned on SAMPLE, never used to tune them.
export const HELDOUT: [string, [string, string][]][] = [
  ["ICICI Bank Acct XX377 debited for INR 3,450.00 on 12-Dec-26; UPI:634812998812. Call 18002662 for dispute.", []],
  ["Acct no 000401582733 credited with salary Rs 1,20,000", [["account_number", "000401582733"]]],
  ["Rent to landlord via rajesh.k@oksbi done, Rs 28,000", [["upi", "rajesh.k@oksbi"]]],
  ["New number +919900112233 — save it", [["phone", "+919900112233"]]],
  ["Car TN 09 BX 4455 insurance renewal due", [["vehicle", "TN 09 BX 4455"]]],
  ["Debit card 4111 1111 1111 1111 expired", [["card", "4111 1111 1111 1111"]]],
  ["The OTP for your Swiggy login is 552901", [["otp", "552901"]]],
  ["Lunch with Rohan at Truffles, split Rs 900", [["name", "Rohan"]]],
  ["Tax filing: pan AAAPL1234C, refund Rs 3,200", [["pan", "AAAPL1234C"]]],
  ["Booked cab KA51AB0001? no, it was KA 51 AB 0001", [["vehicle", "KA51AB0001"], ["vehicle", "KA 51 AB 0001"]]],
  ["Electricity BESCOM RR no 1234567890 paid", []],
  ["Blood pressure 128/82, weight 64.5 kg", []],
];
