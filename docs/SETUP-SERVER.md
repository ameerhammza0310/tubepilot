# Put TubePilot online (free, on Oracle Cloud)

After this guide, TubePilot runs on a free cloud computer 24/7. You open it from Chrome
at your own address, like `https://ameer-studio.duckdns.org`, on your laptop or phone.
Closing the browser or turning off your PC does not stop it.

Time needed: about 45 minutes. You copy and paste; no coding.

You will create three free things:

| What | Why |
|---|---|
| Oracle Cloud account | The free computer TubePilot runs on (4 CPU cores, 24 GB memory, 200 GB disk) |
| DuckDNS address | A free web address that points to that computer |
| GitHub deploy key | Lets the server download TubePilot from your private repository, read-only |

---

## 1. Oracle Cloud account

1. Go to **oracle.com/cloud/free** and click **Start for free**.
2. Fill in the form. Pick a **home region** close to you (for Pakistan: *India West (Mumbai)*,
   *UAE East (Dubai)* or *Saudi Arabia West (Jeddah)*). **You cannot change it later.**
3. Oracle asks for a debit/credit card. It is only to check you are a real person:
   they place a small temporary hold and remove it. Always Free resources are not charged.
4. Wait for the "your account is ready" email (can take from minutes to a few hours).

> Tip: once the account works, you can click **Upgrade to Pay As You Go** in the billing page.
> The free resources stay free, Oracle stops reclaiming "idle" free computers, and it becomes much
> easier to get the free computer in step 2. You only pay if you create something that is *not*
> marked "Always Free". If you'd rather not, skip it; everything below still works.

## 2. Create the free computer

1. In the Oracle console, open the menu ☰ → **Compute** → **Instances** → **Create instance**.
2. Name: `tubepilot`.
3. **Image and shape** → **Edit**:
   - Image: **Change image** → **Ubuntu** → pick **Canonical Ubuntu 24.04** (not "Minimal").
   - Shape: **Change shape** → **Ampere** → **VM.Standard.A1.Flex** → set **4 OCPUs** and **24 GB memory**.
     It must show the "Always Free-eligible" label.
4. **Networking**: leave the defaults (a new public subnet, **Assign a public IPv4 address: yes**).
5. **Add SSH keys**: choose **Generate a key pair for me** and click **Save private key**.
   A file like `ssh-key-2026-12-16.key` downloads. Keep it safe: it is the key to your server.
   Move it to your `Downloads` folder if it is not there already.
6. **Boot volume**: tick **Specify a custom boot volume size** and enter **150** GB (free up to 200 GB in total).
7. Click **Create**. After a minute or two the status turns green: **Running**.
8. Copy the **Public IP address** shown on the instance page (looks like `152.67.10.20`).

**"Out of capacity" error?** Free Ampere computers are popular. Try another *Availability domain*
in the same form, try again at a different time of day (night/early morning often works), or
upgrade to Pay As You Go (see the tip above) which almost always fixes it.

## 3. Open the web ports in Oracle's firewall

Oracle blocks web traffic by default. Allow it once:

1. On the instance page, click the **subnet** link (under *Primary VNIC*).
2. Click **Security** (or **Security Lists**) → **Default Security List for ...**.
3. **Add Ingress Rules** and add two rules:
   - Source CIDR `0.0.0.0/0`, IP Protocol `TCP`, Destination port range `80`
   - Source CIDR `0.0.0.0/0`, IP Protocol `TCP`, Destination port range `443`
4. Save.

