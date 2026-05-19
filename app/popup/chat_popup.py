from __future__ import annotations

import json
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox
from typing import Any, Dict

from app.clients.tts import check_tts_service
from app.config import PROJECT_ROOT, get_llm_api_key, load_config
from app.memory.manager import init_memory_files
from app.runtime.diagnostics import run_startup_diagnostics
from app.runtime.interrupts import InterruptController
from app.runtime.session_runner import SessionRunner
from app.tools.defaults import build_default_registry
from app.workspace.memory import ensure_workspace_memory_files
from app.screen.proactive import analyze_active_window_for_proactive, get_current_active_window, should_ignore_window_title
from app.desktop_context import get_active_desktop_context
from app.popup.hotkeys import HotkeyManager
from app.desktop_events import DesktopWinEventHook
from app.utils.logging import log_event, log_exception
from app.audio.output_cleanup import cleanup_output_audio
from app.audio.player import stop_audio_playback
from app.audio.tts_state import set_tts_state


_SCREEN_RE = re.compile(
    r"(屏幕|当前画面|电脑画面|截图|截屏|分析.*窗口|看一下.*窗口|看看.*窗口|怎么回|如何回复|回复建议|画面.*发生了什么|视频.*发生了什么|跟我一起看|帮我分析这个|分析当前页面|总结.*页面|总结.*文章|分析当前窗口)",
    re.I,
)


