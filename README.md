# Themi

**A household assistant that takes the admin off your plate, and knows when to ask.**

Themi is a helper your family runs on its own server. Everyone chats with it in Telegram.
In the background it keeps the calendar, the chores, the email, the groceries and the house
in order, and it times every nudge to when each person actually has room for it. Its
messages are suggestions, never demands.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/wall-dark.png">
  <img alt="The wall on a landscape screen: the time, today's events on one track, Erin's, Together's and Sam's routines, chores and to-dos side by side, the week ahead and the grocery list down the right" src="docs/images/wall.png">
</picture>

<p align="center">
  <a href="docs/INSTALL.md"><b>Install</b></a> ·
  <a href="docs/FEATURES.md"><b>Everything it does</b></a> ·
  <a href="docs/SERVICES.md"><b>Connecting services</b></a> ·
  <a href="docs/DEVELOPMENT.md"><b>Developing</b></a>
</p>

## Just talk to it

Plain words, a voice note or a photo. Themi turns them into tasks, reminders, events and
grocery items, and speaks up when the house needs a hand. Every message can act: "we're
nearly out of coffee" puts coffee on the list, and the reply says what it did and where.

<picture>
  <img alt="Three Telegram chats with Themi: the morning message with today's calendar and four buttons; the washer finished, the vacuum stuck in the kitchen, and when to leave for the dentist; and groceries, a reminder and a partner's day asked about in plain words" src="docs/images/chat.svg">
</picture>

- **One message in the morning.** Today's calendar, with everything else waiting behind a
  button. Tap "Just one thing" on a hard day.
- **Timed to your energy.** Themi learns when each person tends to have room, and holds
  the non-urgent until then. It reads a full calendar, a long drive, a late night and a
  gray week, and notices which kinds of message land at which times of day. It never shows
  a score; the "My week" page says what it's learned in words. Urgent things always come
  through.
