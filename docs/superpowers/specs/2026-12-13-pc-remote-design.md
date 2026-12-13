# PC Remote — design (short)

## Intent
Control the home PC from a phone on the home network. Day one: shut down,
restart, and schedule a shutdown. It must be easy to use (a page you tap on,
no typing commands) and easy to add features to later, as a small platform
rather than a one-off script.

## Goals
- Phone browser page with big buttons: Shut down now, Restart, Shut down in
  15 / 30 / 60 min or at a chosen time, Cancel scheduled shutdown.
- PIN protected. Reachable only from the home network.
- Starts by itself when the user logs in to Windows. No console window.
- New features = drop one Python file into `plugins/`. The page builds its
  buttons from what the plugins register, so the UI needs no edits.
- Private GitHub repo.

## Non-goals
- Full remote desktop or screen control.
- Access from outside the home network (ZeroTier is installed and could be
  added later; not set up now).
- Running before Windows login.

## Constraints
- Windows 11, Python 3.11 installed, user is not admin by default.
- PC at fixed LAN address 192.168.100.8 (Ethernet, "Private" profile).
- Radmin VPN and ZeroTier adapters are "Public": must not expose the server there.

## Approaches
1. **Local web page served by a small Python program (picked).** Nothing to
   install on phone or PC; bookmark on the home screen.
2. SSH server + SSH app on the phone. Needs admin install and typing commands.
   Rejected: not easy to use.
3. Third-party remote apps. Extra installs/accounts, not extendable by us.
   Rejected.

## Design (calls made by Claude, open to correction)
- Python standard library only (no dependencies). `ThreadingHTTPServer` on
  port 8765, bound to all interfaces, but requests from non-private
  addresses are refused, and the firewall rule allows the port on the
  Private profile only.
- **Plugin platform:** `pcremote/registry.py` provides an `@action(...)`
  decorator (id, label, group, params, confirm, danger) and `@status`
  providers. `plugins/*.py` are auto-loaded at start; files starting with
  `_` are skipped (`_template.py` documents how to write one).
- API: `GET /api/actions` (list for the UI), `POST /api/run/<id>` (JSON
  params), `GET /api/status`. Auth: PIN in an `X-PIN` header; stored as a
  salted PBKDF2 hash in `config.json` (git-ignored). 5 wrong PINs from one
  address → 5-minute lockout.
- `plugins/power.py`: shutdown, restart, shutdown in N minutes, shutdown at
  HH:MM, cancel. Tracks the pending shutdown time so the page can show it.
- `install.ps1`: asks for a PIN, writes config, adds a Startup-folder
  shortcut (`pythonw run.pyw`), adds the firewall rule (one admin prompt),
  starts the server. `uninstall.ps1` reverses it.
- Logs to `logs/pcremote.log`.
- Tests with stdlib `unittest`; power commands are mocked in tests.

## Left to the builder
Page styling, exact file layout inside `pcremote/`.
