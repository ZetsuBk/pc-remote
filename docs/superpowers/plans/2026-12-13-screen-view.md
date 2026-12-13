# Screen View Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** View the PC's monitors from the phone page, refreshed about once a second, as a plugin.

**Architecture:** The registry gains an "image" kind next to actions; the server exposes `GET /api/image/<id>`; `plugins/screen.py` captures a monitor with Pillow and returns JPEG; the page polls it with the PIN header while the view is open.

**Tech Stack:** Python 3.11, Pillow (plugin only), ctypes user32, vanilla JS.

**Spec:** `docs/superpowers/specs/2026-12-13-screen-view-design.md`

## Global Constraints
- Core (`pcremote/`) stays stdlib-only; `requirements.txt` lists `pillow>=10`.
- Image responses: `Cache-Control: no-store`, same 401/403/429 rules as the API.
- Frame: longest side ≤ 1920 px, JPEG quality 70.
- Tests: `python -m unittest discover -s tests -v`; screen tests skip if Pillow is missing.

## Review Focus
1. PC locked / capture fails → readable error in the view, retry, no crash. (Task 3 test)
2. A monitor unplugged after start → "That screen isn't connected." (400), not a 500. (Task 3 test)
3. Once-a-second polling must not re-run PBKDF2 on every request. (Task 1 test)
4. View closed or page hidden → polling stops. (Task 4 manual check)
5. Wrong PIN on the image endpoint still counts toward lockout. (Task 2 test)

---

### Task 1: Registry image kind + cached PIN check
**Files:** Modify `pcremote/registry.py`, `pcremote/auth.py`; Test `tests/test_registry.py`, `tests/test_auth.py`
**Interfaces (produces):**
- `Registry.image(id, label, group="General", params=(), refresh: float = 1.0)` decorator; handler `(**params) -> tuple[bytes, str]`
- `Registry.list_images() -> list[dict]` (id, label, group, params, refresh)
- `Registry.render(image_id, params) -> tuple[bytes, str]`, raising `UnknownAction` / `ParamError`; `TypeError` if the handler doesn't return `(bytes, "image/…")`
- ids are unique across actions and images
- `PinChecker(stored: str)` with `check(pin: str) -> bool`; remembers a correct PIN (SHA-256 digest, compare_digest) so the next correct check skips PBKDF2
- [ ] Tests: `test_image_listed_separately`, `test_render_coerces_params`, `test_render_unknown_raises`, `test_render_bad_result_raises_type_error`, `test_image_id_clashes_with_action`, `test_pin_checker_caches_correct_pin` (patch `pcremote.auth._derive` with wraps: 2 correct checks → 1 call), `test_pin_checker_wrong_pin_never_cached`
- [ ] RED → implement → GREEN → commit `feat: image kind in registry, cached PIN check`

### Task 2: Server image endpoint
**Files:** Modify `pcremote/server.py`; Test `tests/test_server.py`
**Interfaces:** `GET /api/actions` → `{"actions": [...], "images": [...]}`; `GET /api/image/<id>?k=v` → raw bytes with the handler's content type. Errors as JSON like the other endpoints. Uses `PinChecker`.
- [ ] Tests: `test_actions_include_images`, `test_image_ok_returns_bytes`, `test_image_requires_pin`, `test_image_bad_param_400`, `test_image_unknown_404`, `test_image_handler_error_500`, `test_image_wrong_pin_counts_toward_lockout`
- [ ] RED → implement → GREEN → commit `feat: image endpoint`

### Task 3: Screen plugin
**Files:** Create `plugins/screen.py`, `requirements.txt`; Test `tests/test_screen.py`
**Interfaces:**
- `name_monitors(monitors: list[tuple[int,int,int,int,bool]]) -> list[str]` (left, top, right, bottom, is_primary): primary "Main"; others "Left"/"Right"/"Above"/"Below" by centre offset (larger axis wins); repeats get " 2", " 3"
- `list_monitors() -> list[tuple[...]]` via `EnumDisplayMonitors` + `GetMonitorInfoW`, per-monitor DPI aware (thread context)
- `register(remote, grab=ImageGrab.grab, monitors=list_monitors, screensaver_running=…, wake=…, sleep=time.sleep)`; image `screen.view` "Screen", group "Screen", param `screen` choice of the names at load time, refresh 1.0
- Render: re-enumerate; name not found → `ParamError("That screen isn't connected.")`; screensaver running → `wake()`, `sleep(0.5)`; `grab(bbox=rect, all_screens=True)`; `OSError` → `RuntimeError("Can't see the screen. The PC may be locked.")`; downscale longest side to 1920; JPEG q70 → `(bytes, "image/jpeg")`
- [ ] Tests: `test_name_monitors_user_layout` (user's two monitors → ["Left", "Main"] order preserved per input), `test_name_monitors_right_above_and_repeats`, `test_choices_from_monitors`, `test_render_main_grabs_its_rect_and_returns_jpeg`, `test_render_downscales_4k`, `test_wakes_screensaver_first`, `test_no_wake_when_not_running`, `test_grab_failure_says_locked`, `test_unplugged_monitor_param_error`, `test_list_monitors_finds_primary` (real call, Windows only)
- [ ] RED → implement → GREEN → commit `feat: screen view plugin`

### Task 4: Phone UI + install + docs
**Files:** Modify `pcremote/static/index.html`, `install.ps1`, `README.md`
- UI: images render in their group card: "Show screen" toggle; choice param as a row of toggle buttons; picture area with "Updated HH:MM:SS"/error caption; loop fetch → blob URL (revoke old) → wait `refresh` s → repeat while open and `!document.hidden`; tap picture toggles fit/full size (scrollable).
- install.ps1: `python -m pip install -r requirements.txt --disable-pip-version-check -q`; on failure warn "Screen view needs Pillow" and continue.
- README: screen view section, requirements note.
- [ ] Headless screenshot at 390 px with a fake screen plugin; real smoke test of `/api/image/screen.view` on this PC; re-run install; commit `feat: screen view on the phone page`; push.
