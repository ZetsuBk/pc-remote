"""Start PC Remote, or set its PIN.

    python -m pcremote            start the server
    python -m pcremote set-pin    choose a new PIN
"""
from __future__ import annotations

import getpass
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .auth import hash_pin, validate_pin
from .config import load_config, save_config
from .registry import Registry
from .server import make_server

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
LOG_DIR = ROOT / "logs"

log = logging.getLogger("pcremote")


def setup_logging() -> None:
    LOG_DIR.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    handlers: list[logging.Handler] = [
        RotatingFileHandler(LOG_DIR / "pcremote.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    ]
    if sys.stderr is not None:  # None under pythonw.exe
        handlers.append(logging.StreamHandler())
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in handlers:
        h.setFormatter(fmt)
        root.addHandler(h)


def _say(message: str) -> None:
    if sys.stderr is not None:
        print(message, file=sys.stderr)


def _ask_pin_console() -> str:
    while True:
        pin = getpass.getpass("Choose a PIN (at least 4 characters): ")
        if getpass.getpass("Type it again: ") != pin:
            print("The two PINs don't match. Try again.")
            continue
        try:
            validate_pin(pin)
        except ValueError as e:
            print(e)
            continue
        return pin


def _ask_pin_window() -> str:
    import tkinter as tk
    from tkinter import messagebox, simpledialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        while True:
            pin = simpledialog.askstring("PC Remote", "Choose a PIN for your phone\n(at least 4 characters):",
                                         show="*", parent=root)
            if pin is None:
                raise SystemExit(1)
            again = simpledialog.askstring("PC Remote", "Type the PIN again:", show="*", parent=root)
            if again is None:
                raise SystemExit(1)
            if pin != again:
                messagebox.showerror("PC Remote", "The two PINs don't match. Try again.", parent=root)
                continue
            try:
                validate_pin(pin)
            except ValueError as e:
                messagebox.showerror("PC Remote", str(e), parent=root)
                continue
            return pin
    finally:
        root.destroy()


def _stdin_is_console() -> bool:
    """True only if someone can type into stdin.

    On Windows the NUL device claims isatty() == True, so also ask Windows
    whether stdin is a real console.
    """
    if sys.stdin is None or not sys.stdin.isatty():
        return False
    if os.name != "nt":
        return True
    import ctypes
    import msvcrt

    try:
        handle = msvcrt.get_osfhandle(sys.stdin.fileno())
    except (OSError, ValueError):
        return False
    mode = ctypes.c_ulong()
    return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))


def ask_pin() -> str:
    """Ask for a new PIN in the terminal, or in a small window if there is none."""
    if _stdin_is_console():
        return _ask_pin_console()
    return _ask_pin_window()


def set_pin(config_path: Path) -> int:
    cfg = load_config(config_path)
    cfg.pin_hash = hash_pin(ask_pin())
    save_config(cfg, config_path)
    _say("PIN saved.")
    return 0


def serve(config_path: Path) -> int:
    setup_logging()
    cfg = load_config(config_path)
    if not cfg.pin_hash:
        msg = "No PIN set. Run install.ps1 or: python -m pcremote set-pin"
        log.error(msg)
        _say(msg)
        return 2
    registry = Registry()
    plugins_dir = Path(cfg.plugins_dir)
    if not plugins_dir.is_absolute():
        plugins_dir = ROOT / plugins_dir
    registry.load_plugins(plugins_dir)
    try:
        server = make_server(cfg, registry)
    except OSError as e:
        log.error("Could not start on port %s: %s (is PC Remote already running?)", cfg.port, e)
        _say(f"Could not start on port {cfg.port}: {e}")
        return 1
    log.info("PC Remote listening on %s:%s", cfg.host, cfg.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None, config_path: Path | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    config_path = Path(config_path) if config_path else CONFIG_PATH
    if not argv:
        return serve(config_path)
    if argv == ["set-pin"]:
        return set_pin(config_path)
    _say(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
