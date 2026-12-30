# A Themi that stays at home

Themi can run with nothing leaving your home: the AI on your own computer, chat on its own
website and the wall, backups on a drive you can hold. This guide sets that up. The switch
itself is called **Private**, on the Modules page. The one exception is notifications, for
whoever turns them on (below).

Two things to know before you start:

- **A phone rings only where someone has turned notifications on**, from Chat on that phone.
  On an iPhone, add Themi to the Home Screen first (More, then "Themi on your phone"). Anyone
  who hasn't sees a reminder only when they open the page or the wall. Notifications go
  through Apple's, Google's, Mozilla's or Microsoft's server, encrypted so it can't read them.
  It sees when one is sent, roughly how long it is, and which phone it's for. Try it with a
  reminder before you count on it for medicine.
- **A model at home is slower than a paid service, and makes more mistakes.** How much depends
  on the computer.

## 1. The computers

- **For Themi**: a Raspberry Pi 4 or 5, or any 64-bit computer with Linux that stays on. Not a
  rented server: that isn't at home.
- **For the AI**: usually another, bigger computer. A model has to fit in memory, and it's quick
  only when it fits in a graphics card's memory, or in the shared memory of a recent Mac. As a
  rough guide, an 8-billion-parameter model wants about 8 GB free. A Raspberry Pi is too slow
  to chat with. The two can be the same computer if it's big enough.

The AI's computer has to be on, and awake, whenever Themi should answer.

## 2. Install Themi

Run `bash install.sh` as in [INSTALL.md](INSTALL.md). When it asks who can reach the website:

| Choice | Who can open it | What it costs in privacy |
| --- | --- | --- |
| **Only your own devices** (Tailscale) | Devices signed in to your Tailscale, at home or away | Tailscale knows your devices, their addresses and when they connect, but not what's sent. This computer's name and your Tailscale network's go in the public list of HTTPS certificates, so give the computer a plain name. |
| **Only the home network** | Anyone on your home network meets the sign-in page | Nobody outside learns anything. There's no HTTPS, so what's sent isn't encrypted on your network. |
| **Anywhere** (Tailscale Funnel) | Anyone on the internet who has the address meets the sign-in page | As the first, and the sign-in page is public. |
| **Only this computer** | Nobody else | None. |

With Tailscale, each phone needs its app, signed in to the same network.

### What works without HTTPS

Browsers allow some things only on a secure site, which an `http://` address at home isn't.

| | On the home network, no HTTPS |
| --- | --- |
| Chat, the wall, lists, settings | Work |
| Passkeys | Don't work |
| The microphone, in chat and on the wall | Doesn't work: its button isn't shown |
| Linking Google | Doesn't work, and Private keeps it off anyway |

To sign in without passkeys:

- **You, the admin**: the claim code signs you in the first time. Then make a **recovery code**
  on My settings → Passkeys and a recovery code, and print it. It works once: make a new one
  each time you use it.
- **Everyone else**: the link you get when you invite them on the Family page.
- **Anyone, any time**: on Themi's computer, in `~/themi`, this prints a link that works for ten
  minutes: `docker compose exec themi themi login-link Erin`

A browser stays signed in for 30 days after it was last used.

## 3. The AI

On the AI's computer, with [Ollama](https://ollama.com):

1. Install it, and get a model that can use tools: Themi does everything through them.
   `ollama pull qwen3:8b` is one to start with.
2. Let other computers at home reach it: set `OLLAMA_HOST=0.0.0.0` for Ollama's service and
   restart it. This is needed on Themi's own computer too, because Themi runs in a container.
   Anyone on your network can then use the model, so don't open port 11434 on your router.
3. Give it room to read. Ollama's usual context is shorter than what Themi sends, and it cuts
   the rest off without saying so. Set `OLLAMA_CONTEXT_LENGTH=32768`, or as much as fits in
   memory.
4. Find the computer's address on your network, such as `192.168.1.20`, and keep it for that
   computer in your router's settings.

[LM Studio](https://lmstudio.ai) works too: turn on its server, and serve on the local network.

## 4. Turn Private on

1. On **Modules**, open **What Themi is for** and pick a template. Each says how much of it
   works with Private on. Tick **Private** there, or open Private from the Modules page later.
2. Private's page asks for a way to sign in, and your AI's address:
   `http://192.168.1.20:11434/v1`, with the model's name. It's tried before it's saved.
3. The page lists what goes off. Turn Private on, and restart.

Recipes don't need Google: Themi keeps a cookbook of its own, which you add to on the Recipes
page. If yours is a Google Doc that Themi has read, that page offers to keep its recipes.

## 5. Backups

Use a USB drive, or a folder on another computer at home:
[DEPLOY.md, section 7](DEPLOY.md#7-turn-on-nightly-backups), "A folder". S3-compatible storage
at home works too, but not a cloud one: Private stops those.

Keep the **secret key** somewhere other than the drive. Without it the backups can't be read,
and with both together, anyone who has the drive can read them.

## 6. Updates

Themi's computer has to go outside for these. It does so only when you ask:

- **From the website**: on the Development page, **Update** asks GitHub for the newest release
  and downloads it. With Private on, nothing looks before you press it. **Restart** downloads
  nothing.
- **By hand**: read what's new at <https://github.com/madicen/themi/releases>, on any computer.
  Then on Themi's: `~/themi/update.sh 1.4.0`, with the version you want.

Look now and then: with no checks, nobody tells you about a security fix.

## What still goes outside

Private is about what Themi sends. These aren't Themi, or happen only when you ask:

- **Installing and updating**: Docker, Themi's image and its releases come from the internet. So
  do Ollama and its models.
- **The computer itself**: its system's updates, its clock, and looking up names.
- **Tailscale**, if you use it, as above.
- **Links people open**: a recipe's page or a map opens in their own browser.
- **Devices at home**: a TV, a hub or a robot vacuum that Themi talks to on your network may
  have its own connection to its maker.
- **Your other apps**: a phone's keyboard, or its browser's sync, sees what's typed into it.