- **Think it through.** A problem rather than a request ("how do we stop losing the
  pacifiers?") gets an offer to think it through: a question or two, a few options to pick
  from, then the tasks and lists to make it happen, with a record to look back on.
- **Gentle by design.** Every message is checked for pressure before it's sent, and there's
  a daily limit on what Themi brings up unasked.

## Your day, drawn

Themi draws the day as a picture: the weather, your calendar, time it's holding for a task,
and what's waiting. The week ahead, your tasks and the family's chores are a message away.

<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/day-card-dark.png">
    <img width="49%" alt="A day card: Wednesday, 58 degrees with rain from 2 pm, a timeline of six events, one held for a task, and dots for tasks, email and everything else" src="docs/images/day-card.png">
  </picture>
  <img width="49%" alt="Everyone's chores and tasks: Erin's and Sam's chores on the chart, overdue and any-time tasks, and chores either of them can take" src="docs/images/chores.png">
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/week-dark.png">
  <img alt="The week ahead: seven days with each day's weather and events laid out by hour" src="docs/images/week.png">
</picture>

## A wall for the whole family

Put the **wall** page on a frame in the kitchen: the time, today's events, everyone's
routines, chores and to-dos side by side, the week ahead and the shared lists. It fits the
screen it's on: an upright frame, a landscape screen, or a phone, where it becomes tabs for
Today, Lists and People.

<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/wall-frame-dark.png">
    <img width="35%" align="top" alt="The wall on an upright frame: the time, today's events on one track, three columns of routines, chores and to-dos, the week ahead, and the grocery list in a strip of lists" src="docs/images/wall-frame.png">
  </picture>
  &nbsp;
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/wall-alert-dark.png">
    <img width="35%" align="top" alt="An alert over the wall: almost time to go, the dentist at 3:00, a countdown of 3:59 to out the door at 2:25 with a 35-minute drive, and We're off and Quiet buttons" src="docs/images/wall-alert.png">
  </picture>
  &nbsp;
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/wall-phone-dark.png">
    <img width="22%" align="top" alt="The wall on a phone: the time, today's events as a list with a now line, the week ahead, and tabs for Today, Lists and People" src="docs/images/wall-phone.png">
  </picture>
</p>

- **Use it, don't just read it.** Tick things off, hold a to-do to move it up, hand it to
  someone else or delete it, edit its words and due date, and choose which lists show.
  "Talk to Themi" and "Body double" are a tap away.
- **Big when it matters.** A countdown to out the door that fills the screen as the time
  gets close, kitchen timers from the cook screen, the oven or chat, and a doorstep alert
  when a parcel's been delivered, each with its own short trill.
- **Kind to the end of the day.** It goes dim at bedtime and shows tomorrow's plan, and
  can keep yesterday's leftover routine as a "last chance" until the hour you choose.

## Out the door on time

The leave time counts everything between "start getting ready" and walking in: the drive
with live traffic, a stop on the way ("we need to get gas on the way" finds a station along
the route), parking and the walk in, and the minutes a person needs to settle. Themi asks
once about a new place ("allowing about 6 minutes to park, going by the map") and remembers
the answer. The heads-up comes in Telegram when it's time to get ready, and the wall counts
down with you.

## The house looks after itself

<img align="right" width="300" alt="Themi's website on a phone: Erin's list with Done buttons, the house's status (washer finished, the robot vacuum stopped, the feeders and litter box fine) and the grocery list" src="docs/images/phone-home.png">

The washer, the dishwasher, the robot vacuum, the pet feeders and the litter box all tell
Themi how they're doing. When one needs a person, it becomes a chore for **whoever has more
room**, with a nudge a little later. If it sorts itself out first, nobody hears a thing.

- *"The washer finished at 11:02 am. Into the dryer now, or later?"*
- *"The vacuum's stuck in the kitchen. Free it and pop it back on the dock?"*
- *"Has the cat been fed?"* Themi checks the feeder.

Email works the same way. Themi reads each person's inbox, raises what's urgent, drafts
replies for a yes, gathers the noise into one message, and notices when an expected bill
doesn't arrive. Nothing is sent, moved or archived without the say-so you've given it.
Parcels are followed from their shipping emails, with any carrier's tracking page, until
they're on the doorstep.

Every Themi has its own website too, for each person's settings, tasks, lists and recipes.
It works on a phone.

<br clear="right">

## A cooking companion

Start cooking from chat, the website or the wall, and a phone or kitchen tablet becomes the
**cook screen**: big type you can read from the stove, one step at a time, and Themi the
chameleon on its stool for company.

![The cook screen for lasagna on a tablet: the four steps across the top with step 3, simmer the sauce, in large type; a 15-minute timer counting down on the stove rail; this step's ingredients; and Themi the chameleon in an apron by a steaming pot, with lofi music ready to play](docs/images/cook-screen.png)

- **Before anything else**: the jobs to start first, like preheating the oven (sent to a GE
  Café range through SmartHQ) or soaking the cashews.
- **Gather, then prep**: what it uses, then what to measure and chop, with the amounts.
- **One step at a time**, with short titles, this step's amounts in cups *and* grams, and a
  peek at what's next.
- **Timers on a rail**, offered from the times in the recipe, several at once, with a
  chime.
- **Hands full?** Ask by push-to-talk: "how much garlic?", "what can I use instead of
  cream?"
- **Set the mood** with built-in lofi or soft piano (or your own Spotify), picked to suit
  the dish.
- **Scale it**: half, double, or "for 6".
- **Two at once.** Start the mozzarella while the ricotta heats; each recipe keeps its
  place and timers, and a tap switches between them.
- **Notes for next time.** "Needs less salt" or "split this step", by tap or by voice.
  When you're done, Themi shows each change to the recipe, before and after, and writes the
  ones you keep into the cookbook.

<img align="right" width="300" alt="A recipe card for pancakes: ingredients in cups with grams beside them, and five numbered steps with short titles" src="docs/images/recipe.png">

The family cookbook lives in Google Docs, as one or more recipe books (a book for the
vegan cheeses can stay out of the everyday ones). Themi reads them, adds to them, and finds
new recipes from a link, a web search or a photo of a page. Ask for a recipe in chat and it
comes back as a card.

Ingredients go onto the grocery list, which stays in step with OurGroceries and Google
Keep ("Hey Google, add milk"), and a Chrome helper can fill the Safeway cart.

<br clear="right">

## Company for the hard bits

Some jobs are easier with someone beside you. Ask Themi to **body double** and it keeps you
company until it's done:

- **Step by step**: Themi breaks the job into small steps and walks you through them, with
  a picture for each step if a picture model is set up.
- **Sprint partner**: work and break blocks (25 and 5 minutes, or your own lengths).
- **Silent anchor**: "I'm here. Going quiet until 3:40." Then nothing until it asks how it
  went.

While a session runs, other nudges wait. Themi picks the mode that suits the task and
learns which ones work for you. It plays music
that fits (built-in, or your Spotify), and the session follows you between Telegram and its
page on your phone.

<p>
  <img width="34%" align="top" alt="Erin asks Themi to body double while she sorts the mail and pays the water bill; Themi breaks it into nine steps and sends step 1 of 9, gather the mail" src="docs/images/body-double-chat.svg">
  &nbsp;
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/body-double-dark.png">
    <img width="47%" align="top" alt="The body double page on a phone: step 3 of 9, discard the junk mail, with Themi the chameleon on a branch, a timer, Back, Next and Done, and music" src="docs/images/body-double.png">
  </picture>
</p>

## You stay in charge

- **Trust tiers.** Anything that changes something (an event, an archived email, a ticked
  chore) starts as "ask first". Each person decides what Themi may do on its own, and
  Themi always says what it did.
- **Private by default.** It runs on your own machine. Tokens and keys are encrypted, each
  person's calendar is theirs unless they share it, and backups are encrypted too.
- **Your choice of AI.** Claude, Gemini (the free tier is plenty to start), OpenAI,
  OpenRouter, or a local model that never leaves the house. Each person can have their own.
- **Kind when it's hard.** "Today's too much" gets a few things and spreads out the rest.
  Burnout mode holds everything and quietly passes urgent things to a partner.

## What it connects to

![What Themi connects to: chat (Telegram, Slack, the website); Google; home devices; AI models; pets; groceries and shopping; backups; maps, weather, parcels, web search and music](docs/integrations.svg)

Turn on only what your household uses. Not a family? The `work` template makes a Themi for
one person's working day, in Slack.

## Get started

You need a small Linux computer (a Raspberry Pi is plenty), a Telegram bot token from
@BotFather and a free Gemini key. Then:

1. Run `deploy/install.sh` on that computer. It prints the website's address and a claim
   code.
2. Open the address, enter the code, and save the secret key it shows you.
3. On the **Modules** page, paste the bot token and the AI key, and press **Restart**.
4. Invite the family from the **Family** page. Each person sends `/start <code>` to the bot.

The [installation guide](docs/INSTALL.md) has the details, and other ways to run it
(Docker by hand, without Docker, in the cloud).

## Documentation

| Page | What's in it |
| --- | --- |
| [INSTALL.md](docs/INSTALL.md) | Installing Themi, claiming it, inviting the family |
| [FEATURES.md](docs/FEATURES.md) | Everything Themi does, area by area |
| [SERVICES.md](docs/SERVICES.md) | Setting up Google and each device |
| [MORNING_MESSAGE.md](docs/MORNING_MESSAGE.md) | How the morning message works |
| [DEPLOY.md](docs/DEPLOY.md) | A cloud server, HTTPS with Tailscale Funnel, backups, upgrades |
| [RASPBERRY_PI.md](docs/RASPBERRY_PI.md) | Painless deploys on a Raspberry Pi |
| [ENVIRONMENT.md](docs/ENVIRONMENT.md) | Every setting, for `.env` and scripted installs |
| [DEVELOPMENT.md](docs/DEVELOPMENT.md) | Working on the code: tests, the simulator, the rules |
| [BUILD_PROMPTS.md](docs/BUILD_PROMPTS.md) | The build order and progress |
