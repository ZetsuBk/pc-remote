"""Power plugin: shut down, restart, and schedule a shutdown."""
from __future__ import annotations

import math
import subprocess
import threading
from datetime import datetime, timedelta

from pcremote.registry import Param

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NOW_DELAY_SECONDS = 3  # lets the phone get its answer before the PC goes down


def _fmt_minutes(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} min"
    hours, mins = divmod(minutes, 60)
    return f"{hours} h {mins} min" if mins else f"{hours} h"


def register(remote, runner=subprocess.run, clock=datetime.now):
    state = {"pending": None}
    lock = threading.Lock()

    def run(*args: str) -> int:
        result = runner(["shutdown", *args], capture_output=True, creationflags=NO_WINDOW)
        return result.returncode

    def describe(when: datetime, now: datetime) -> str:
        minutes = math.ceil((when - now).total_seconds() / 60)
        day = " tomorrow" if when.date() > now.date() else ""
        return f"at {when:%H:%M}{day} (in {_fmt_minutes(minutes)})"

    def go(flag: str, seconds: int) -> None:
        """Cancel anything pending, then start a new shutdown/restart."""
        run("/a")
        state["pending"] = None
        code = run(flag, "/t", str(seconds))
        if code != 0:
            raise RuntimeError(f"Windows refused the command (shutdown exit code {code}).")

    def schedule(seconds: int) -> str:
        with lock:
            now = clock()
            go("/s", seconds)
            state["pending"] = now + timedelta(seconds=seconds)
            return f"PC will shut down {describe(state['pending'], now)}."

    @remote.action("power.shutdown", "Shut down now", group="Power", danger=True, icon="power",
                   confirm="Shut down the PC now? Unsaved work will be lost.")
    def shutdown_now():
        with lock:
            go("/s", NOW_DELAY_SECONDS)
        return "Shutting down…"

    @remote.action("power.restart", "Restart", group="Power", danger=True, icon="restart",
                   confirm="Restart the PC now? Unsaved work will be lost.")
    def restart():
        with lock:
            go("/r", NOW_DELAY_SECONDS)
        return "Restarting…"

    @remote.action("power.shutdown_in", "Shut down in", group="Power", icon="clock",
                   params=[Param("minutes", "Minutes", "number", default=30, min=1, max=1440,
                                 presets=[15, 30, 60, 120], unit="min")])
    def shutdown_in(minutes):
        return schedule(round(minutes * 60))

    @remote.action("power.shutdown_at", "Shut down at…", group="Power", icon="clock",
                   params=[Param("time", "Time", "time")])
    def shutdown_at(time):
        now = clock().replace(second=0, microsecond=0)
        hour, minute = map(int, time.split(":"))
        when = now.replace(hour=hour, minute=minute)
        if when <= now:
            when += timedelta(days=1)
        return schedule(max(1, int((when - clock()).total_seconds())))

    @remote.action("power.cancel", "Cancel scheduled shutdown", group="Power", icon="x", listed=False)
    def cancel():
        with lock:
            code = run("/a")
            state["pending"] = None
        return "Scheduled shutdown cancelled." if code == 0 else "No shutdown was scheduled."

    @remote.status
    def status():
        pending, now = state["pending"], clock()
        if not (pending and pending > now):
            return [{"label": "Shutdown scheduled", "value": "None", "active": False}]
        return [{"label": "Shutdown scheduled", "value": describe(pending, now), "active": True,
                 "icon": "clock", "action": {"id": "power.cancel", "label": "Cancel"}}]
