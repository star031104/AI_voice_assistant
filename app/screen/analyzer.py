from __future__ import annotations

import re
import time
from typing import Any, Dict

from app.screen.capture import capture_screen
from app.screen.observation import answer_image_direct, observe_image
from app.screen.privacy import privacy_notice
from app.screen.state import add_frame_state, load_screen_state


def guess_scene(user_text: str = "", vision_answer: str = "") -> str:
    """Best-effort generic scene classifier for UI routing only."""
    text = "\n".join([str(user_text or ""), str(vision_answer or "")]).lower()
    if re.search(r"聊天|对话|消息|回复|输入框|conversation|chat|message|reply", text, re.I):
        return "communication"
    if re.search(r"视频|播放器|字幕|播放|暂停|画面|镜头|video|player|subtitle|frame", text, re.I):
        return "media"
    if re.search(r"traceback|error|exception|def |class |import |代码|终端|命令行|ide|editor|code", text, re.I):
        return "coding"
    if re.search(r"论文|abstract|introduction|参考文献|arxiv|doi|摘要|章节|pdf|文档|document", text, re.I):
        return "document"
    if re.search(r"http|网页|浏览器|搜索|网址|github|browser|web page", text, re.I):
        return "browser"
    if re.search(r"表格|图表|仪表盘|数据|dashboard|chart|table", text, re.I):
        return "data_view"
    return "unknown"


def analyze_screen(
    config: Dict[str, Any],
    *,
    user_text: str = "",
    mode: str = "auto",
    use_latest: bool = False,
    use_vlm: bool | None = None,
    llm_config: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    screen_cfg = config.get("screen", {}) or {}
    analyzer_cfg = screen_cfg.get("analyzer", {}) or {}
    mode = str(mode or analyzer_cfg.get("mode", "vision") or "vision").lower()

    latest = {}
    if use_latest:
        latest = (load_screen_state(config).get("last_frame") or {})
    if latest.get("path"):
        capture = {"ok": True, "path": latest.get("path"), "from_latest": True, "width": latest.get("width"), "height": latest.get("height")}
    else:
        capture = capture_screen(config)
    if not capture.get("ok"):
        return {"ok": False, "tool": "screen_analyze", "error": capture.get("error") or "截图失败", "capture": capture}

    vlm_cfg = screen_cfg.get("vlm", {}) or {}
    if use_vlm is None:
        use_vlm = bool(vlm_cfg.get("enabled", True))
    if not use_vlm:
        return {
            "ok": False,
            "tool": "screen_analyze",
            "error": "当前屏幕分析需要启用 screen.vlm.enabled。",
            "capture": capture,
        }

    direct = answer_image_direct(config, capture["path"], user_text=user_text or "分析当前屏幕", target="当前屏幕", mode=mode)
    observation = {}
    if direct.get("ok"):
        answer = str(direct.get("answer") or "").strip()
        scene = guess_scene(user_text, answer) or "unknown"
    else:
        answer = f"我已经截取当前屏幕，但视觉模型分析失败：{direct.get('error') or '未知原因'}"
        scene = "unknown"

    notice = privacy_notice(config)
    if notice and scene == "communication" and notice not in answer:
        answer += "\n\n" + notice

    frame = {
        "ts": time.time(),
        "path": capture.get("path"),
        "width": capture.get("width"),
        "height": capture.get("height"),
        "scene": scene,
        "summary": (observation.get("visual_summary") or answer)[:1200],
        "answer": answer[:1600],
        "observation": observation,
        "vision_used": bool(use_vlm),
        "text_source": "vision_direct",
    }
    add_frame_state(config, frame)

    visible_text = "\n".join(observation.get("visible_text") or [])
    return {
        "ok": bool(direct.get("ok")),
        "tool": "screen_analyze",
        "scene": scene,
        "answer": answer,
        "summary": answer,
        "observation": observation,
        "visible_text": visible_text if mode in {"text", "read_text", "vision_text"} else "",
        "text_source": "vision_direct",
        "vlm": direct.get("vlm") or {},
        "capture": {k: v for k, v in capture.items() if k != "path"} | {"path": capture.get("path")},
    }
