from __future__ import annotations

import threading
from typing import Any, Callable, Dict


class HotkeyManager:
    """Best-effort global hotkey manager.

    Uses pynput when available. If pynput is missing or the OS blocks global
    hooks, the popup still works normally; hotkeys are simply disabled with a
    clear status message.
    """

    def __init__(self, config: Dict[str, Any], actions: Dict[str, Callable[[], None]]) -> None:
        self.config = config
        self.actions = actions
        self.listener = None
        self.thread: threading.Thread | None = None
        self.enabled = False
        self.error = ""

    def _hotkey_cfg(self) -> Dict[str, Any]:
        return (((self.config.get("ui", {}) or {}).get("popup", {}) or {}).get("hotkeys", {}) or {})

    def start(self) -> Dict[str, Any]:
        cfg = self._hotkey_cfg()
        if not bool(cfg.get("enabled", True)):
            return {"ok": False, "enabled": False, "reason": "hotkeys.disabled"}
        try:
            from pynput import keyboard  # type: ignore
        except Exception as exc:
            self.error = f"pynput 不可用：{exc}"
            return {"ok": False, "enabled": False, "reason": self.error}

        bindings: Dict[str, Callable[[], None]] = {}

        def add(name: str, default: str) -> None:
            raw = str(cfg.get(name) or default).strip()
            if raw and name in self.actions:
                bindings[raw] = self.actions[name]

        add("toggle_popup", "<ctrl>+<alt>+a")
        add("analyze_current_window", "<ctrl>+<alt>+s")
        add("what_am_i_doing", "<ctrl>+<alt>+d")
        add("toggle_observation", "<ctrl>+<alt>+o")

        if not bindings:
            return {"ok": False, "enabled": False, "reason": "no_bindings"}

        try:
            self.listener = keyboard.GlobalHotKeys(bindings)
            self.thread = threading.Thread(target=self.listener.run, name="popup-global-hotkeys", daemon=True)
            self.thread.start()
            self.enabled = True
            return {"ok": True, "enabled": True, "bindings": list(bindings.keys())}
        except Exception as exc:
            self.error = str(exc)
            return {"ok": False, "enabled": False, "reason": self.error}

    def stop(self) -> None:
        try:
            if self.listener:
                self.listener.stop()
        except Exception:
            pass
        self.enabled = False
