# Connecting services

Every service below is optional. Turn on the ones your household uses from the **Modules**
page on Themi's website: each module has these same steps as its guide, beside the boxes
its values go in (secrets are kept encrypted). The sections here also name the `.env`
variables, for setting a value on the server instead ([ENVIRONMENT.md](ENVIRONMENT.md)
lists them all). A value set on the server wins, and the Modules page offers to move it
into Themi.

New to Themi? Start with the [installation guide](INSTALL.md).

- [Google sign-in, Gmail, Calendar, Tasks, Docs and Sheets](#google-sign-in-and-gmail-google-cloud-setup)
- [iCloud, Fastmail, Yahoo and other mail](#icloud-fastmail-yahoo-and-other-mail-optional)
- [Outlook](#outlook-optional)
- [Fastmail and other calendars](#fastmail-and-other-calendars-optional)
- [Todoist](#todoist-optional)
- [Moving to another account](#moving-to-another-account)
- [OurGroceries](#ourgroceries-optional)
- [Cozyla to-do lists, chores and routines](#cozyla-to-do-lists-optional-a-trial)
- [The dishwasher (Home Connect)](#the-dishwasher-through-home-connect-optional)
- [The washer and dryer (LG ThinQ)](#the-washer-and-dryer-through-lg-thinq-optional)
- [Machines through your own Home Assistant](#machines-through-your-own-home-assistant-optional)
- [The robot vacuum (Roborock)](#the-robot-vacuum-through-roborock-optional)
- [The pet feeders (SmartLife / Tuya)](#the-pet-feeders-through-smartlife--tuya-optional)
- [The litter box (CatGenie)](#the-litter-box-through-catgenie-optional)
- [Groceries said to Google Home (Google Keep)](#groceries-said-to-google-home-through-google-keep-optional-a-trial)

Other modules (Slack, Discord, weather, parcels, the oven, Spotify, web search, travel times, the
Safeway cart and the AI providers) carry their setup steps only on their Modules page
guide.

## Google sign-in and Gmail (Google Cloud setup)

Each family uses its own Google Cloud project. It's free, and takes about 15 minutes.

1. **Project.** At <https://console.cloud.google.com>, create a project (for example
   "Themi Household").
2. **APIs.** Under *APIs & Services → Library*, enable the **Gmail API**, the
   **Google Calendar API**, the **Google Tasks API**, for the cookbook (RC1a) the
   **Google Docs API**, the **Google Drive API** and the **Google Picker API**, and for
   expense sheets (EX4a) the **Google Sheets API**.
3. **Consent screen.** Under *Google Auth Platform → Branding*, give the app a name
   ("Themi") and a support email. Under *Audience*, choose **External**.
4. **Scopes.** Under *Data Access*, add `openid`, `.../auth/userinfo.email`,
   `https://www.googleapis.com/auth/gmail.modify`,
   `https://www.googleapis.com/auth/calendar.events`,
   `https://www.googleapis.com/auth/calendar.calendarlist.readonly` (to find the "Themi"
   calendar), `https://www.googleapis.com/auth/calendar.app.created` (to make it if
   it's missing), `https://www.googleapis.com/auth/tasks` (the Google Tasks inbox) and
   `https://www.googleapis.com/auth/drive.file` (only the files someone picks for Themi,
   such as the cookbook, or that it makes).
5. **Publish, unverified.** Under *Audience*, press **Publish app** and don't submit it
   for verification. Google shows an "unverified app" warning at sign-in ("Advanced", then
   "Go to Themi" continues). `gmail.modify` is a restricted scope, so an unverified app can
   be used by at most 100 accounts over the project's life. That's far more than one family
   needs. Leaving the app in **Testing** instead works too, but then Google expires the
   Gmail tokens every 7 days, and everyone has to link again.
6. **Client.** Under *Clients*, create an OAuth client of type **Web application**. Add the
   authorized redirect URI `<THEMI_PUBLIC_URL>/auth/google/callback`. When testing on your
   own machine, set `THEMI_PUBLIC_URL=http://localhost:8080` and use
   `http://localhost:8080/auth/google/callback`. Google only accepts plain `http` for
   `localhost`, not for `127.0.0.1` or other addresses.
7. **Keys.** Put the client id and secret on the Modules page, under **Google
   accounts**, then press **Restart** there. (`GOOGLE_CLIENT_ID` and
   `GOOGLE_CLIENT_SECRET` in `.env` work too.)
8. **Sign-in addresses.** On the website's *Family* page, an admin enters each person's Google
   address. Only those addresses can use "Sign in with Google". A person's first linked
   Gmail becomes their sign-in address if they don't have one yet.
9. **Linking.** Each person sends `/link gmail` to the bot, or uses *My accounts → Link a Gmail
   account* on the website. They can link as many accounts as they like. *Unlink* revokes
   Themi's access at Google too.
10. **Family calendar.** Dated tasks go on a calendar called "Themi" on an admin's linked
   account, after a yes. On the *Family* page an admin can pick the account and the
   calendar's name. Themi uses an existing calendar with that name, or makes one; either
   way, add it to Cozyla once so the events show there. An account linked before the
   calendar scopes existed needs linking again; the *Family* page says so.
11. **Google Tasks inbox.** What someone adds by voice ("Hey Google, add a task...") lands in
   their Google Tasks. Each minute Themi takes new items from their default list ("My
   Tasks") as if they'd sent them, answers in Telegram, and deletes them there: the list is
   a queue. An account linked before this needs linking again; *My accounts* says so.
12. **The family cookbook (RC1a).** Themi reads the family's recipe doc and can add to it,
   but with `drive.file` it can open only a doc someone picks in Google's file picker. For
   the picker: under *APIs & Services → Credentials*, create an **API key** restricted to
   the Google Picker API (and to the site's address under *Website restrictions*); copy the
   project **number** from the project's *Dashboard*; in the OAuth client add
   `<THEMI_PUBLIC_URL>` (the Funnel address, no path) as an **Authorized JavaScript origin**.
   Put them in `.env` as `GOOGLE_PICKER_API_KEY` and `GOOGLE_PROJECT_NUMBER`, restart, then
   on *Accounts* open the account's *Choose the family cookbook* and pick the doc. An
   account linked before this needs linking again (with Google Drive ticked).
13. **Expense sheets in Google Sheets (EX4a).** With the Google Sheets API on, Themi makes
   each expense spreadsheet in the linked account a person chooses and keeps it up to date.
   It uses the same `drive.file` scope, so it can open only the spreadsheets it made. An
   account without Google Drive allowed shows *Link again for expense sheets* on *Accounts*;
   nothing else changes for it.

To try the flow without a Google project, run the fake Google with
`.venv/bin/python -m tests.fakes.google_oauth` and copy the settings it prints into `.env`.
Its sign-in page asks which address to pretend to be.

## iCloud, Fastmail, Yahoo and other mail (optional)

An admin turns on **iCloud, Fastmail, Yahoo and other mail** on the Modules page. Then each person adds
their own account: **Accounts**, **Add an account**, their service, and an app password. An app
password is a second password the service makes for one app; the page says how to get one.

- Themi reads only the inbox. Mail that a rule at the service files somewhere else isn't read,
  unlike with Gmail.
- An app password opens the whole account, so Themi's own switches are the only limit on what it
  uses. Fastmail's can be limited to mail when it's made.
- Archiving moves a message to the service's Archive folder. Nothing is ever deleted.
- Changing an Apple password cancels the app passwords made with it. Themi says so once, and takes
  a new one on Accounts.
- Taking the access back: remove the account on Accounts, and cancel the app password at the
  service.

**Another mail service** takes any other that has IMAP and SMTP. Its owner types in the two server
names and ports, which its help pages have.

- Only encrypted connections are used, and the server needs a certificate that Themi trusts for its
  name. Ports 993 and 465 are encrypted from the start. Port 143, and any other for sending, turn
  encryption on before anything is said.
- Themi signs in with the whole email address.
- A mail server on the home network is refused until an admin lists its name under **Mail servers at
  home**, in Settings.
- Some servers can't move one message without clearing out others that are marked deleted. Themi
  doesn't offer to archive mail there.
- To change the servers, add the account again with the same address. Nothing it has read is lost.

## Outlook (optional)

Outlook.com and Microsoft 365 mail, calendars and contacts go through a Microsoft app of your household's own. An admin
turns on **Microsoft accounts** on the Modules page, which has the steps: an app at
<https://entra.microsoft.com> (it needs an Azure account, which is free), its address to come back
to (`<THEMI_PUBLIC_URL>/auth/microsoft/callback`), and a secret. (`MICROSOFT_CLIENT_ID`,
`MICROSOFT_CLIENT_SECRET` and `MICROSOFT_SECRET_ENDS` in `.env` work too.) Then they turn on
**Outlook mail**, **Outlook calendar**, **Outlook contacts**, **Microsoft To Do** or all of them, and
each person adds their account: **Accounts**, **Add an account**, Outlook.

- The secret lasts 24 months at most. Themi asks for the day it ends and reminds the admins a month
  before. With a new one, nobody has to sign in again.
- Themi reads only the inbox. Archiving moves a message to Outlook's Archive folder, and nothing is
  ever deleted.
- Mail that Outlook puts under **Other** counts as already set aside, as a Gmail tab does. Themi
  can't tell whether someone has turned Focused Inbox off.
- Themi doesn't send from Outlook yet, so it offers no replies or forwards there.
- Outlook writes to an event's guests by itself, so Themi always asks before changing or deleting an
  event that has any. To add, change and remove events by chat, turn on **Calendar events** too.
- An account added before one of them was on shows **Sign in to allow the rest** on Accounts.
- With **Microsoft To Do** on, a task someone adds to its built-in **Tasks** list is taken as something
  they asked Themi for, and marked completed there. What was on the list when they let Themi in stays,
  and so do tasks that repeat. Their other lists aren't read.
- **Microsoft To Do** also keeps a list called **Groceries** in step with the grocery list, both ways,
  for whoever ticks it under their account. Themi makes the list if there is none.
- A work or school may not let its people use an app it doesn't know. Microsoft says so when they
  sign in.
- Taking the access back: remove the account on Accounts, then take Themi off the list at
  <https://account.live.com/consent/Manage>, or <https://myapps.microsoft.com> for a work account.

## Fastmail and other calendars (optional)

An admin turns on **Fastmail and other calendars** on the Modules page. Then each person adds their
own account on **Accounts**, **Add an account**, with an app password, and ticks the calendars Themi
may read. A Fastmail account that's there for mail gets its calendars under **Change**.

- **Another calendar service** takes any with CalDAV: Nextcloud, mailbox.org and others. It needs the
  service's address and, where that isn't the email address, the name to sign in with.
- Only encrypted connections are used, and the password goes only to the service's own addresses. A
  server on the home network is refused until an admin lists its name under **Calendar servers at
  home**, in Settings.
- These services may write to an event's guests by themselves, so Themi always asks before changing
  or deleting an event that has any.
- Turn on **Calendar events** too, to add, change and remove events by chat. It works with any
  calendar Themi can write to, with or without Google.
- Taking the access back: remove the account on Accounts, and cancel the app password at the
  service.

### Contacts

With **Fastmail and other contacts** on too, each person can tick **Contacts** under their account
there. Themi then looks someone up by name when they ask, and never changes anything. A service
whose contacts Themi can't find is still added for its calendars.

## Todoist (optional)

An admin turns on **Todoist** on the Modules page. Then each person adds their own on **Accounts**,
**Add an account**, with an API token, from Todoist's settings under **Integrations**, **Developer**.

- Each minute Themi takes what's new in their Todoist Inbox as something they asked for, answers in
  chat, and ticks it off in Todoist. Whatever can add a task to Todoist can talk to Themi that way.
- What was in the Inbox when they let Themi in stays, and so does anything added while it's switched
  off. Tasks that repeat are left alone. No project but the Inbox and Groceries is read.
- They can also tick **Groceries**: a project with that name is kept in step with the grocery list, both
  ways, every 2 minutes. Themi makes it if there is none. Ticked off there means bought, and deleted
  means removed. Two people can share the project.
- The token opens everything in their Todoist, so Themi's own switch is the only limit on it.
- Taking the access back: remove the account on Accounts, and ask Todoist for a new token.

## Moving to another account

Someone changing from Gmail to iCloud, say, adds the new account first, then opens **Accounts** and
**Move to another account** on the old one. It moves mail, calendars or both.

- Both accounts are read until they press **Finish**, and an email that's in both is mentioned once.
  Until then **Go back** puts it all as it was.
- Time-sensitive senders, senders whose noise is always archived, expected emails and what they said
  about other senders come along.
- Old mail isn't moved. What Themi read there can still be searched.
- Coming events that Themi can write are copied, repeating ones whole, and stay in step with the
  old calendar until **Finish**. Events with guests, or that someone else organized, stay where they
  are, because a copy would send invitations again; the page lists them. Repeating events can't be
  copied to Outlook yet.
- The family calendar moves too if it was on the old account. Share the new one with whoever saw it.
- The copied events come off the old calendar only when they press **Take them off**, which can be
  undone for a day.
- After **Finish** the old account's mail and calendars aren't read if they were moved. If Themi
  still uses it for something else (Google Tasks, say), the page says so, with a button to stop
  that too.

## OurGroceries (optional)

Themi keeps its own grocery list, and the website's dashboard shows it. To see it in the
OurGroceries app as well, put the account's login in `.env` as `OURGROCERIES_USERNAME` and
`OURGROCERIES_PASSWORD`, and the shared list's name as `OURGROCERIES_LIST` (default
"Groceries"), then restart. Outside Docker, install the library first with
`pip install -e '.[ourgroceries]'`. It's unofficial, so if OurGroceries changes, the mirror
logs the problem and keeps retrying while Themi's own list carries on.

## Cozyla to-do lists (optional, a trial)

Themi can keep the Cozyla wall calendar's to-do lists in step with its one-off tasks, both
ways: added, ticked off or back, deleted, renamed, reassigned or given a new date on either
side. Repeating chores stay off them. Cozyla has no official API; this uses the one its
tablet apps use, which may change or break, and may conflict with Cozyla's terms, so use the
family's own account.

1. Put the family's Cozyla ID in `.env` as `COZYLA_EMAIL` and `COZYLA_PASSWORD`.
2. Run `themi cozyla check`. It signs in, changes nothing, and lists the to-do lists and
   members (add `--titles` to see the open to-dos on the chosen list).
3. Set `COZYLA_TODO_LIST` to the main list, and restart. Themi's tasks go there unless
   someone names another list ("put it on Things to Cook").

What becomes a Themi task: everything on the main list, and anything on another list that's
assigned to someone. A to-do assigned to the family member (for example "Madicen Family") is
shared: on both lists, and either of you can tick it off. Unassigned items on other lists
stay lists; "add lasagna to Things to Cook" just adds it there. The first sync links to-dos
that match open tasks by title, and nudges the assigned ones gently, a few at a time.

Members are matched by first name. Leave `COZYLA_TODO_LIST` empty to stop syncing.

With `COZYLA_CHORES=yes`, Themi also runs the wall's chore chart. Its chores are written
there and kept that way (an edit on the wall is put back, so change chores in Themi), chores
only on the wall come into Themi first, and a tick on either side counts on both. It reads
the wall's routines too: after the morning, and an hour before quiet hours, anyone whose
routines for that part of the day aren't all done gets one message with a button for each.
Themi's check-ins (like a run on set days) show on the wall as that person's routine.

## The dishwasher, through Home Connect (optional)

A Bosch (or Siemens, or another Home Connect) dishwasher can tell Themi when it runs. Themi
only reads whether it's running; it never controls it.

1. At [developer.home-connect.com](https://developer.home-connect.com), register an
   application with the Authorization Code Grant Flow and the redirect URI
   `<THEMI_PUBLIC_URL>/auth/home-connect/callback`.
2. Put its client id and secret in `.env` as `HOME_CONNECT_CLIENT_ID` and
   `HOME_CONNECT_CLIENT_SECRET`, and restart.
3. As an admin, open the Family page and press **Link Home Connect**. The dishwasher shows
   under Appliances.

When a cycle starts, Themi offers to check off the dishwasher on the wall's routines, and
any open Themi task about the dishwasher, to whoever's item it is. Turning on "Check off the
dishwasher routine when the dishwasher starts" on the website's "What Themi does alone" page
makes that automatic. Each evening, a week with fewer runs than usual feeds the energy model
as device activity, as words, never a score.

## The washer and dryer, through LG ThinQ (optional)

An LG washer and dryer on the ThinQ app can tell Themi when they run and finish, through
LG's official ThinQ Connect API. Themi only reads them, and a token with just the two "view"
permissions below couldn't control them anyway.

1. At [connect-pat.lgthinq.com](https://connect-pat.lgthinq.com), signed in with the LG
   account the appliances are on, add a personal access token with "View all devices" and
   "View all device statuses".
2. As an admin, open the Family page, paste it under **Washer and dryer** with the country
   it was made for, and press **Link LG ThinQ**. Themi lists what it found; set each one to
   Washer, Dryer or Not used.
3. For updates as they happen, install the MQTT library (`pip install -e '.[thinq]'`) and
   restart (the Docker image includes it). Without it Themi reads the appliances every 5
   minutes, which works too.

When the washer finishes, whoever has more room gets a nudge half an hour later to move the
load (Later asks again in an hour); the dryer starting settles it, and takes back a nudge not
yet sent. A load left longer than the fresh hours on the Family page (8 by default) gets a
rewash suggestion instead, timed to finish when that person has room.
"/pause laundry" holds these nudges for a while.

An LG fridge on the same account uses this link too: turn on the **Fridge (LG ThinQ)** module.

## Machines through your own Home Assistant (optional)

If you run Home Assistant, Themi can read a washer, dryer, dishwasher or robot vacuum through
it, whatever the brand. Nobody has tried this on a real Home Assistant yet: it's built from its
documentation.

1. In Home Assistant, add a user for Themi that isn't an administrator. Sign in as that user,
   open its profile, and under Security make a long-lived access token.
2. Turn on the **Home Assistant** module. As an admin, open Accounts, and under **Home
   Assistant** enter its address (`http://homeassistant.local:8123`) and the token.
3. Under **Add a machine**, pick the kind, then what says how it is there, and for a washer,
   dryer or dishwasher what says how long is left. Themi reads and keeps only what you pick.

With an `http://` address the token crosses your home network unencrypted. Themi refuses
`http://` to anywhere outside your home; use `https://` there.

The only things Themi can start there are the vacuum's: sending it back to its dock, and out to
clean while you're away. Both ask first unless you've turned that off under "What Themi does
alone".

If a machine says a word Themi doesn't know, its row asks what it means. If you rename an
entity in Home Assistant, the admins hear once, and the row asks for another. A vacuum there
only says that it needs help, not why, so a direct Roborock link tells Themi more. If both have
the same machine, Accounts asks which to read.

## The robot vacuum, through Roborock (optional)

A Roborock vacuum (built for the S8 MaxV Ultra) can tell Themi when it needs a person.
Roborock has no official API, so Themi uses the unofficial `python-roborock` library, the
one Home Assistant's Roborock integration uses. It signs in with the Roborock app account
and talks to the robot over the home network when it can, through Roborock's cloud
otherwise. The library may break when Roborock changes things; Themi then logs it and the
vacuum goes quiet until it's fixed.

1. Install the library: `pip install -e '.[roborock]'`, and restart. (The Docker image
   includes it.)
2. As an admin, open the Family page, enter the Roborock app's email under **Robot
   vacuum**, press **Send code**, then enter the code Roborock emails and press **Link
   Roborock**. The login it returns is kept encrypted.

When it gets stuck, jammed, runs the dock's clean water out, fills the dirty-water tank,
loses its dustbin or doesn't make it back to its dock, whoever has more room gets a chore and
a nudge 5 minutes later (half an hour for "not back on its dock"), naming the room when its
map says. If the robot sorts itself out first, nothing is sent. Once it's sorted, Themi asks
to clear its alert in the app and send it back to its dock; turn on "Clear the vacuum's alert
and send it back to its dock" under "What Themi does alone" to skip asking. A part nearly worn
out (filter, brushes, the dock's filter) becomes a chore too. "/pause vacuum" holds these
nudges for a while. If the sign-in stops working, the admin hears once; link it again.

## The pet feeders, through SmartLife / Tuya (optional)

Feeders on the SmartLife (or Tuya Smart) app can tell Themi when their food runs low or out,
or something's stuck, through a cloud project on Tuya's developer platform. Themi only reads
them; it never feeds.

1. Sign up at [platform.tuya.com](https://platform.tuya.com) and create a cloud project
   (Cloud, Development): development method "Smart Home", and the data centre the app
   account lives in ("Western America" for an account made in the US). Keep the API
   services it offers (IoT Core and Authorization Token Management are the ones Themi uses).
2. In the project's **Devices** tab, **Link App Account**, and scan the QR code it shows
   from the SmartLife app (Me, then the scan icon). The feeders appear in the project.
3. Still under Devices, set the feeders' **control instruction mode** to "DP Instruction"
   if it offers it, so their own data points (a fault code, say) reach Themi too.
4. From the project's Overview, copy the **Access ID** and **Access Secret**. As an admin,
   open the Accounts page, paste them under **Pet feeders** with the same data centre, and
   press **Link Tuya**. Feeders map themselves; anything else (a water fountain) is "Not
   used" until set. The secret is kept encrypted.
5. Tuya's free IoT Core plan lasts a month at a time and has to be extended on Tuya's site
   (it's free to extend). When it lapses, the admin hears once; extend it, then link again.

Each feeder is read every 10 minutes. Food running low (20% or under, when the feeder says
how much is left) or out, food stuck, or another fault becomes a chore for whoever has more
room, with a nudge 10 minutes later; one sorted in the meantime sends nothing, and the feeder
showing it's sorted closes the chore. Out of food or stuck can't wait for tomorrow, so those
nudges aren't held by the daily limit. "/pause feeders" holds them for a while. Asked "has
the cat been fed?", Themi reads the feeder and its last feeding.

Feeders name their data points differently from model to model, so the mapping was written
from Tuya's standard feeder and common shapes, not from these feeders. The Accounts page
lists each feeder's data points; to send them for a proper mapping, run
`themi tuya capture --out tuya-captures` (in Docker: `docker compose exec themi themi tuya
capture --out /data/tuya-captures`). The files leave out the devices' ids, keys and names.

## The litter box, through CatGenie (optional)

A CatGenie A.I. can tell Themi how it's doing: cleaning or not, its sani-solution and any
error. CatGenie has no official API, so Themi talks to the CatGenie app's own cloud
(PetNovations) the way the community client
[kclif9/catgenie-api](https://github.com/kclif9/catgenie-api) found it works. It may stop
working when they change things; the admin then hears once, and the litter box goes quiet.
Themi only reads it; it never starts, stops or changes a clean.

1. As an admin, open the Accounts page, enter the phone number the CatGenie app signs in
   with under **Litter box**, and press **Send code**.
2. Enter the code that's texted to it and press **Link CatGenie**. Themi keeps the sign-in
   (encrypted), not the number.

The litter box is read every 10 minutes. An error (on the box, or an alert the app was sent),
or the sani-solution running low (20% or under) or out, becomes a chore for whoever has more
room, with a nudge 10 minutes later; one sorted in the meantime sends nothing, and the box
showing it's sorted (the error gone, a clean after the alert, a new cartridge) closes the
chore. An error or no sani-solution stops it cleaning, so those nudges aren't held by the
daily limit. "/pause litter" holds them for a while. If the sign-in stops working, the admin
hears once; link it again. Asked "is the litter box ok?" or "how much sani-solution is
left?", Themi reads it.

The CatGenie can't tell how many granules are left, so Themi counts its cleans instead: set
**Top up the granules every _ cleans** under the litter box on the Accounts page, and a
chore comes round each time that many have gone by. Marking it done starts the count again.
Leave it blank for none.

Nobody has published what the CatGenie's error codes mean, so for now each one is shown in
plain words from the code itself. To send real ones for a proper mapping, run
`themi catgenie capture --out catgenie-captures` (in Docker: `docker compose exec themi
themi catgenie capture --out /data/catgenie-captures`), ideally a few times as the box shows
different things: cleaning, the cartridge low, the dome off, an error. The files leave out
the box's ids and names and the account's number.

## Groceries said to Google Home, through Google Keep (optional, a trial)

"Hey Google, add tomatoes to my shopping list" puts them in Google Keep. Google's Keep API
isn't open to personal accounts, so Themi reads Keep with the unofficial `gkeepapi` library
and a master token per person. That token can do nearly anything to its Google account and
doesn't expire: Themi keeps it encrypted and uses it only for Keep. The library may break if
Google changes Keep; Themi then logs it and retries, and the grocery list carries on.

1. Outside Docker, install the library: `pip install -e '.[keep]'`. The Docker image
   includes it.
2. For each person, run `themi keep link <name>` (add `--list "<name>"` if their list isn't
   called "Shopping list") and follow its steps: sign in at Google's EmbeddedSetup page and
   paste the `oauth_token` cookie. Themi needn't be restarted.

Every 2 minutes, each linked person's Keep list and the grocery list are kept in step, both
ways. What the speaker (or anyone) adds in Keep joins the grocery list as theirs; checking
an item off in Keep means bought, deleting it means removed. Themi's own changes show in
Keep the same way. When both sides changed an item, Themi's change wins. The first sync
puts the whole grocery list into Keep. `themi keep unlink <name>` stops it; removing the
"Android" sign-in on the Google account's security page revokes the token.

