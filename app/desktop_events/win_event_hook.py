from __future__ import annotations

import queue
import threading
import time
from typing import Any, Callable, Dict, Optional

from app.utils.logging import log_event, log_exception


class DesktopWinEventHook:
    """Windows foreground/title-change event hook.

    The callback itself stays tiny: it only captures event metadata and pushes it
    into a queue. A worker thread debounces events and calls the application
    callback. If SetWinEventHook is unavailable, callers can fall back to polling.
    """

    EVENT_SYSTEM_FOREGROUND = 0x0003
    EVENT_OBJECT_NAMECHANGE = 0x800C
    WINEVENT_OUTOFCONTEXT = 0x0000
    WINEVENT_SKIPOWNPROCESS = 0x0002
    OBJID_WINDOW = 0

    def __init__(
        self,
        *,
        on_event: Callable[[Dict[str, Any]], None],
        debounce_ms: int = 260,
        min_interval_ms: int = 180,
        config: Dict[str, Any] | None = None,
    ) -> None:
        self.on_event = on_event
        self.debounce_ms = max(60, int(debounce_ms or 260))
        self.min_interval_ms = max(50, int(min_interval_ms or 180))
        self.config = config or {}
        self._queue: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self._stop = threading.Event()
        self._hook_thread: Optional[threading.Thread] = None
        self._worker_thread: Optional[threading.Thread] = None
        self._hook_fg = None
        self._hook_name = None
        self._callback = None
        self.ok = False
        self.error = ""

    def start(self) -> Dict[str, Any]:
        log_event("desktop_events", "win_event_hook_start_requested", {"debounce_ms": self.debounce_ms, "min_interval_ms": self.min_interval_ms}, self.config)
        try:
            import win32gui  # type: ignore
            import pythoncom  # type: ignore
        except Exception as exc:
            self.error = f"pywin32 不可用，无法启用 SetWinEventHook：{exc}"
            log_exception("desktop_events", "win_event_hook_import_failed", exc, config=self.config)
            return {"ok": False, "error": self.error, "backend": "polling_fallback"}

        if self._hook_thread and self._hook_thread.is_alive():
            return {"ok": True, "already_running": True, "backend": "SetWinEventHook"}

        self._stop.clear()
        self._worker_thread = threading.Thread(target=self._worker_loop, name="desktop-event-dispatcher", daemon=True)
        self._worker_thread.start()

        def hook_loop() -> None:
            try:
                import ctypes
                from ctypes import wintypes
                import win32gui  # type: ignore

                user32 = ctypes.windll.user32
                WINEVENTPROC = ctypes.WINFUNCTYPE(
                    None,
                    wintypes.HANDLE,
                    wintypes.DWORD,
                    wintypes.HWND,
                    wintypes.LONG,
                    wintypes.LONG,
                    wintypes.DWORD,
                    wintypes.DWORD,
                )

                def _callback(hWinEventHook, event, hwnd, idObject, idChild, dwEventThread, dwmsEventTime):
                    if self._stop.is_set() or not hwnd:
                        return
                    if event == self.EVENT_OBJECT_NAMECHANGE and idObject not in (self.OBJID_WINDOW, 0):
                        return
                    now = time.time()
                    try:
                        title = str(win32gui.GetWindowText(hwnd) or "").strip()
                    except Exception:
                        title = ""
                    self._queue.put(
                        {
                            "event": "foreground" if event == self.EVENT_SYSTEM_FOREGROUND else "namechange",
                            "hwnd": int(hwnd),
                            "title": title,
                            "ts": now,
                            "source": "SetWinEventHook",
                        }
                    )

                self._callback = WINEVENTPROC(_callback)
                flags = self.WINEVENT_OUTOFCONTEXT | self.WINEVENT_SKIPOWNPROCESS
                self._hook_fg = user32.SetWinEventHook(
                    self.EVENT_SYSTEM_FOREGROUND,
                    self.EVENT_SYSTEM_FOREGROUND,
                    0,
                    self._callback,
                    0,
                    0,
                    flags,
                )
                self._hook_name = user32.SetWinEventHook(
                    self.EVENT_OBJECT_NAMECHANGE,
                    self.EVENT_OBJECT_NAMECHANGE,
                    0,
                    self._callback,
                    0,
                    0,
                    flags,
                )
                if not self._hook_fg and not self._hook_name:
                    raise RuntimeError("ctypes SetWinEventHook returned empty hook handles")
                self.ok = True
                log_event("desktop_events", "win_event_hook_started", {"hook_fg": bool(self._hook_fg), "hook_name": bool(self._hook_name), "backend": "ctypes.user32"}, self.config)

                class POINT(ctypes.Structure):
                    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

                class MSG(ctypes.Structure):
                    _fields_ = [
                        ("hwnd", wintypes.HWND),
                        ("message", wintypes.UINT),
                        ("wParam", wintypes.WPARAM),
                        ("lParam", wintypes.LPARAM),
                        ("time", wintypes.DWORD),
                        ("pt", POINT),
                    ]

                msg = MSG()
                PM_REMOVE = 0x0001
                while not self._stop.is_set():
                    while user32.PeekMessageW(ctypes.byref(msg), 0, 0, 0, PM_REMOVE):
                        user32.TranslateMessage(ctypes.byref(msg))
                        user32.DispatchMessageW(ctypes.byref(msg))
                    time.sleep(0.015)
            except Exception as exc:
                self.ok = False
                self.error = str(exc)
                log_exception("desktop_events", "win_event_hook_failed", exc, config=self.config)
                self._queue.put({"event": "hook_error", "error": self.error, "ts": time.time(), "source": "SetWinEventHook"})
            finally:
                try:
                    import ctypes
                    user32 = ctypes.windll.user32
                    if self._hook_fg:
                        user32.UnhookWinEvent(self._hook_fg)
                    if self._hook_name:
                        user32.UnhookWinEvent(self._hook_name)
                except Exception:
                    pass
                self._hook_fg = None
                self._hook_name = None
                log_event("desktop_events", "win_event_hook_stopped", {}, self.config)

        self._hook_thread = threading.Thread(target=hook_loop, name="desktop-win-event-hook", daemon=True)
        self._hook_thread.start()
        return {"ok": True, "backend": "SetWinEventHook", "events": ["foreground", "namechange"], "debounce_ms": self.debounce_ms}

    def stop(self) -> None:
        self._stop.set()
        log_event("desktop_events", "win_event_hook_stop_requested", {}, self.config)
        try:
            self._queue.put({"event": "stop", "ts": time.time()})
        except Exception:
            pass

    def _worker_loop(self) -> None:
        last_emit_at = 0.0
        pending: Dict[str, Any] | None = None
        pending_at = 0.0
        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=0.05)
                if item.get("event") == "stop":
                    break
                if item.get("event") == "hook_error":
                    try:
                        self.on_event(item)
                    except Exception as exc:
                        log_exception("desktop_events", "win_event_hook_callback_failed", exc, config=self.config, extra={"payload": item})
                    continue
                pending = item
                pending_at = time.time()
                while True:
                    try:
                        more = self._queue.get_nowait()
                        if more.get("event") == "stop":
                            self._stop.set()
                            break
                        if more.get("event") != "hook_error":
                            pending = more
                            pending_at = time.time()
                    except queue.Empty:
                        break
            except queue.Empty:
                pass

            if pending and (time.time() - pending_at) * 1000 >= self.debounce_ms:
                now = time.time()
                if (now - last_emit_at) * 1000 >= self.min_interval_ms:
                    payload = dict(pending)
                    payload["debounced_at"] = now
                    log_event("desktop_events", "desktop_event_debounced", {"event": payload.get("event"), "title": payload.get("title"), "hwnd": payload.get("hwnd")}, self.config)
                    try:
                        self.on_event(payload)
                    except Exception as exc:
                        log_exception("desktop_events", "desktop_event_dispatch_failed", exc, config=self.config, extra={"payload": payload})
                    last_emit_at = now
                pending = None
