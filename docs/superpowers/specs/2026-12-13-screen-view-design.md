# Screen view: design (short)

## Intent
From the phone, glance at the PC screen to see whether something has
finished (a download, a render, a game update). View only.

## Goals
- "Screen" section on the phone page. "Show screen" opens a picture that
  refreshes about once a second while it is open, and stops when it is
  closed or the page is hidden.
- Switch between the two monitors: **Main** (landscape, primary) and
  **Left** (portrait). Names come from where each monitor sits relative to
  the primary one.
- Tap the picture to switch between fit-to-width and full size (to read
  small text). Pinch zoom works too.
- If the screensaver is running, wake it before capturing (this turns the
  monitors on). User approved.
- Same PIN and home-network-only rules as the rest.

## Non-goals
Mouse or keyboard control, audio, video recording, access from outside home.

## Constraints
- The core stays stdlib-only. Plugins may need packages, listed in
  `requirements.txt`. `install.ps1` installs them.
- Fetched with the `X-PIN` header (via `fetch`, not `<img src>`), so the PIN never goes in a URL.
- Two monitors: DISPLAY2 primary 1920x1080 at (0,0), DISPLAY1 portrait
  1080x1920 at (-1080,-836).

## Approaches
1. **Pillow `ImageGrab` + JPEG (picked).** About 100–300 KB per frame, quick on Wi-Fi.
2. stdlib ctypes GDI capture + hand-built PNG. No package, but frames
   5–10x bigger and slower. Rejected for speed.
3. MJPEG stream (`multipart/x-mixed-replace`). Smoother, but `<img>`
   can't send the PIN header and the stream holds a thread open. Rejected:
   one picture a second is enough to check on things.

## Design (Claude's calls)
- Platform: `Registry.image(id, label, group, params, refresh=1.0)`;
  handler returns `(bytes, content_type)`; `Registry.render(id, params)`;
  `Registry.list_images()`. `GET /api/actions` also returns `images`.
  `GET /api/image/<id>?param=value` returns the picture.
- PIN check result is cached for a correct PIN, so once-a-second requests
  don't re-run the slow hash. Wrong PINs still take the slow path and the lockout.
- `plugins/screen.py`: monitors via ctypes (DPI-aware), capture with
  `ImageGrab.grab(bbox=…, all_screens=True)`, longest side capped at 1920,
  JPEG quality 70. Locked PC → error "Can't see the screen. The PC may be locked."
- UI: fetch → blob → `<img>`, next fetch only after the last one finished.
