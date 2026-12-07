# Food delivery email fixtures (FD1)

| File | Sender | Where its shape came from |
| --- | --- | --- |
| `doordash_dropoff.txt` | `no-reply@doordash.com`, "Details of your no-contact delivery from Chipotle Mexican Grill" | The Pi's real drop-off email of 2026-12-05, as triage stores it (`body_text`); the Dasher's name changed, links dropped |
| `doordash_confirmation.txt` | `no-reply@doordash.com`, "Order Confirmation for Alex from Chipotle Mexican Grill" | The Pi's real confirmation of 2026-12-05; the name and address changed |
| `doordash_subjects.json` | DoorDash | Every DoorDash sender and subject on the Pi from 2026-10-20 to 2026-12-06 (promotions, confirmations, six drop-offs); the first name changed |
| `ubereats_delivered.txt` | Uber Eats | **Invented**: no real Uber Eats order email has been seen. Only for the model fallback's tests, never for a rule |
