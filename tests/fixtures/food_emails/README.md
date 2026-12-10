# Food delivery email fixtures (FD1)

| File | Sender | Where its shape came from |
| --- | --- | --- |
| `doordash_dropoff.txt` | `no-reply@doordash.com`, "Details of your no-contact delivery from Chipotle Mexican Grill" | The Pi's real drop-off email of 2026-12-05, as triage stores it (`body_text`); the Dasher's name changed, links dropped |
| `doordash_confirmation.txt` | `no-reply@doordash.com`, "Order Confirmation for Alex from Chipotle Mexican Grill" | The Pi's real confirmation of 2026-12-05; the name and address changed |
| `doordash_subjects.json` | DoorDash | Every DoorDash sender and subject on the Pi from 2026-10-20 to 2026-12-06 (promotions, confirmations, six drop-offs); the first name changed |
| `ubereats_delivered.txt` | Uber Eats | **Invented**: no real Uber Eats order email has been seen. Only for the model fallback's tests, never for a rule |

## Safeway (FD5)

| File | Sender | Where its shape came from |
| --- | --- | --- |
| `safeway_placed.txt` | `safeway@p.safeway.com`, "Your delivery order has been placed." | The real email of 2026-11-03 (`body_text`), trimmed to its first lines and two items; name, address and order number changed, links dropped |
| `safeway_ready.txt` | the same, "Your delivery order is ready!" | The same order, trimmed the same way |
| `safeway_on_its_way.txt` | the same, "Your Safeway order is on its way" | The same order |
| `safeway_delivered.txt` | the same, "Your order has been delivered!" | The same order ("delivered at 9:44 AM", as it said) |
| `safeway_subjects.json` | Safeway, Albertsons | Every Safeway and Albertsons sender, subject and arrival on the Pi from 2026-10-20 to 2026-12-09 (three orders, ratings, sign-in codes); order numbers changed |

## Safeway learning (SG1)

| File | Sender | Where its shape came from |
| --- | --- | --- |
| `safeway_receipt_full.txt` | `safeway@p.safeway.com`, "Your order has been delivered!" | The Pi's real delivered email of 2026-12-09 (Dec 8's order), whole from "Thank you for your order!" to the order's totals: all 24 lines (46 items), one substitution, one out-of-stock. The first name, order number, links, payment card and everything after the totals removed |