class ChatPopup:
    """Styled floating assistant popup.

    The UI intentionally keeps implementation dependencies minimal (Tkinter only)
    while providing a more polished launcher + popup experience. The main popup
    hides itself during content-level screen analysis so screenshots can capture
    the target window behind it.
    """

    BG = "#EEF2FB"
    CARD_BG = "#F8FAFF"
    PANEL_BG = "#F5F7FD"
    HEADER_BG = "#EEF0FB"
    INPUT_BG = "#FFFFFF"
    BORDER = "#DCE4F5"
    TEXT = "#2E3445"
    SUBTEXT = "#6F7890"
    BLUE = "#78A9F6"
    PURPLE = "#9780F3"
    USER_BG = "#E8F0FF"
    ASSIST_BG = "#EEF3FB"
    SYSTEM_BG = "#F0F4FC"

    def __init__(self, root: tk.Tk, config: Dict[str, Any]) -> None:
        self.root = root
        self.config = config
        self.interrupt = InterruptController()
        self.runner = SessionRunner(config=config, registry=build_default_registry(), interrupt=self.interrupt)
        self.queue: "queue.Queue[tuple[str, Any]]" = queue.Queue()
        self._proactive_stop = threading.Event()
        self._proactive_enabled = bool((((config.get("screen", {}) or {}).get("proactive", {}) or {}).get("enabled", True)))
        self._proactive_busy = False
        self._proactive_last_emit: dict[str, float] = {}
        self._proactive_event_times: list[float] = []
        self._entry_placeholder = "输入你想问的问题..."
        self._drag_offset = (0, 0)
        self._launcher_drag_start_pos = (0, 0)
        self._last_user_text = ""
        self._last_ai_text = ""
        self._message_labels: list[tk.Label] = []
        self._resize_state: dict[str, int] = {}
        self._popup_x = int((((config.get("ui", {}) or {}).get("popup", {}) or {}).get("x", 80)) or 80)
        self._popup_y = int((((config.get("ui", {}) or {}).get("popup", {}) or {}).get("y", 80)) or 80)
        self._launcher_x: int | None = None
        self._launcher_y: int | None = None
        self.hotkeys: HotkeyManager | None = None
        self._desktop_event_hook: DesktopWinEventHook | None = None
        self._voice_proc: subprocess.Popen | None = None
        self._voice_reader_thread: threading.Thread | None = None
        self._voice_stop = threading.Event()
        self._pet_bubble = None
        self._build_ui()
        self._setup_hotkeys()
        self._maybe_start_proactive_observer()
        self._maybe_start_voice_input()
        self.root.after(100, self._poll_queue)

    # ------------------------------
    # Window and launcher lifecycle
    # ------------------------------
    def _on_close(self) -> None:
        try:
            self._proactive_stop.set()
        except Exception:
            pass
        try:
            if self.hotkeys:
                self.hotkeys.stop()
        except Exception:
            pass
        try:
            self._stop_voice_input()
        except Exception:
            pass
        try:
            if self._desktop_event_hook:
                self._desktop_event_hook.stop()
        except Exception:
            pass
        try:
            if getattr(self, "_pet_bubble", None) and self._pet_bubble.winfo_exists():
                self._pet_bubble.destroy()
        except Exception:
            pass
        try:
            if getattr(self, "launcher", None) and self.launcher.winfo_exists():
                self.launcher.destroy()
        except Exception:
            pass
        self.root.destroy()

    def _hide_main_to_launcher(self) -> None:
        try:
            self._remember_main_geometry()
            self.root.withdraw()
            self._show_launcher()
            self._refresh_launcher_preview()
        except Exception:
            pass

    def _show_main_from_launcher(self) -> None:
        try:
            if getattr(self, "launcher", None) and self.launcher.winfo_exists():
                self.launcher.withdraw()
        except Exception:
            pass
        self.root.deiconify()
        try:
            x = int(getattr(self, '_popup_x', self.root.winfo_x()) or 80)
            y = int(getattr(self, '_popup_y', self.root.winfo_y()) or 80)
            self.root.geometry(f"{getattr(self, '_popup_width', 460)}x{getattr(self, '_popup_height', 680)}+{x}+{y}")
        except Exception:
            pass
        self.root.lift()
        self.root.focus_force()
        self.entry.focus_set()

    def _show_launcher(self) -> None:
        if not getattr(self, "launcher", None):
            self._build_launcher()
        try:
            pet_cfg = (((self.config.get("ui", {}) or {}).get("popup", {}) or {}).get("pet", {}) or {})
            lw = int(getattr(self, "_launcher_width", int(pet_cfg.get("launcher_width", 340) or 340)))
            lh = int(getattr(self, "_launcher_height", int(pet_cfg.get("launcher_height", 188) or 188)))
            x = self._launcher_x if self._launcher_x is not None else int(pet_cfg.get("x", self._popup_x + 24) or self._popup_x + 24)
            y = self._launcher_y if self._launcher_y is not None else int(pet_cfg.get("y", self._popup_y + 24) or self._popup_y + 24)
            self.launcher.geometry(f"{lw}x{lh}+{int(x)}+{int(y)}")
        except Exception:
            pass
        self.launcher.deiconify()
        self.launcher.lift()

    def _toggle_popup_visibility(self) -> None:
        try:
            if self.root.state() == "withdrawn":
                self._show_main_from_launcher()
            else:
                self._hide_main_to_launcher()
        except Exception:
            self._show_main_from_launcher()

    def _setup_hotkeys(self) -> None:
        def enqueue(text: str) -> None:
            self.queue.put(("hotkey_send", text))

        self.hotkeys = HotkeyManager(
            self.config,
            {
                "toggle_popup": lambda: self.queue.put(("hotkey_toggle", None)),
                "analyze_current_window": lambda: enqueue("分析当前窗口"),
                "what_am_i_doing": lambda: enqueue("我现在在干什么"),
                "toggle_observation": lambda: self.queue.put(("hotkey_observation", None)),
            },
        )
        result = self.hotkeys.start()
        if result.get("ok"):
            self.status.set("全局快捷键已启用。")
        elif (((self.config.get("ui", {}) or {}).get("popup", {}) or {}).get("hotkeys", {}) or {}).get("enabled", True):
            self.status.set("全局快捷键未启用：" + str(result.get("reason") or "未知原因"))


    # ------------------------------
    # Voice input process
    # ------------------------------
    def _maybe_start_voice_input(self) -> None:
        voice_cfg = (self.config.get("voice_input", {}) or {})
        if not bool(voice_cfg.get("enabled", False)) or not bool(voice_cfg.get("auto_start_popup", True)):
            return
        if self._voice_proc and self._voice_proc.poll() is None:
            return
        python_exe = str(voice_cfg.get("python_executable") or "").strip() or sys.executable
        cmd = [python_exe, "-u", str(PROJECT_ROOT / "voice_service.py"), "--json"]
        runtime_cfg = (voice_cfg.get("runtime", {}) or {})
        if not bool(runtime_cfg.get("print_partial", True)):
            cmd.append("--no-partial")
        try:
            self._voice_stop.clear()
            self._voice_proc = subprocess.Popen(
                cmd,
                cwd=str(PROJECT_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            self._voice_reader_thread = threading.Thread(target=self._read_voice_process_output, daemon=True, name="voice-input-reader")
            self._voice_reader_thread.start()
            self.status.set("语音输入正在启动……")
            log_event("voice_input", "voice_process_started", {"cmd": cmd}, self.config)
        except Exception as exc:
            self.status.set("语音输入启动失败。")
            self.queue.put(("voice_event", {"type": "error", "reason": f"语音输入启动失败：{exc}"}))
            log_exception("voice_input", "voice_process_start_failed", exc, config=self.config)

    def _stop_voice_input(self) -> None:
        self._voice_stop.set()
        proc = self._voice_proc
        self._voice_proc = None
        if not proc:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except Exception:
                    proc.kill()
        except Exception:
            pass

    def _read_voice_process_output(self) -> None:
        proc = self._voice_proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            if self._voice_stop.is_set():
                break
            raw = line.strip()
            if not raw:
                continue
            if raw.startswith("{") and raw.endswith("}"):
                try:
                    event = json.loads(raw)
                except Exception:
                    self.queue.put(("voice_log", raw))
                    continue
                event_type = str(event.get("type") or "")
                if event_type == "final":
                    self.queue.put(("voice_final", event))
                elif event_type == "partial":
                    self.queue.put(("voice_partial", event))
                else:
                    self.queue.put(("voice_event", event))
            else:
                # 模型库偶尔会打印普通日志；不作为用户输入处理。
                self.queue.put(("voice_log", raw))
        if not self._voice_stop.is_set():
            self.queue.put(("voice_event", {"type": "status", "text": "语音输入进程已停止。"}))

    # ------------------------------
    # UI building
    # ------------------------------
    def _build_ui(self) -> None:
        ui_cfg = ((self.config.get("ui", {}) or {}).get("popup", {}) or {})
        self.root.title(str(ui_cfg.get("title") or "AI语音助手"))
        width = int(ui_cfg.get("width", 460) or 460)
        height = int(ui_cfg.get("height", 680) or 680)
        x = int(ui_cfg.get("x", 80) or 80)
        y = int(ui_cfg.get("y", 80) or 80)
        self._popup_width = width
        self._popup_height = height
        self._popup_geometry = f"{width}x{height}+{x}+{y}"
        self.root.geometry(self._popup_geometry)
        self.root.resizable(True, True)
        self._popup_min_width = int(ui_cfg.get("min_width", 380) or 380)
        self._popup_min_height = int(ui_cfg.get("min_height", 520) or 520)
        try:
            self.root.minsize(self._popup_min_width, self._popup_min_height)
        except Exception:
            pass
        self.root.configure(bg=self.BG)
        self.root.attributes("-topmost", bool(ui_cfg.get("topmost", True)))
        try:
            self.root.attributes("-alpha", float(ui_cfg.get("opacity", 0.98) or 0.98))
        except Exception:
            pass
        try:
            self.root.overrideredirect(True)
        except Exception:
            pass
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<Configure>", self._on_root_configure)

        shell = tk.Frame(self.root, bg=self.BG)
        shell.pack(fill=tk.BOTH, expand=True, padx=14, pady=14)

        self.card = tk.Frame(shell, bg=self.CARD_BG, highlightthickness=1, highlightbackground=self.BORDER, bd=0)
        self.card.pack(fill=tk.BOTH, expand=True)

        # Header
        header = tk.Frame(self.card, bg=self.HEADER_BG, height=64)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        title = tk.Label(header, text="浅梦 AI 助手", bg=self.HEADER_BG, fg="#3C3C42", font=("Microsoft YaHei UI", 16, "bold"))
        title.pack(side=tk.LEFT, padx=20, pady=16)
        close_btn = tk.Label(header, text="×", bg=self.HEADER_BG, fg="#000000", font=("Segoe UI", 24))
        close_btn.pack(side=tk.RIGHT, padx=18)
        close_btn.bind("<Button-1>", lambda _e: self._on_close())
        for widget in (header, title):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)

        # content area
        content = tk.Frame(self.card, bg=self.CARD_BG)
        content.pack(fill=tk.BOTH, expand=True, padx=12, pady=(8, 0))

        self.msg_canvas = tk.Canvas(content, bg=self.CARD_BG, bd=0, highlightthickness=0)
        self.msg_scroll = tk.Scrollbar(content, orient=tk.VERTICAL, command=self.msg_canvas.yview)
        self.msg_canvas.configure(yscrollcommand=self.msg_scroll.set)
        self.msg_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.msg_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.msg_inner = tk.Frame(self.msg_canvas, bg=self.CARD_BG)
        self.msg_window = self.msg_canvas.create_window((0, 0), window=self.msg_inner, anchor="nw")
        self.msg_inner.bind("<Configure>", self._on_messages_configure)
        self.msg_canvas.bind("<Configure>", self._on_canvas_configure)
        self.msg_canvas.bind_all("<MouseWheel>", self._on_mousewheel)

        # Input area
        input_wrap = tk.Frame(self.card, bg=self.CARD_BG)
        input_wrap.pack(fill=tk.X, padx=16, pady=(8, 14))
        row = tk.Frame(input_wrap, bg=self.CARD_BG)
        row.pack(fill=tk.X)

        entry_shell = tk.Frame(row, bg=self.INPUT_BG, highlightbackground="#CFE0F6", highlightthickness=1)
        entry_shell.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 14), ipady=5)
        self.entry = tk.Text(entry_shell, height=2, wrap=tk.WORD, font=("Microsoft YaHei UI", 10), bd=0, bg=self.INPUT_BG, fg=self.SUBTEXT, insertbackground=self.TEXT)
        self.entry.pack(fill=tk.BOTH, expand=True, padx=12, pady=8)
        self.entry.insert("1.0", self._entry_placeholder)
        self.entry.bind("<FocusIn>", self._entry_focus_in)
        self.entry.bind("<Button-1>", self._entry_focus_in)
        self.entry.bind("<KeyPress>", self._entry_keypress)
        self.entry.bind("<FocusOut>", self._entry_focus_out)
        self.entry.bind("<Control-Return>", lambda _e: self._send())
        self.entry.bind("<Return>", self._enter_send)

        self.send_btn = tk.Canvas(row, width=88, height=52, bg=self.CARD_BG, highlightthickness=0, cursor="hand2")
        self.send_btn.pack(side=tk.RIGHT)
        self.send_btn.bind("<Configure>", lambda _e: self._draw_pill_button(self.send_btn, "发送", command=self._send))
        self._draw_pill_button(self.send_btn, "发送", command=self._send)

        bottom_bar = tk.Frame(input_wrap, bg=self.CARD_BG)
        bottom_bar.pack(fill=tk.X, pady=(8, 0))
        self.status = tk.StringVar(value="就绪")
        tk.Label(bottom_bar, textvariable=self.status, anchor="w", fg=self.SUBTEXT, bg=self.CARD_BG, font=("Microsoft YaHei UI", 9)).pack(side=tk.LEFT)
        mini_actions = tk.Frame(bottom_bar, bg=self.CARD_BG)
        mini_actions.pack(side=tk.RIGHT)
        self._small_action(mini_actions, "观察", self._toggle_proactive).pack(side=tk.LEFT)
        self._small_action(mini_actions, "置顶", self._toggle_topmost).pack(side=tk.LEFT, padx=(8, 0))
        self._small_action(mini_actions, "隐藏", self._hide_main_to_launcher).pack(side=tk.LEFT, padx=(8, 0))

        self._main_resize_grip = tk.Label(self.card, text="◢", bg=self.CARD_BG, fg="#8A96B0", cursor="size_nw_se", font=("Segoe UI", 12))
        self._main_resize_grip.place(relx=1.0, rely=1.0, anchor="se")
        self._main_resize_grip.bind("<ButtonPress-1>", lambda e: self._resize_window_start(e, self.root, "main"))
        self._main_resize_grip.bind("<B1-Motion>", lambda e: self._resize_window_drag(e, self.root, "main"))

        watch_note = "窗口切换观察已开启。" if self._proactive_enabled else "窗口切换观察未开启。"
        self._append(
            "系统",
            "你好呀～ 我可以分析当前窗口、总结当前页面，也可以根据可见内容回答问题。需要时我会在分析前临时隐藏自己，避免挡住目标窗口。" + watch_note,
            role="assistant",
        )

    def _build_launcher(self) -> None:
        """Build a small desk-pet launcher with one-line chat preview/input."""
        self.launcher = tk.Toplevel(self.root)
        self.launcher.withdraw()
        self.launcher.overrideredirect(True)
        self.launcher.configure(bg=self.BG)
        self.launcher.attributes("-topmost", True)
        pet_cfg = (((self.config.get("ui", {}) or {}).get("popup", {}) or {}).get("pet", {}) or {})
        lw = int(pet_cfg.get("launcher_width", 340) or 340)
        lh = int(pet_cfg.get("launcher_height", 188) or 188)
        lx = self._launcher_x if self._launcher_x is not None else int(pet_cfg.get("x", self._popup_x + 24) or self._popup_x + 24)
        ly = self._launcher_y if self._launcher_y is not None else int(pet_cfg.get("y", self._popup_y + 24) or self._popup_y + 24)
        self._launcher_width = lw
        self._launcher_height = lh
        self._launcher_geometry = f"{lw}x{lh}+{lx}+{ly}"
        self.launcher.geometry(self._launcher_geometry)
        self.launcher.bind("<Configure>", self._on_launcher_configure)
        try:
            self.launcher.resizable(True, True)
            self.launcher.minsize(int(pet_cfg.get("min_width", 240) or 240), int(pet_cfg.get("min_height", 130) or 130))
        except Exception:
            pass

        shell = tk.Frame(self.launcher, bg=self.BG, highlightthickness=1, highlightbackground="#D9E5F7")
        shell.pack(fill=tk.BOTH, expand=True)
        shell.bind("<ButtonPress-1>", self._launcher_drag_start)
        shell.bind("<B1-Motion>", self._launcher_drag_move)

        top = tk.Frame(shell, bg=self.BG)
        top.pack(fill=tk.X, padx=8, pady=(8, 4))
        top.bind("<ButtonPress-1>", self._launcher_drag_start)
        top.bind("<B1-Motion>", self._launcher_drag_move)
        self.launcher_orb = tk.Canvas(top, width=58, height=58, bg=self.BG, highlightthickness=0, cursor="hand2")
        self.launcher_orb.pack(side=tk.LEFT)
        self.launcher_orb.create_oval(6, 6, 52, 52, fill="#89AEF7", outline="#89AEF7")
        self.launcher_orb.create_text(29, 29, text="AI", fill="#FFFFFF", font=("Segoe UI", 15, "bold"))
        self.launcher_orb.bind("<ButtonPress-1>", self._launcher_drag_start)
        self.launcher_orb.bind("<B1-Motion>", self._launcher_drag_move)
        self.launcher_orb.bind("<ButtonRelease-1>", self._launcher_release)

        preview = tk.Frame(top, bg="#FFFFFF", highlightthickness=1, highlightbackground="#DDE8F9")
        preview.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0))
        self.launcher_user_var = tk.StringVar(value="你：暂无问题")
        self.launcher_ai_var = tk.StringVar(value="AI：我在这里，需要时叫我。")
        self.launcher_user_label = tk.Label(preview, textvariable=self.launcher_user_var, bg="#FFFFFF", fg="#5D6780", anchor="w", font=("Microsoft YaHei UI", 8), wraplength=max(120, lw - 110))
        self.launcher_user_label.pack(fill=tk.X, padx=8, pady=(6, 1))
        self.launcher_ai_label = tk.Label(preview, textvariable=self.launcher_ai_var, bg="#FFFFFF", fg=self.TEXT, anchor="w", font=("Microsoft YaHei UI", 9), wraplength=max(120, lw - 110))
        self.launcher_ai_label.pack(fill=tk.X, padx=8, pady=(1, 6))
        preview.bind("<ButtonPress-1>", self._launcher_drag_start)
        preview.bind("<B1-Motion>", self._launcher_drag_move)
        preview.bind("<Double-Button-1>", lambda _e: self._show_main_from_launcher())
        self.launcher_user_label.bind("<ButtonPress-1>", self._launcher_drag_start)
        self.launcher_user_label.bind("<B1-Motion>", self._launcher_drag_move)
        self.launcher_ai_label.bind("<ButtonPress-1>", self._launcher_drag_start)
        self.launcher_ai_label.bind("<B1-Motion>", self._launcher_drag_move)

        bottom = tk.Frame(shell, bg=self.BG)
        bottom.pack(fill=tk.X, padx=8, pady=(4, 8))
        self.mini_entry = tk.Entry(bottom, bg="#FFFFFF", fg=self.TEXT, relief=tk.FLAT, font=("Microsoft YaHei UI", 9))
        self.mini_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=7, padx=(0, 6))
        self.mini_entry.insert(0, "快速提问...")
        self.mini_entry.bind("<FocusIn>", self._mini_focus_in)
        self.mini_entry.bind("<FocusOut>", self._mini_focus_out)
        self.mini_entry.bind("<Return>", lambda _e: self._send_mini())
        tk.Button(bottom, text="发", command=self._send_mini, relief=tk.FLAT, bg="#8EA4F6", fg="#FFFFFF", activebackground="#7A95F0", cursor="hand2", width=4).pack(side=tk.RIGHT)

        actions = tk.Frame(shell, bg=self.BG)
        actions.pack(fill=tk.X, padx=8, pady=(0, 8))
        self._small_action(actions, "打开", self._show_main_from_launcher).pack(side=tk.LEFT)
        self._small_action(actions, "观察", self._toggle_proactive).pack(side=tk.LEFT, padx=(6, 0))
        self._launcher_resize_grip = tk.Label(shell, text="◢", bg=self.BG, fg="#8A96B0", cursor="size_nw_se", font=("Segoe UI", 11))
        self._launcher_resize_grip.place(relx=1.0, rely=1.0, anchor="se")
        self._launcher_resize_grip.bind("<ButtonPress-1>", lambda e: self._resize_window_start(e, self.launcher, "launcher"))
        self._launcher_resize_grip.bind("<B1-Motion>", lambda e: self._resize_window_drag(e, self.launcher, "launcher"))
    def _mini_focus_in(self, _event=None) -> None:
        if getattr(self, "mini_entry", None) and self.mini_entry.get().strip() == "快速提问...":
            self.mini_entry.delete(0, tk.END)

    def _mini_focus_out(self, _event=None) -> None:
        if getattr(self, "mini_entry", None) and not self.mini_entry.get().strip():
            self.mini_entry.insert(0, "快速提问...")

    def _refresh_launcher_preview(self) -> None:
        try:
            user = self._last_user_text or "暂无问题"
            ai = self._last_ai_text or "我在这里，需要时叫我。"
            self.launcher_user_var.set("你：" + (user[:36] + ("…" if len(user) > 36 else "")))
            self.launcher_ai_var.set("AI：" + (ai[:62] + ("…" if len(ai) > 62 else "")))
        except Exception:
            pass

    def _quick_send_from_launcher(self, text: str) -> None:
        self._send_text(text, return_to_launcher=True)

    def _send_mini(self) -> None:
        try:
            text = self.mini_entry.get().strip()
            if not text or text == "快速提问...":
                return
            self.mini_entry.delete(0, tk.END)
            self.mini_entry.insert(0, "快速提问...")
            self._send_text(text, return_to_launcher=True)
        except Exception:
            pass

    def _small_action(self, parent: tk.Widget, text: str, command):
        return tk.Button(
            parent,
            text=text,
            command=command,
            relief=tk.FLAT,
            bd=0,
            padx=10,
            pady=4,
            font=("Microsoft YaHei UI", 9),
            bg="#ECF2FD",
            fg="#5571A7",
            activebackground="#E2EBFB",
            activeforeground="#3E5E9B",
            cursor="hand2",
        )

    def _draw_pill_button(self, canvas: tk.Canvas, text: str, command) -> None:
        canvas.delete("all")
        w = int(canvas.winfo_width() if canvas.winfo_width() > 2 else (canvas.winfo_reqwidth() or canvas["width"] or 120))
        h = int(canvas.winfo_height() if canvas.winfo_height() > 2 else (canvas.winfo_reqheight() or canvas["height"] or 50))
        w = max(w, 120)
        h = max(h, 48)
        radius = h // 2
        fill_left = self.BLUE
        fill_right = self.PURPLE
        # simple two-tone pill approximation
        canvas.create_oval(2, 2, radius * 2, h - 2, fill=fill_left, outline=fill_left)
        canvas.create_rectangle(radius, 2, w - radius, h - 2, fill=fill_left, outline=fill_left)
        canvas.create_rectangle(w // 2, 2, w - radius, h - 2, fill=fill_right, outline=fill_right)
        canvas.create_oval(w - radius * 2, 2, w - 2, h - 2, fill=fill_right, outline=fill_right)
        canvas.create_text(w // 2, h // 2, text=text, fill="#FFFFFF", font=("Microsoft YaHei UI", 14, "bold"))
        canvas.bind("<Button-1>", lambda _e: command())

    # ------------------------------
    # Layout helpers
    # ------------------------------
    def _current_message_wrap(self) -> int:
        try:
            return max(260, min(int(self.root.winfo_width()) - 120, 820))
        except Exception:
            return 330

    def _update_message_wraps(self) -> None:
        wrap = self._current_message_wrap()
        for label in list(getattr(self, "_message_labels", []) or []):
            try:
                if label.winfo_exists():
                    label.configure(wraplength=wrap)
            except Exception:
                pass

    def _remember_main_geometry(self) -> None:
        try:
            if self.root.state() != "withdrawn":
                self._popup_width = max(int(self.root.winfo_width()), getattr(self, "_popup_min_width", 380))
                self._popup_height = max(int(self.root.winfo_height()), getattr(self, "_popup_min_height", 520))
                self._popup_x = int(self.root.winfo_x())
                self._popup_y = int(self.root.winfo_y())
        except Exception:
            pass

    def _on_root_configure(self, event=None) -> None:
        try:
            if event is not None and event.widget is not self.root:
                return
            if self.root.state() == "withdrawn":
                return
            w = max(int(self.root.winfo_width()), getattr(self, "_popup_min_width", 380))
            h = max(int(self.root.winfo_height()), getattr(self, "_popup_min_height", 520))
            self._popup_width, self._popup_height = w, h
            self._popup_x, self._popup_y = int(self.root.winfo_x()), int(self.root.winfo_y())
            self._update_message_wraps()
        except Exception:
            pass

    def _on_launcher_configure(self, event=None) -> None:
        try:
            if not getattr(self, "launcher", None) or (event is not None and event.widget is not self.launcher):
                return
            self._launcher_width = max(int(self.launcher.winfo_width()), 220)
            self._launcher_height = max(int(self.launcher.winfo_height()), 120)
            self._launcher_x = int(self.launcher.winfo_x())
            self._launcher_y = int(self.launcher.winfo_y())
            wrap = max(120, self._launcher_width - 110)
            for label_name in ("launcher_user_label", "launcher_ai_label"):
                label = getattr(self, label_name, None)
                if label is not None and label.winfo_exists():
                    label.configure(wraplength=wrap)
        except Exception:
            pass

    def _resize_window_start(self, event, window: tk.Toplevel | tk.Tk, key: str) -> None:
        try:
            self._resize_state = {
                "key": key,
                "start_x": int(event.x_root),
                "start_y": int(event.y_root),
                "start_w": int(window.winfo_width()),
                "start_h": int(window.winfo_height()),
            }
        except Exception:
            self._resize_state = {}

    def _resize_window_drag(self, event, window: tk.Toplevel | tk.Tk, key: str) -> None:
        try:
            st = getattr(self, "_resize_state", {}) or {}
            if st.get("key") != key:
                return
            min_w = getattr(self, "_popup_min_width", 380) if key == "main" else 240
            min_h = getattr(self, "_popup_min_height", 520) if key == "main" else 130
            new_w = max(int(min_w), int(st.get("start_w", min_w)) + int(event.x_root) - int(st.get("start_x", event.x_root)))
            new_h = max(int(min_h), int(st.get("start_h", min_h)) + int(event.y_root) - int(st.get("start_y", event.y_root)))
            window.geometry(f"{new_w}x{new_h}")
            if key == "main":
                self._popup_width, self._popup_height = new_w, new_h
                self._update_message_wraps()
            else:
                self._launcher_width, self._launcher_height = new_w, new_h
        except Exception:
            pass

    def _on_messages_configure(self, _event=None) -> None:
        self.msg_canvas.configure(scrollregion=self.msg_canvas.bbox("all"))
        self._scroll_to_bottom()

    def _on_canvas_configure(self, event) -> None:
        self.msg_canvas.itemconfigure(self.msg_window, width=event.width)

    def _on_mousewheel(self, event) -> None:
        try:
            self.msg_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        except Exception:
            pass

    def _scroll_to_bottom(self) -> None:
        self.msg_canvas.update_idletasks()
        self.msg_canvas.yview_moveto(1.0)

    def _drag_start(self, event) -> None:
        self._drag_offset = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _drag_move(self, event) -> None:
        x = event.x_root - self._drag_offset[0]
        y = event.y_root - self._drag_offset[1]
        self._popup_x, self._popup_y = int(x), int(y)
        self.root.geometry(f"+{x}+{y}")

    def _launcher_drag_start(self, event) -> None:
        self._drag_offset = (event.x_root - self.launcher.winfo_x(), event.y_root - self.launcher.winfo_y())
        self._launcher_drag_start_pos = (event.x_root, event.y_root)

    def _launcher_drag_move(self, event) -> None:
        x = event.x_root - self._drag_offset[0]
        y = event.y_root - self._drag_offset[1]
        self._launcher_x, self._launcher_y = int(x), int(y)
        self.launcher.geometry(f"+{x}+{y}")

    def _launcher_release(self, event) -> None:
        sx, sy = self._launcher_drag_start_pos
        if abs(event.x_root - sx) < 5 and abs(event.y_root - sy) < 5:
            self._show_main_from_launcher()

    def _pet_say(self, text: str, *, seconds: float = 7.0) -> None:
        """Show a small transient speech bubble near the launcher/popup."""
        try:
            if getattr(self, "_pet_bubble", None) and self._pet_bubble.winfo_exists():
                self._pet_bubble.destroy()
        except Exception:
            pass
        try:
            parent = self.launcher if getattr(self, "launcher", None) and self.launcher.winfo_viewable() else self.root
            x = parent.winfo_x() + 92
            y = parent.winfo_y() + 18
            bubble = tk.Toplevel(self.root)
            bubble.overrideredirect(True)
            bubble.attributes("-topmost", True)
            bubble.configure(bg=self.BG)
            frame = tk.Frame(bubble, bg="#FFFFFF", highlightthickness=1, highlightbackground="#D9E5F7")
            frame.pack(fill=tk.BOTH, expand=True)
            tk.Label(frame, text=str(text), bg="#FFFFFF", fg=self.TEXT, justify=tk.LEFT, wraplength=280, font=("Microsoft YaHei UI", 10)).pack(padx=14, pady=10)
            bubble.geometry(f"+{x}+{y}")
            self._pet_bubble = bubble
            bubble.after(int(seconds * 1000), lambda: bubble.destroy() if bubble.winfo_exists() else None)
        except Exception:
            pass

    # ------------------------------
    # proactive observer
    # ------------------------------
    def _toggle_proactive(self) -> None:
        self._proactive_enabled = not self._proactive_enabled
        if self._proactive_enabled:
            self._proactive_stop.clear()
            self._maybe_start_proactive_observer()
            self.status.set("窗口切换观察已开启。")
            self._append("系统", "窗口切换观察已开启。它会基于系统窗口信息给出简短提示；需要分析内容时，你再直接让我分析当前窗口就行。", role="system")
        else:
            self._proactive_stop.set()
            try:
                if self._desktop_event_hook:
                    self._desktop_event_hook.stop()
            except Exception:
                pass
            self.status.set("窗口切换观察已关闭。")
            self._append("系统", "窗口切换观察已关闭。", role="system")

    def _maybe_start_proactive_observer(self) -> None:
        cfg = ((self.config.get("screen", {}) or {}).get("proactive", {}) or {})
        if not self._proactive_enabled or not cfg.get("watch_active_window", True):
            return
        self._proactive_stop.clear()
        backend = str(cfg.get("backend") or "win_event_hook").lower()
        if backend in {"win_event_hook", "event", "auto"}:
            if self._desktop_event_hook is None:
                debounce_ms = int(cfg.get("event_debounce_ms", 260) or 260)
                min_interval_ms = int(cfg.get("event_min_interval_ms", 180) or 180)
                self._desktop_event_hook = DesktopWinEventHook(
                    on_event=lambda payload: self.queue.put(("desktop_event", payload)),
                    debounce_ms=debounce_ms,
                    min_interval_ms=min_interval_ms,
                    config=self.config,
                )
            result = self._desktop_event_hook.start()
            if result.get("ok"):
                self.status.set("窗口事件观察已开启。")
                log_event("desktop_events", "popup_event_backend_started", result, self.config)
                return
            # WinEventHook unavailable: fall back to lightweight polling.
            self.status.set("观察中：事件后端不可用，已使用轮询。")
            log_event("desktop_events", "popup_event_backend_fallback_to_polling", result, self.config)
        if getattr(self, "_proactive_thread", None) and self._proactive_thread.is_alive():
            return
        self._proactive_thread = threading.Thread(target=self._proactive_monitor_loop, name="popup-proactive-window-observer", daemon=True)
        self._proactive_thread.start()

    def _proactive_emit_key(self, ctx: Dict[str, Any], title: str) -> str:
        """Return a stable de-dup key for proactive prompts.

        General apps should prompt mainly on first open/use. Browser/media pages
        may prompt on meaningful title changes because page/video content changes
        without changing the process.
        """
        win = ctx.get("window") or {}
        category = str(ctx.get("category") or "unknown")
        process = str(win.get("process_name") or win.get("process_exe") or win.get("class_name") or "").lower().strip()
        title_norm = " ".join(str(title or "").split()).lower()
        if category in {"browser", "media"}:
            return f"content:{category}:{process}:{title_norm[:160]}"
        return f"app:{category}:{process or title_norm[:80]}"

    def _proactive_repeat_seconds(self, ctx: Dict[str, Any]) -> float:
        cfg = ((self.config.get("screen", {}) or {}).get("proactive", {}) or {})
        category = str(ctx.get("category") or "unknown")
        if category == "browser":
            return float(cfg.get("browser_title_cooldown_seconds", 45) or 45)
        if category == "media":
            return float(cfg.get("media_title_cooldown_seconds", cfg.get("browser_title_cooldown_seconds", 45)) or 45)
        return float(cfg.get("repeat_app_cooldown_seconds", cfg.get("repeat_title_cooldown_seconds", 900)) or 900)

    def _handle_desktop_event(self, payload: Dict[str, Any]) -> None:
        log_event("desktop_events", "popup_desktop_event_received", {"event": (payload or {}).get("event"), "title": (payload or {}).get("title"), "source": (payload or {}).get("source")}, self.config)
        if not self._proactive_enabled or self._proactive_busy:
            return
        if payload.get("event") == "hook_error":
            # Fall back silently: this is a backend switch, not a user-facing failure.
            log_event("desktop_events", "popup_hook_error_fallback", {"error": payload.get("error")}, self.config)
            self.status.set("观察中：事件后端不可用，已自动切到轮询。")
            try:
                if self._desktop_event_hook:
                    self._desktop_event_hook.stop()
            except Exception:
                pass
            self._desktop_event_hook = None
            self._maybe_start_polling_observer()
            return
        title = str((payload or {}).get("title") or "").strip()
        if title and should_ignore_window_title(self.config, title):
            return
        try:
            active = get_current_active_window(self.config)
            win = active.get("window") if active.get("ok") else {}
            active_title = str((win or {}).get("title") or title).strip()
            if not active_title or should_ignore_window_title(self.config, active_title):
                return
            # Remember latest external window and obtain semantic category.
            try:
                ctx = get_active_desktop_context(self.config)
            except Exception:
                ctx = {"ok": False, "window": win, "category": "unknown"}
            now = time.time()
            cfg = ((self.config.get("screen", {}) or {}).get("proactive", {}) or {})
            cooldown = float(cfg.get("cooldown_seconds", 20) or 20)
            repeat_cooldown = self._proactive_repeat_seconds(ctx)
            max_events_per_hour = int(cfg.get("max_messages_per_hour", 14) or 14)
            emit_key = self._proactive_emit_key(ctx, active_title)
            last_for_key = self._proactive_last_emit.get(emit_key, 0.0)
            self._proactive_event_times = [t for t in self._proactive_event_times if now - t < 3600]
            if len(self._proactive_event_times) >= max_events_per_hour:
                return
            if now - last_for_key < repeat_cooldown:
                return
            if self._proactive_event_times and now - self._proactive_event_times[-1] < cooldown:
                return
            self._proactive_last_emit[emit_key] = now
            self._proactive_event_times.append(now)
            self._proactive_busy = True
            self.queue.put(("proactive_trigger", {"title": active_title, "source": payload.get("source", "desktop_event"), "emit_key": emit_key}))
        except Exception:
            pass

    def _maybe_start_polling_observer(self) -> None:
        if getattr(self, "_proactive_thread", None) and self._proactive_thread.is_alive():
            return
        self._proactive_thread = threading.Thread(target=self._proactive_monitor_loop, name="popup-proactive-window-observer", daemon=True)
        self._proactive_thread.start()

    def _proactive_monitor_loop(self) -> None:
        cfg = ((self.config.get("screen", {}) or {}).get("proactive", {}) or {})
        interval = float(cfg.get("interval_seconds", 1.0) or 1.0)
        stable_seconds = float(cfg.get("stable_seconds", 1.1) or 1.1)
        cooldown = float(cfg.get("cooldown_seconds", 35) or 35)
        repeat_cooldown = float(cfg.get("repeat_title_cooldown_seconds", 180) or 180)
        max_events_per_hour = int(cfg.get("max_messages_per_hour", 20) or 20)
        last_title = ""
        pending_title = ""
        pending_since = 0.0
        last_emit_any = 0.0
        while not self._proactive_stop.is_set():
            try:
                if not self._proactive_enabled or self._proactive_busy:
                    self._proactive_stop.wait(interval)
                    continue
                active = get_current_active_window(self.config)
                win = active.get("window") if active.get("ok") else {}
                title = str((win or {}).get("title") or "").strip()
                if not title or should_ignore_window_title(self.config, title):
                    self._proactive_stop.wait(interval)
                    continue
                try:
                    ctx = get_active_desktop_context(self.config)
                except Exception:
                    ctx = {"ok": False, "window": win, "category": "unknown"}
                now = time.time()
                if title != last_title:
                    pending_title = title
                    pending_since = now
                    last_title = title
                if pending_title and now - pending_since >= stable_seconds:
                    emit_key = self._proactive_emit_key(ctx, pending_title)
                    repeat_cooldown = self._proactive_repeat_seconds(ctx)
                    last_for_key = self._proactive_last_emit.get(emit_key, 0.0)
                    self._proactive_event_times = [t for t in self._proactive_event_times if now - t < 3600]
                    under_hourly_limit = len(self._proactive_event_times) < max_events_per_hour
                    if under_hourly_limit and now - last_emit_any >= cooldown and now - last_for_key >= repeat_cooldown:
                        self._proactive_event_times.append(now)
                        self._proactive_busy = True
                        last_emit_any = now
                        self._proactive_last_emit[emit_key] = now
                        self.queue.put(("proactive_trigger", {"title": pending_title, "emit_key": emit_key}))
                    pending_title = ""
            except Exception:
                pass
            self._proactive_stop.wait(interval)

    def _start_proactive_analysis(self, payload: Dict[str, Any]) -> None:
        title = str((payload or {}).get("title") or "")
        self.status.set(f"检测到窗口切换：{title[:40]}……")
        self.root.after(40, lambda: self._run_proactive_worker(title))

    def _run_proactive_worker(self, title: str) -> None:
        def worker() -> None:
            try:
                result = analyze_active_window_for_proactive(self.config, self.config.get("llm", {}) or {})
                if result.get("ok"):
                    log_event("desktop_events", "proactive_worker_ok", {"title": result.get("title"), "category": result.get("category"), "message_preview": str(result.get("message") or "")[:160], "source": result.get("source")}, self.config)
                    self.queue.put(("proactive_reply", result))
                else:
                    log_event("desktop_events", "proactive_worker_failed", {"error": result.get("error")}, self.config)
                    self.queue.put(("proactive_done", {"error": result.get("error")}))
            except Exception as exc:
                self.queue.put(("proactive_done", {"error": str(exc)}))

        threading.Thread(target=worker, daemon=True, name="popup-proactive-analysis").start()

    # ------------------------------
    # Messages and input
    # ------------------------------
    def _append(self, who: str, text: str, *, role: str = "assistant") -> None:
        if role == "user":
            self._last_user_text = str(text)
        elif role == "assistant":
            self._last_ai_text = str(text)
        self._refresh_launcher_preview()
        wrap = tk.Frame(self.msg_inner, bg=self.CARD_BG)
        wrap.pack(fill=tk.X, pady=8, padx=10)

        anchor = tk.W if role in {"assistant", "system"} else tk.E
        bubble_bg = self.ASSIST_BG if role == "assistant" else self.USER_BG if role == "user" else self.SYSTEM_BG
        bubble = tk.Frame(wrap, bg=bubble_bg, highlightbackground="#D3E1F6", highlightthickness=1)
        bubble.pack(anchor=anchor, padx=8)

        if role != "user":
            label = tk.Label(bubble, text=who, bg=bubble_bg, fg="#5E6B86", font=("Microsoft YaHei UI", 9, "bold"), anchor="w")
            label.pack(fill=tk.X, padx=16, pady=(12, 2))
            msg_pad_top = 2
        else:
            msg_pad_top = 12
        msg = tk.Label(
            bubble,
            text=str(text),
            justify=tk.LEFT,
            wraplength=self._current_message_wrap(),
            bg=bubble_bg,
            fg=self.TEXT,
            font=("Microsoft YaHei UI", 11),
            anchor="w",
        )
        msg.pack(fill=tk.X, padx=16, pady=(msg_pad_top, 14))
        self._message_labels.append(msg)
        self._scroll_to_bottom()

    def _entry_focus_in(self, _event=None) -> None:
        current = self.entry.get("1.0", tk.END).strip()
        if current == self._entry_placeholder:
            self.entry.delete("1.0", tk.END)
            self.entry.configure(fg=self.TEXT)

    def _entry_keypress(self, _event=None) -> None:
        current = self.entry.get("1.0", tk.END).strip()
        if current == self._entry_placeholder:
            self.entry.delete("1.0", tk.END)
            self.entry.configure(fg=self.TEXT)

    def _entry_focus_out(self, _event=None) -> None:
        if not self.entry.get("1.0", tk.END).strip():
            self.entry.insert("1.0", self._entry_placeholder)
            self.entry.configure(fg=self.SUBTEXT)

    def _quick_send(self, text: str) -> None:
        self.entry.delete("1.0", tk.END)
        self.entry.insert("1.0", text)
        self.entry.configure(fg=self.TEXT)
        self._send()

    def _enter_send(self, event):
        if event.state & 0x0001:
            return None
        self._send()
        return "break"

    def _toggle_topmost(self) -> None:
        current = bool(self.root.attributes("-topmost"))
        self.root.attributes("-topmost", not current)
        self.status.set("已置顶。" if not current else "已取消置顶。")

    def _send(self) -> None:
        text = self.entry.get("1.0", tk.END).strip()
        if not text or text == self._entry_placeholder:
            return
        self.entry.delete("1.0", tk.END)
        self.entry.configure(fg=self.SUBTEXT)
        self.entry.insert("1.0", self._entry_placeholder)
        self._send_text(text, return_to_launcher=False)

    def _handle_local_observation_command(self, text: str, *, return_to_launcher: bool = False) -> bool:
        raw = str(text or "").strip()
        if not raw:
            return False
        if re.search(r"^(开始|开启|打开).{0,6}(观察|窗口观察|屏幕观察)", raw):
            self._append("你", raw, role="user")
            if not self._proactive_enabled:
                self._proactive_enabled = True
                self._proactive_stop.clear()
                self._maybe_start_proactive_observer()
            msg = "窗口切换观察已开启。我会优先监听 Windows 窗口事件，快速根据窗口标题和进程给你轻量提示；需要看具体内容时再分析当前窗口。"
            self._append("AI", msg, role="assistant")
            self._pet_say(msg)
            if return_to_launcher:
                self._show_launcher()
            return True
        if re.search(r"^(停止|关闭|结束).{0,6}(观察|窗口观察|屏幕观察)", raw):
            self._append("你", raw, role="user")
            if self._proactive_enabled:
                self._proactive_enabled = False
                self._proactive_stop.set()
                try:
                    if self._desktop_event_hook:
                        self._desktop_event_hook.stop()
                except Exception:
                    pass
            msg = "窗口切换观察已关闭。"
            self._append("AI", msg, role="assistant")
            self._pet_say(msg)
            if return_to_launcher:
                self._show_launcher()
            return True
        if re.search(r"(观察|窗口观察|屏幕观察).{0,6}(状态|开着|开启)", raw):
            self._append("你", raw, role="user")
            backend = "Windows 事件监听" if self._desktop_event_hook else "轻量轮询/未启动"
            state = "开启" if self._proactive_enabled else "关闭"
            msg = f"当前窗口切换观察：{state}。后端：{backend}。"
            self._append("AI", msg, role="assistant")
            if return_to_launcher:
                self._show_launcher()
            return True
        return False

    def _interrupt_previous_voice(self) -> None:
        """Stop currently playing segmented TTS before handling a new user input."""
        try:
            self.interrupt.request_interrupt()
            stop_audio_playback()
            set_tts_state(self.config, "idle", reason="interrupted_by_new_input")
            log_event("tts", "tts_interrupted_by_new_input", {}, self.config)
            # Clean stale generated output files immediately. The old background
            # worker also cleans its own paths when it exits, but this handles
            # cached/copied files left behind by an interrupted playback.
            cleanup_output_audio(self.config, reason="new_input_interrupt")
        except Exception:
            pass
        # New turns get a fresh controller so their own TTS is not affected by
        # the interrupt signal sent to older background workers.
        try:
            self.interrupt = InterruptController()
            self.runner.interrupt = self.interrupt
        except Exception:
            pass

    def _send_text(self, text: str, *, return_to_launcher: bool = False) -> None:
        text = str(text or "").strip()
        if not text:
            return
        self._interrupt_previous_voice()
        if self._handle_local_observation_command(text, return_to_launcher=return_to_launcher):
            return
        self._append("你", text, role="user")
        self.status.set("正在处理……")
        try:
            self.entry.configure(state=tk.DISABLED)
        except Exception:
            pass
        hide_for_screen = bool(_SCREEN_RE.search(text))
        if hide_for_screen:
            try:
                self.root.withdraw()
            except Exception:
                pass
            try:
                if getattr(self, "launcher", None) and self.launcher.winfo_exists():
                    self.launcher.withdraw()
            except Exception:
                pass
            self.root.after(320, lambda: self._run_in_thread(text, hide_for_screen=True, return_to_launcher=return_to_launcher))
        else:
            self._run_in_thread(text, hide_for_screen=False, return_to_launcher=return_to_launcher)

    def _run_in_thread(self, text: str, *, hide_for_screen: bool, return_to_launcher: bool = False) -> None:
        def worker() -> None:
            try:
                result = self.runner.run_user_turn(text)
                self.queue.put(("reply", result.reply))
            except Exception as exc:
                self.queue.put(("error", str(exc)))
            finally:
                self.queue.put(("done", {"hide_for_screen": hide_for_screen, "return_to_launcher": return_to_launcher}))

        threading.Thread(target=worker, daemon=True, name="popup-agent-turn").start()

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "reply":
                    self._append("AI", str(payload), role="assistant")
                elif kind == "error":
                    self._append("错误", str(payload), role="system")
                elif kind == "hotkey_toggle":
                    self._toggle_popup_visibility()
                elif kind == "hotkey_observation":
                    self._toggle_proactive()
                elif kind == "hotkey_send":
                    text = str(payload or "").strip()
                    if text:
                        self._send_text(text, return_to_launcher=False)
                elif kind == "voice_final":
                    event = payload if isinstance(payload, dict) else {}
                    text = str(event.get("text") or "").strip()
                    if text:
                        self.status.set("语音识别完成，正在处理……")
                        self._send_text(text, return_to_launcher=False)
                elif kind == "voice_partial":
                    event = payload if isinstance(payload, dict) else {}
                    text = str(event.get("text") or "").strip()
                    if text:
                        self.status.set("正在听：" + text[-48:])
                elif kind == "voice_event":
                    event = payload if isinstance(payload, dict) else {}
                    etype = str(event.get("type") or "")
                    msg = str(event.get("text") or event.get("reason") or "").strip()
                    if etype == "barge_in":
                        # 用户本人在 TTS 播放期间插话：立即停止当前语音，但暂不把它当作正式文本。
                        self._interrupt_previous_voice()
                        self.status.set("检测到你在说话，已停止当前语音。")
                        continue
                    if msg:
                        self.status.set(msg[:80])
                    if etype in {"error", "enroll_prompt", "enroll_done"} and msg:
                        role = "system" if etype == "error" else "assistant"
                        name = "语音" if etype != "error" else "语音错误"
                        self._append(name, msg, role=role)
                elif kind == "voice_log":
                    # 语音进程普通日志不刷屏，只在调试模式下显示到状态栏。
                    if bool((self.config.get("runtime", {}) or {}).get("debug", False)):
                        self.status.set(str(payload)[:80])
                elif kind == "desktop_event":
                    self._handle_desktop_event(payload if isinstance(payload, dict) else {})
                elif kind == "proactive_trigger":
                    self._start_proactive_analysis(payload if isinstance(payload, dict) else {})
                elif kind == "proactive_reply":
                    result = payload if isinstance(payload, dict) else {}
                    msg = str(result.get("message") or "我看到你切换到了一个新窗口。")
                    self._append("AI", msg, role="assistant")
                    self._pet_say(msg)
                    self.status.set("就绪。")
                    # 窗口切换提示只在弹窗/迷你气泡中显示，不走语音。
                    # 这样可以保留陪伴感，但避免切窗口时反复打断用户。
                    self._proactive_busy = False
                elif kind == "proactive_done":
                    self._proactive_busy = False
                    self.status.set("就绪。")
                elif kind == "done":
                    info = payload if isinstance(payload, dict) else {"hide_for_screen": bool(payload), "return_to_launcher": False}
                    if info.get("hide_for_screen"):
                        if info.get("return_to_launcher"):
                            self._show_launcher()
                        else:
                            self.root.deiconify()
                            try:
                                self.root.geometry(f"{getattr(self, '_popup_width', 460)}x{getattr(self, '_popup_height', 680)}+{getattr(self, '_popup_x', 80)}+{getattr(self, '_popup_y', 80)}")
                            except Exception:
                                pass
                            self.root.lift()
                    try:
                        self.entry.configure(state=tk.NORMAL)
                        if self.root.state() != "withdrawn":
                            self.entry.focus_set()
                    except Exception:
                        pass
                    self.status.set("就绪。")
                    self._refresh_launcher_preview()
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)


def _startup_config() -> Dict[str, Any]:
    config = load_config()
    diag_cfg = config.get("diagnostics", {}) or {}
    if diag_cfg.get("enabled", True):
        report = run_startup_diagnostics(config, network=diag_cfg.get("check_network_apis", True))
        if report.has_errors and diag_cfg.get("strict", False):
            raise RuntimeError("启动自检存在 ERROR，diagnostics.strict=true。")
    get_llm_api_key(config.get("llm", {}))
    init_memory_files(config)
    ensure_workspace_memory_files(config)
    tts_cfg = config.get("tts", {}) or {}
    runtime_cfg = config.get("runtime", {}) or {}
    if runtime_cfg.get("enable_tts", True) and tts_cfg.get("check_service_on_startup", True):
        check_tts_service(tts_cfg)
    return config


def launch() -> None:
    root = tk.Tk()
    try:
        config = _startup_config()
        ChatPopup(root, config)
        root.mainloop()
    except Exception as exc:
        messagebox.showerror("AI语音助手启动失败", str(exc))
        raise


if __name__ == "__main__":
    launch()
