"""TEMPLATE: copy this file to add a feature to PC Remote.

Files in plugins/ whose name starts with "_" are skipped, so this one does
nothing until you copy it. To try it:

    1. Copy it to plugins/lock.py (any name not starting with "_").
    2. Restart PC Remote (run install.ps1 again, or log out and in).
    3. Refresh the page on your phone: a "Lock screen" button appears.

How it works
------------
PC Remote calls ``register(remote)`` once at start-up. Inside it, decorate
functions with ``@remote.action(...)``. Each one becomes a button. Whatever
string the function returns is shown on the phone.

    @remote.action(id, label, group="General", params=[...],
                   confirm="Ask before running?", danger=False, icon="lock")

Each group becomes a tab on the phone. Icons: power, restart, clock,
monitor, lock, x, bolt.

``params`` turns the button into a small form. Each ``Param`` is one input:

    Param("minutes", "Minutes", "number", default=10, min=1, max=60, presets=[5, 10], unit="min")
    Param("time", "Time", "time")                         # HH:MM picker
    Param("text", "Message", "text")                      # up to 200 characters
    Param("mode", "Mode", "choice", choices=["a", "b"])   # drop-down

Values arrive already checked and converted, as keyword arguments.

``@remote.status`` adds lines to the status strip at the top of the page:

    @remote.status
    def my_status():
        return [{"label": "Volume", "value": "50%"}]

If your function raises an exception, the phone shows its message.
"""
import subprocess

from pcremote.registry import Param  # noqa: F401  (used by the examples above)


def register(remote):
    @remote.action("example.lock", "Lock screen", group="Example", icon="lock")
    def lock_screen():
        subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"],
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return "Screen locked."