(The server's own firewall is opened automatically by the installer.)

## 4. Your free web address (DuckDNS)

1. Go to **duckdns.org** and sign in (Google or GitHub login is fine).
2. In **sub domain**, type a name, for example `ameer-studio`, and click **add domain**.
3. In the **current ip** box next to it, paste your server's **Public IP** from step 2 and click **update ip**.
4. Keep this page open: you need the **token** shown at the top in step 6.
   Never share the token or paste it into a chat; anyone with it can move your address.

## 5. Connect to the server

On Windows, open **PowerShell** (Start menu → type `PowerShell`). Replace the file name and IP
with yours, then paste:

```powershell
ssh -i $HOME\Downloads\ssh-key-2026-12-16.key ubuntu@152.67.10.20
```

If Windows complains the key file permissions are "too open", run this once, then try again:

```powershell
icacls $HOME\Downloads\ssh-key-2026-12-16.key /inheritance:r /grant:r "$($env:USERNAME):R"
```

The first time it asks `Are you sure you want to continue connecting?` → type `yes`.
You are in when the line starts with `ubuntu@tubepilot:~$`.

(On a Mac, use the Terminal app: `chmod 600 ~/Downloads/ssh-key-*.key` then the same `ssh` command
with `~/Downloads/...`.)

## 6. Install TubePilot

**6a. Make the deploy key.** Paste this into the server window:

```bash
ssh-keygen -t ed25519 -N "" -f ~/.ssh/tubepilot_deploy -C tubepilot-server && cat ~/.ssh/tubepilot_deploy.pub
```

It prints one line starting with `ssh-ed25519`. Select it and copy it (in PowerShell, selecting
text and right-clicking copies it).

**6b. Give it read access on GitHub.** Open
`github.com/ameerhammza0310/tubepilot` → **Settings** → **Deploy keys** → **Add deploy key**.
Title: `server`. Key: paste the line. **Leave "Allow write access" unticked.** Click **Add key**.

**6c. Download and run the installer.** Paste into the server window:

```bash
GIT_SSH_COMMAND="ssh -i ~/.ssh/tubepilot_deploy -o StrictHostKeyChecking=accept-new" git clone git@github.com:ameerhammza0310/tubepilot.git ~/tubepilot && sudo bash ~/tubepilot/deploy/setup.sh
```

It asks two things:

- **Address**: type your DuckDNS address, e.g. `ameer-studio.duckdns.org`.
- **Token**: paste your DuckDNS token (it stays invisible while you paste; that's normal) and press Enter.

Then it installs everything by itself (5–10 minutes). At the end it prints:

```
 Open:  https://ameer-studio.duckdns.org
```

## 7. First visit (do this right away)

1. Open your address in Chrome. The first visit asks you to **create your password**.
   Do it immediately: until a password exists, anyone who finds the address could set one.
2. Go to **Settings** and add your free keys (Gemini or Groq for writing, Pixabay, and Pexels if you have one,
   for footage). They are stored only on your server.
3. In **Settings → Timezone**, click **Use it** so autopilot runs on your local time.
4. **Studio → New video** to make your first one.

If HTTPS shows an error for the first few minutes, wait 5 minutes and reload: the free
certificate is issued automatically once DuckDNS points at the server.

---

## Everyday things

**Updates.** The server checks GitHub every night at 4:00 (server time) and updates itself.
A video that is rendering at that moment continues after the restart. To update now:

```bash
sudo bash /opt/tubepilot/app/deploy/update.sh
```

**Forgot your password.** Connect as in step 5, then:

```bash
sudo tubepilot password
```

This also signs out every device.

**Give someone their own account** (they see only their own channels, videos and keys):

```bash
sudo tubepilot accounts --create their-name --name "Their Name"
```

```bash
sudo tubepilot password --account their-name
```

They open your address, click *Sign in to a different account*, and use `their-name` and that password.

**See what it is doing (logs).** `sudo journalctl -u tubepilot -f` (press Ctrl+C to stop watching).

**Restart it.** `sudo systemctl restart tubepilot`

**Where your data lives.** `/var/lib/tubepilot` on the server (channels, videos, keys).
Finished videos can be downloaded from each video's page. A simple backup:

```bash
sudo tar czf ~/tubepilot-backup.tgz -C /var/lib/tubepilot accounts system.json
```

Then, on your PC: `scp -i $HOME\Downloads\ssh-key-....key ubuntu@YOUR-IP:tubepilot-backup.tgz .`

**Disk space.** Settings → System shows free space. Delete old videos you no longer need from
their page.

## Things to know

- **Idle reclamation.** Oracle may reclaim Always Free computers that stay almost idle for 7 days.
  Rendering videos keeps it busy, and Pay As You Go accounts are not reclaimed.
- **Changing the address.** Run the installer again with the new address:
  `sudo bash ~/tubepilot/deploy/setup.sh`
- **No address yet?** Press Enter at the address question. TubePilot then opens on
  `http://YOUR-IP` without HTTPS. Use this only to try it out; don't type passwords over it on public Wi-Fi.
