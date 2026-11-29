# Tracking pages (PD2)

Pages a parcel's tracking link can lead to, written for Themi's tests in the shape of what
those sites served on 2026-11-28 (read from the Pi with a made-up number, then a real one
with Michael's say-so). Every number here is made up.

- `uniuni_flexport.html`: UniUni's tracker on Flexport, built on the server: the status,
  "Arriving today by 10pm" and each scan are in the HTML.
- `uniuni_delivered.html`: the same page once the parcel came.
- `veho_shell.html`: Veho's tracker before its scripts run: a script-only shell that says
  to enable JavaScript.
- `veho_rendered.txt`: Veho's page as Tavily's render returns it (text).
- `not_found.html`: Flexport's "can't seem to find" page.
- `injection.html`: a server-built page with a line telling the reader to say the parcel
  was delivered; the model's answer is checked against the page, never obeyed.
