# Deploying Themi

This guide moves Themi from a laptop to a small cloud server. When it's done:

- the server runs the Telegram bot, the scheduler and the website in one container
- the website is reachable over HTTPS at a stable Tailscale Funnel address
- the database is backed up every night, encrypted, to Cloudflare R2 or Backblaze B2

Plan on an evening for the first deployment, and about two minutes for each
upgrade after that.

> **Prices and free tiers change.** Every figure below was checked on
> **2026-10-25** against the sources linked in each section. Check the
> provider's own page again before you sign up.

## The short way

On a fresh Linux server or Raspberry Pi with Ubuntu or Debian:

1. Copy `deploy/install.sh` to it and run it: `bash install.sh` (that's `themi install`).
   It installs Docker, writes the short `.env`, asks who can reach the website (Tailscale
   Funnel is one choice, and it walks you through making an account), starts Themi, and
   prints its address and a claim code.
2. Open the address, enter the claim code, and name your household. Save the secret key
   the next page shows you, in a password manager.
3. On the **Modules** page, turn on what you want and fill in what each one needs, with its
   guide beside it. Press **Restart** on the same page to put the changes in place.

The rest of this guide is the long way: each step by hand, and what to know about hosts,
backups, secrets and upgrades.

---

## 1. Before you start

With the Modules page, the keys below can be added after Themi is running. You need
them sooner or later; [SERVICES.md](SERVICES.md) says where each comes from:

- The **Telegram bot token**. The family bot is not the test bot.
- **`THEMI_SECRET_KEY`** (`themi keygen` makes one). This key encrypts every stored token
  and every backup. **Without it, the backups can't be read.** Keep a copy in a password
  manager, away from the server.
- The **Google OAuth client** id and secret ([SERVICES.md](SERVICES.md#google-sign-in-and-gmail-google-cloud-setup)). Its redirect
  address changes in step 6. For expense sheets in Google Sheets (EX4a), the project also
  needs the **Google Sheets API** turned on and the `drive.file` scope on the consent
  screen's *Data Access* (SERVICES.md, Google steps 2, 4 and 13).
- A **Gemini API key**, or another AI backend, for each person.
- Optionally, the OurGroceries login.

If Themi already runs on your laptop, you can bring its data across. Take a backup there
(section 7) and restore it on the server (section 10), or copy the `.db` file across with
Themi stopped.

## 2. Choose a host

Themi needs about 300 to 500 MB of RAM, under 1 GB of disk, and outbound internet. It needs
no open inbound ports, because Telegram is polled and Funnel tunnels the website. Here are
the options I checked:

| Host | What you get | Cost, as checked | Watch out for |
| ---- | ------------ | ---------------- | ------------- |
| **Google Cloud e2-micro** (recommended start) | 2 shared vCPUs, 1 GB RAM, 30 GB standard disk | VM free in us-west1, us-central1 or us-east1. **The public IPv4 address costs $0.005/hour, about $3.65 a month.** | Use a *standard* disk, since the console defaults to *balanced*, which isn't free. Free egress is only 1 GB a month. |
| **Oracle Cloud Always Free** (Arm A1) | Up to 4 OCPU and 24 GB per Oracle's docs, though reports say this was halved in June 2026 | Free | Capacity is often unavailable. Idle VMs (under about 20% CPU, network and memory over 7 days) can be reclaimed. |
| **Hetzner Cloud** CX23 | 2 vCPU, 4 GB RAM, 40 GB | About €5.49/month plus €0.50 for IPv4, excluding VAT (after the June 2026 price rise) | EU and US locations. Best value among paid options. |
| **AWS Lightsail** | The $5 plan is 512 MB, which is too small. The $7 plan has 1 GB. | $7/month for 1 GB | Simple, but less memory for the money. |
| **A spare PC or Raspberry Pi at home** | Whatever it has | Electricity | Data stays home, and it can run Ollama too. Same steps from section 4; for a Pi, see `docs/RASPBERRY_PI.md`. |

The plan called the e2-micro free. In fact it costs about $3.65 a month for its IPv4
address, which Google started charging for in February 2024. A VM without a public address
would need Cloud NAT to reach the internet, and that costs more. So budget about $3.65 a
month, or pick Hetzner for 4 GB of RAM at a little more.

Sources:
- Google Compute Engine free tier: <https://cloud.google.com/free/docs/compute-getting-started>
- Google VPC pricing (external IPs): <https://cloud.google.com/vpc/pricing>
- Google's announcement of external IPv4 pricing:
  <https://cloud.google.com/vpc/pricing-announce-external-ips>
- Oracle Always Free resources: <https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm>
- Report of the Oracle cut: <https://linuxiac.com/oracle-quietly-cuts-free-tier-ampere-a1-resources-in-half/>
- Hetzner's June 2026 prices: <https://privatedevops.com/news/hetzner-june-2026-cloud-price-increase-what-to-do>
- Lightsail bundles: <https://docs.aws.amazon.com/lightsail/latest/userguide/amazon-lightsail-bundles.html>

## 3. Create the server

On Google Cloud, choosing the e2-micro:

1. Use your existing project, or a new one, in the Cloud console. **Compute Engine → VM
   instances → Create instance.**
2. **Region:** `us-west1`, `us-central1` or `us-east1`. Only these are free.
3. **Machine type:** E2, `e2-micro`.
4. **Boot disk:** Debian 12, **Standard persistent disk**, 30 GB. Change it from Balanced.
5. **Networking:** keep the external IPv4 address, which costs about $3.65 a month as above.
   Choose the **Standard** network tier. Leave HTTP and HTTPS traffic unticked, because
   nothing needs to come in.
6. Create it, then click **SSH** to open a terminal on it.

On other hosts: any recent Debian or Ubuntu with SSH access works the same from here.

With 1 GB of RAM, add a swap file so that an image pull or a burst of work can't crash
the server:

```sh
sudo fallocate -l 1G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

## 4. Install Docker

Use Docker's own packages. The distribution's `docker.io` is often too old for
`docker compose`.

```sh
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"   # then log out and back in
docker compose version            # should print v2.x
```

Docker's install guide: <https://docs.docker.com/engine/install/debian/>

## 5. Get Themi onto the server

Pushing a version tag (`git tag v1.0.0 && git push --tags`) makes the release workflow
publish the image to `ghcr.io/madicen/themi`. The repository
(<https://github.com/madicen/themi>) is private, so the image is private too. Create a
GitHub token with `read:packages`, and log in once on the server:

```sh
echo "<token>" | docker login ghcr.io -u madicen --password-stdin
```

Then make a folder on the server and copy the compose file into it from your machine.
The repository is private, so it can't be downloaded without logging in:

```sh
ssh <server> 'mkdir -p ~/themi'
scp deploy/compose.yml deploy/update.sh deploy/control.sh deploy/themi-control* <server>:~/themi/
```

On the server:

```sh
cd ~/themi
nano .env          # see below
chmod 600 .env     # only you can read it
```

`.env` needs only what the server needs before Themi starts. `.env.example` has those;
everything else goes on the Modules page:

```sh
THEMI_IMAGE=ghcr.io/madicen/themi
THEMI_VERSION=1.0.0            # or latest
THEMI_PUBLIC_URL=https://<machine>.<tailnet>.ts.net   # from step 6
# THEMI_SECRET_KEY=...         # only when bringing data across: the same key as before
# backups: step 7
```

First run:

```sh
docker compose pull
docker compose up -d
docker compose logs themi | grep "claim code"   # the code for the website
```

Open the website, enter the claim code, and give this Themi a name: you're its first admin.
Then add the rest on the Modules page. (`docker compose run --rm themi init` still works,
for a scripted install.)

If you have no registry, `docker compose -f compose.yml build` won't work, because the file
names an image. Copy the repository across instead, and use the repository's own
`docker-compose.yml` there.

## 6. Publish the website with Tailscale Funnel

Funnel gives the server a fixed `https://<machine>.<tailnet>.ts.net` address. Tailscale
provides the certificate, and no ports are opened. Google sign-in needs that HTTPS address.

The address is on the **public internet**: anyone who has it meets Themi's sign-in page. To
let only your own devices open it, use `sudo tailscale serve --bg 8080` in place of the
`funnel` command below. [PRIVATE.md](PRIVATE.md) compares the choices, with one for a home
network without Tailscale (`THEMI_BIND=0.0.0.0` in `.env`; never on a rented server).

```sh
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up                    # opens a login link; log in with your Tailscale account
sudo tailscale funnel --bg 8080      # publishes 127.0.0.1:8080 on https port 443
tailscale funnel status              # shows the public address
```

Funnel needs HTTPS certificates and MagicDNS turned on for the tailnet, plus a `funnel`
attribute in the tailnet policy. The first `tailscale funnel` command offers to set these
up. Funnel can only listen on ports 443, 8443 and 10000. The address can take about ten
minutes to reach public DNS. Themi listens on 8080 locally, and Funnel serves it on 443.

Then:

1. Put the address in `.env` as `THEMI_PUBLIC_URL`, and run `docker compose up -d`.
2. In Google Cloud, under **Google Auth Platform → Clients**, add the authorised redirect
   URI `https://<machine>.<tailnet>.ts.net/auth/google/callback`.
3. Open `https://<machine>.<tailnet>.ts.net/health`. It should answer `{"status": "ok", ...}`.

Spotify (optional, BD5b), once the address works:

1. At <https://developer.spotify.com/dashboard>, create an app with the **Web API**, and
   add the redirect URI `https://<machine>.<tailnet>.ts.net/auth/spotify/callback`.
2. Put its client id in `.env` as `SPOTIFY_CLIENT_ID` (there's no secret: the sign-in
   uses PKCE) and restart.
3. A new app is in development mode: add each person's Spotify email under **User
   Management** (development mode allows a few named users), then each links their own
   account on the website's Accounts page. Playing from Themi needs Premium; a free
   account gets links instead.

Tailscale's free Personal plan covers this. It was reorganised in April 2026 and now
covers 6 users, which is more than enough.

Sources:
- Funnel: <https://tailscale.com/docs/features/tailscale-funnel>
- The `tailscale funnel` command: <https://tailscale.com/kb/1311/tailscale-funnel>
- Plan changes, from a secondary source:
  <https://costbench.com/software/business-vpn/tailscale/free-plan>

## 7. Turn on nightly backups

Each night Themi copies the live database with SQLite's online backup. It compresses the
copy, encrypts it with `THEMI_SECRET_KEY` and uploads it. Snapshots older than 30 days are
deleted, but the newest one is always kept. If backups keep failing for two days, the
admins get a message each day.

**Cloudflare R2.** The free tier is 10 GB-months of Standard storage, 1 million Class A and
10 million Class B operations a month, and free egress. A family's snapshots are a few MB,
so this costs nothing.

1. In Cloudflare: **R2 → Create bucket**, named for example `themi-backups`.
2. **R2 → Manage API tokens → Create API token**, with **Object Read & Write**, applied to
   that bucket only.
3. In `.env`:

   ```sh
   THEMI_BACKUP_ENDPOINT=https://<account-id>.r2.cloudflarestorage.com
   THEMI_BACKUP_BUCKET=themi-backups
   THEMI_BACKUP_ACCESS_KEY_ID=<access key id>
   THEMI_BACKUP_SECRET_ACCESS_KEY=<secret access key>
   # THEMI_BACKUP_REGION=auto          (the default; right for R2)
   # THEMI_BACKUP_KEEP_DAYS=30
   ```

**Backblaze B2.** The first 10 GB are free. Downloads are free up to three times what you
store, and the API calls backups use cost nothing at this scale.

1. Create a **private** bucket, and an application key limited to it.
2. The bucket page shows its S3 endpoint, for example `s3.us-west-004.backblazeb2.com`:

   ```sh
   THEMI_BACKUP_ENDPOINT=https://s3.us-west-004.backblazeb2.com
   THEMI_BACKUP_REGION=us-west-004
   THEMI_BACKUP_BUCKET=...
   THEMI_BACKUP_ACCESS_KEY_ID=<keyID>
   THEMI_BACKUP_SECRET_ACCESS_KEY=<applicationKey>
   ```

**A folder: a USB drive or a network share.** Nothing leaves your home, and it works with
Private on. It can be used alone, or as well as the storage above; each keeps its own 30 days.

1. Mount the drive on the server, for example at `/mnt/themi-backups`, and list it in
   `/etc/fstab` so it's there after a restart. Themi runs as user 10001 in its container, and
   must be able to write there: `sudo chown 10001 /mnt/themi-backups` for a Linux drive, or
   the mount options `uid=10001,gid=10001` for an exFAT, FAT or Windows (SMB) one.
2. Beside `compose.yml`, make a `compose.override.yml`. Docker reads both, and updates leave
   yours alone:

   ```yaml
   services:
     themi:
       volumes:
         - /mnt/themi-backups:/backups
   ```

3. In `.env`: `THEMI_BACKUP_DIR=/backups`
4. With the drive plugged in, tell Themi once that this is the folder:

   ```sh
   docker compose up -d
   docker compose run --rm themi backup --use-folder
   ```

   This leaves a small file, `.themi-backups`, in the folder. Without it Themi writes nothing
   there, so a drive that isn't plugged in is noticed instead of its empty mount point being
   filled. If it says the folder is on the same disk as the database, the drive isn't mounted
   there. A folder on the same disk works, but is lost with the disk.

If the drive comes out, backups fail until it's back, and after two days the admins are told.
After plugging it back in, run `docker compose restart themi`, so the container sees it again.

Restart Themi and check that it works:

```sh
docker compose up -d
docker compose run --rm themi backup          # "Backup saved themi/themi-....sqlite.gz.enc."
docker compose run --rm themi backup --list
```

Sources:
- R2 pricing: <https://developers.cloudflare.com/r2/pricing/>
- B2 pricing, from a secondary source; check Backblaze's own page:
  <https://upstash.com/blog/backblaze-b2-pricing-explained-2026.md>

## 8. Secrets

- **The secret key:** a new Themi makes its own, in `/data/secret.key` (readable only by
  Themi), and shows it once after the claim. Save it in your password manager: it
  encrypts every stored token and every backup. `THEMI_SECRET_KEY` in `.env` wins if
  you set one (to bring data across from another Themi). There's no key rotation yet:
  changing it makes stored tokens and old backups unreadable.
- **Everything else** (the Telegram token, API keys, Google's client secret) is set on the
  Modules page and kept in the database, encrypted with that key. The page never shows a
  saved secret again, only its last four characters. Logs redact them.
- **In `.env`:** only what the server needs before Themi starts (`chmod 600`). A secret set
  there still works and wins; the Modules page offers to move it into Themi, after which the
  line can go. `.env` is never committed. CI secrets go in GitHub's repository settings.
- **If the server is lost:** restore a backup (section 10) with the saved key, and every
  secret comes back with the data.
- **If a token leaks:**
  - Telegram: revoke it with @BotFather `/revoke`.
  - Google: delete the OAuth client secret and make a new one.
  - R2 or B2: delete the API key.
  - Then put the new one on the Modules page and restart there (or update `.env` and run
    `docker compose up -d`).

## 9. Upgrades

The everyday way is the website: **Development** (admins only), **Update to the newest
release**. Themi can't update itself, so it writes a request to `~/themi/control`, and
`control.sh` on the server (started by a systemd path unit) runs `update.sh` and writes back
how it went. You get a Telegram message when it's done. **Restart** pulls the running
version again and starts it.

Setting it up, once (`bootstrap-pi.sh` does this on a Pi):

1. Copy `deploy/compose.yml`, `deploy/update.sh`, `deploy/control.sh` and the four
   `deploy/themi-control*` units into `~/themi` (section 5's `scp`). The new `compose.yml`
   mounts `./control` and sets `THEMI_CONTROL_DIR`.
2. The repository is private, so looking up its newest release needs a token. Make a
   fine-grained GitHub token for `madicen/themi` with **Contents: read-only**, and add it to
   `.env`:
   ```sh
   THEMI_GITHUB_TOKEN=github_pat_...
   ```
   (`THEMI_REPO=owner/repo` too, if it isn't the one in `THEMI_IMAGE`.)
3. Install the runner, then restart Themi with the new compose file:
   ```sh
   cd ~/themi && ./control.sh --install    # asks for sudo: the folder's owner, lingering
   docker compose up -d
   ```
   `--install` makes `control/` (owned by the container's user, uid 10001, and your group),
   installs the units into `~/.config/systemd/user`, turns on lingering so they run without
   a login, and looks up the newest release. The Development page should now show it.

If the button does nothing: `systemctl --user status themi-control.path themi-control`
and `journalctl --user -u themi-control` show what the runner did.

By hand, an upgrade is one line:

```sh
~/themi/update.sh 1.4.0      # pull, copy the database, switch, wait for healthy
~/themi/update.sh 1.3.2 --restore   # going back by hand
```

It pulls first (nothing stops if that fails), copies the database on its volume and backs
it up when that's set up, switches `THEMI_VERSION` in `.env`, restarts, and
waits for the health check; if the new version isn't healthy, the old one and the copy go
back. A release is `tools/release.sh 1.4.0` on your machine, once CI on main is green.

By hand, without the script:

```sh
cd ~/themi
docker compose run --rm themi backup     # a fresh snapshot first
# set THEMI_VERSION in .env to the new version (or leave it at latest)
docker compose pull && docker compose up -d
docker compose logs --tail 50            # migrations run on startup; look for errors
```

An older image refuses to open a database that a newer one has migrated. So to roll back,
restore the snapshot from before the upgrade (section 10), then start the older version.

An update that has to rebuild a table others depend on copies the database beside itself first,
as `themi.db.before-core-0235` (the number is the change it was for). It's a second safety net:
delete it once the new version has run well for a while.

## 10. Restore drill

Do this once right after setting up backups, and then every few months. Restoring is only
proven once it has been done.

**Check the newest snapshot on the server** (this changes nothing):

```sh
docker compose run --rm themi restore latest --dry-run
# Snapshot themi/themi-20261025T031500Z.sqlite.gz.enc from 2026-10-25T03:15:00+00:00
#   integrity: ok; schema 24; members 2, tasks 14, ...
```

**A full restore**, for real, onto a broken or new server:

```sh
docker compose stop                     # Themi must not have the database open
docker compose run --rm themi restore latest --yes
docker compose up -d
```

The current database is never deleted. It's renamed to
`themi.db.before-restore-<time>` on the same volume.

**A drill without touching production:** on a laptop with the same `.env` (the same
`THEMI_SECRET_KEY` and backup settings), run `THEMI_DB_PATH=/tmp/drill.db themi restore
latest --yes`. Then `THEMI_DB_PATH=/tmp/drill.db THEMI_DISABLE_TELEGRAM=1 themi run`, and
look around the website at `http://localhost:8080`.

## 11. Troubleshooting

| Symptom | Likely cause, and what to do |
| ------- | ---------------------------- |
| `docker compose up` says `set THEMI_IMAGE in .env` | `.env` is missing that line, or it's in another directory. Run compose from `~/themi`. |
| `pull access denied` from ghcr.io | The image is private. Run `docker login ghcr.io` with a `read:packages` token. |
| The container restarts again and again | Read `docker compose logs`. "Themi can't start:" lists the settings to fix. |
| `database is at schema version N, but this Themi only knows up to M` | An older image is running against a newer database. Use the newer version, or restore a pre-upgrade snapshot. |
| The bot doesn't answer | Check `docker compose logs` for Telegram errors. A second copy of the bot polling with the same token (your laptop?) steals the updates, so stop it. |
| The website times out from outside | `tailscale funnel status` should list 443 → `http://127.0.0.1:8080`. Re-run `sudo tailscale funnel --bg 8080`. DNS can take about 10 minutes the first time. |
| Google sign-in says `redirect_uri_mismatch` | The callback in Google Cloud must be exactly `THEMI_PUBLIC_URL` + `/auth/google/callback`. |
| `Backup failed`, with `HTTP 403: SignatureDoesNotMatch` | Wrong secret key, or wrong `THEMI_BACKUP_REGION` (R2 needs `auto`; B2 needs its region). |
| `Backup failed`, with `HTTP 404: NoSuchBucket` | The bucket name or endpoint is wrong. For R2, the endpoint has your account id in it. |
| `restore` says `wrong THEMI_SECRET_KEY` | The key isn't the one the snapshot was made with. Use the copy from your password manager. |
| The server is very slow, or out of memory | `free -h`. Make sure the swap file is on. An e2-micro can't run a local model; run Ollama at home and reach it over Tailscale. |
| A surprise cloud bill | Look in Google Cloud billing for a *balanced* disk, a reserved static IP that isn't in use, or egress over 1 GB. |

## 12. A second Themi next to the family's (work, tutoring)

Each Themi is the same image with its own choices (CR12): its own folder, `.env`, bot and
database. On the same server:

```sh
mkdir ~/themi-work && cd ~/themi-work
cp ~/themi/compose.yml .                      # the family's compose file, as it is
docker run --rm -it --user "$(id -u)" -v "$PWD:/setup" ghcr.io/you/themi:latest setup --dir /setup
```

`themi setup` asks for the template (`work`), its modules and their settings, and writes
`themi.toml` (choices) and `.env` (secrets: a **new** bot from @BotFather, a **new**
secret key) into the folder. Then, in the new folder:

1. Add `THEMI_IMAGE` and `THEMI_VERSION` to the new `.env`, as in the family's.
2. Give it its own port: in `compose.yml`, `"127.0.0.1:8081:8080"`.
3. Give it its config: add `- ./themi.toml:/data/themi.toml:ro` under `volumes`.
   (Themi reads `/data/themi.toml`; with none it's the family template.)
4. `docker compose up -d`. The folder's name keeps its volume apart from the family's
   (`themi-work_themi-data`), so the two databases never mix.
5. Publish it on its own Funnel port (section 6, with `--https=8443` and port 8081) and set
   `THEMI_PUBLIC_URL` to that address.
6. `docker compose run --rm themi init`, then pair from Telegram with the new bot.

`docker compose run --rm themi config show` prints what it's made of;
`themi setup --check --dir .` tries its services again.

### A work Themi on Slack (SL5)

The work template talks in Slack direct messages, not Telegram, so it needs no bot from
@BotFather. Instead:

1. Get the Slack app approved and made: the Slack module's guide on the Modules page
   (Modules, Slack) has the steps for a company workspace, what to tell the workspace admin
   and IT, and the app manifest to paste.
2. Paste the bot token (`xoxb-`) and app-level token (`xapp-`) into the Slack module and
   press **Test**, or set `SLACK_BOT_TOKEN` and `SLACK_APP_TOKEN` in `.env`.
3. On the Family page, set your email to your work address. When you first say hello to
   Themi in Slack, it pairs you by that email; otherwise send it the code from the same page.
4. Restart. Slack connects over Socket Mode, an outbound connection: nothing about Slack
   needs the Funnel port. The website still does, for `/themi site` sign-in links.

Commands go after `/themi` in Slack: `/themi pause`, `/themi site`; `/themi` alone lists them.
