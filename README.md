# PC Remote

Control this PC from your phone over the home network. Open a page on your
phone and tap **Shut down**, **Restart**, **Shut down in 15 / 30 / 60 min**,
**Shut down at a set time**, or **Cancel**, or look at the PC's screens
to check whether something has finished.

You can add more features later: put a Python file in `plugins/` and a new
button shows up on the page. See [Adding a feature](#adding-a-feature).

- Needs Python 3.9+. The screen view also uses Pillow, which `install.ps1`
  installs (from `requirements.txt`).
- Starts by itself when you log in to Windows. No window is shown.
- Protected by a PIN, and works only on your home network.

## Install

In PowerShell, in this folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

It will:

1. ask you to choose a PIN,
2. add a shortcut so PC Remote starts at every login,
3. ask once for admin permission to add a firewall rule (home/Private network only),
4. start PC Remote and print the address to open on your phone, for example
   `http://192.168.100.8:8765`.

On your phone (connected to the same Wi-Fi), open that address and type the
PIN. Then use the browser's **Add to Home screen** option, so it opens like an app.

**Change the PIN:** `.\install.ps1 -ResetPin`
**Remove it:** `.\uninstall.ps1` (add `-Purge` to also delete the PIN and logs)

## Screen view

Open the **Screen** tab. The picture refreshes about once a second while the tab
is open. Pick **Main** or **Left** to switch monitors. Tap the picture (or
**Full screen**) to fill the phone, and tap again to zoom to full size.
It stops updating when you switch tabs or leave the page.

- It's view-only: you can't click or type through it.
- If the screensaver is on, opening the view closes it (your monitors turn on).
- If the PC is locked (Win+L), the picture can't be taken and the page says so.
- Each picture is about 250 KB, so leaving it open uses Wi-Fi data, not mobile data.

## Good to know

- **Unsaved work is lost.** Shut down and restart force apps to close, so a
  "Save changes?" box can't stop a remote shutdown.
- **A scheduled shutdown** also shows a Windows notice on the PC. You can
  cancel it from the phone.
- **Restarts:** PC Remote comes back once you log in to Windows. It doesn't
  run on the login screen.
- **Security:** the page uses plain HTTP, which is fine inside your home but
  not over the internet. Requests from outside private network ranges are
  refused. Five wrong PINs lock that device out for 5 minutes.
- **Logs:** `logs/pcremote.log`.
- **Port:** 8765. To change it, edit `port` in `config.json`, then run
  `install.ps1` again.

## Adding a feature

Copy `plugins/_template.py` to a new file such as `plugins/lock.py` and edit it.
Files starting with `_` are ignored. A plugin is just:

```python
from pcremote.registry import Param

def register(remote):
    @remote.action("media.volume", "Set volume", group="Media",
                   params=[Param("level", "Level", "number", min=0, max=100, presets=[0, 50, 100], unit="%")])
    def set_volume(level):
        ...                      # do the thing
        return f"Volume set to {level}%"   # shown on the phone
```

Then run `install.ps1` again to restart PC Remote, and reload the page on your phone.

- Each feature group gets its own tab at the bottom of the page.
- `confirm="..."` asks before running. `danger=True` makes the icon red.
- `icon="..."` picks an icon: power, restart, clock, monitor, lock, x, bolt.
- `listed=False` hides an action from the page; a status line can still offer it
  as a button (that's how **Cancel** shows up only when a shutdown is scheduled).
- Input types: `number` (with `min`, `max`, `presets`, `unit`), `time` (HH:MM),
  `text`, and `choice` (with `choices=[...]`). Values arrive already checked.
- `@remote.status` functions add lines to the status box at the top.
- `@remote.image(id, label, group=..., params=[...], refresh=1.0)` adds a picture
  the page can show and refresh. The function returns `(jpeg_or_png_bytes, "image/jpeg")`.
  See `plugins/screen.py`.
- A plugin that needs a package: add it to `requirements.txt`.

## Development

```powershell
python -m unittest discover -s tests -v
```

Layout:

| Path | What it does |
|------|--------------|
| `pcremote/registry.py` | actions, input checking, plugin loading |
| `pcremote/server.py` | web server and JSON API (`/api/actions`, `/api/status`, `/api/run/<id>`) |
| `pcremote/auth.py` | PIN hashing and wrong-PIN lockout |
| `pcremote/config.py` | `config.json` settings (not committed) |
| `pcremote/static/index.html` | the phone page |
| `plugins/` | features (`power.py` = shutdown/restart, `screen.py` = screen view) |
| `run.pyw` | started at login, with no window |
