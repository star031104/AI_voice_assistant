from __future__ import annotations

import time
from typing import Any, Dict

from app.browser_context import get_active_page_context, get_active_video_context
from app.clients.llm import chat_with_llm
from app.search import run_search
from app.tools.core.schema import Tool
from app.utils.logging import log_event, log_exception


def _ctx_config(context: Dict[str, Any]) -> Dict[str, Any]:
    return context.get("config", {}) if isinstance(context, dict) else {}


def _ctx_llm_config(context: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(context, dict):
        return {}
    return context.get("llm_config", {}) or ((_ctx_config(context).get("llm", {}) or {}))


def _browser_llm_timeout(llm_config: Dict[str, Any], default: int = 180) -> int:
    """Timeout for local page/video summarization.

    Older code capped this at 45 seconds, which made local 9B Q4 models fail
    even when the surrounding tool timeout was increased.  Here the LLM client
    timeout follows llm.request_timeout and keeps a sane lower bound.
    """
    try:
        return max(60, int(llm_config.get("request_timeout", default) or default))
    except Exception:
        return default


def _is_video_companion_question(question: str) -> bool:
    return bool(__import__('re').search(r"(陪我|一起|看会|聊聊|边看边聊|一起看|跟我)", str(question or ""), __import__('re').I))


def _is_stats_question(question: str) -> bool:
    import re
    return bool(re.search(r"(最近|近期|当前|现在|本赛季|这赛季).{0,12}(数据|战绩|表现|状态|胜率|排名|rating|stats|kda|kd|acs|adr|比分|成绩)|(.{0,12}(数据怎么样|表现怎么样|打得怎么样|状态怎么样|stats))", str(question or ""), re.I))


def _compact_search_results(results, limit: int = 5) -> str:
    lines = []
    for i, item in enumerate(list(results or [])[:limit], 1):
        title = str(item.get("title") or item.get("name") or "").strip()
        snippet = str(item.get("snippet") or item.get("body") or item.get("summary") or "").strip()
        url = str(item.get("url") or item.get("href") or "").strip()
        line = f"{i}. {title}"
        if snippet:
            line += f" — {snippet[:220]}"
        if url:
            line += f"\n   {url}"
        lines.append(line)
    return "\n".join(lines)


def _build_contextual_stats_query(question: str, vc: Dict[str, Any]) -> str:
    title = str(vc.get("page_title") or vc.get("title") or "").strip()
    window_title = str(((vc.get("window") or {}).get("title") or "")).strip()
    base = str(question or "").strip()
    context_title = title or window_title
    # Keep this generic: add current media/page title as context instead of hard-coding teams/games.
    parts = [base]
    if context_title and context_title not in base:
        parts.append(context_title)
    parts.append("recent stats performance")
    return " ".join([x for x in parts if x]).strip()


def _guess_game_for_stats(question: str, vc: Dict[str, Any]) -> str:
    blob = "\n".join([
        str(question or ""),
        str(vc.get("page_title") or vc.get("title") or ""),
        str(((vc.get("window") or {}).get("title") or "")),
        str(vc.get("url") or ""),
    ]).lower()
    if any(x in blob for x in ["valorant", "vct", "vlr.gg", "无畏契约", "瓦罗兰特", "瓦洛兰特"]):
        return "valorant"
    if any(x in blob for x in ["英雄联盟", "lol", "league of legends", "lpl", "lck"]):
        return "league_of_legends"
    if any(x in blob for x in ["cs2", "csgo", "counter-strike", "counter strike"]):
        return "counter_strike"
    if any(x in blob for x in ["dota", "dota2"]):
        return "dota2"
    return "unknown"


def _answer_stats_with_search(vc: Dict[str, Any], question: str, context: Dict[str, Any], llm_config: Dict[str, Any]) -> str:
    game = _guess_game_for_stats(question, vc)
    query = _build_contextual_stats_query(question, vc)
    if game == "valorant":
        query += " valorant stats site:vlr.gg/player OR site:vlr.gg/stats"
    elif game != "unknown":
        query += f" {game} esports stats site"
    else:
        query += " esports stats official database"
    search_result = run_search(query=query, context=context, mode="rag", category="近期数据", max_results=6).to_dict()
    grounded = str(search_result.get("grounded_answer") or "").strip()
    evidence_text = str(search_result.get("evidence_text") or "").strip()
    results_text = evidence_text if evidence_text and "暂无可靠证据" not in evidence_text else _compact_search_results(search_result.get("results") or search_result.get("search_results") or [], limit=6)
    if not grounded and not results_text.strip():
        return f"我尝试用当前视频/页面上下文去查这个数据，但没有拿到有效证据。你可以把游戏名、选手全名、队伍或赛事名再说具体一点，我再帮你查。"
    prompt = f"""你是电竞/视频陪伴助手。用户想问视频里人物或选手的近期数据。

用户问题：{question}
识别到的游戏类型：{game}
当前视频/页面标题：{vc.get('page_title') or vc.get('title') or ''}
搜索词：{query}
已生成的证据答案：
{grounded}

检索证据：
{results_text}

请用中文回答：
1. 优先使用“已生成的证据答案”和检索证据，而不是只复述搜索结果。
2. 如果不是无畏契约，先根据证据判断应该用哪个数据网站/来源。
3. 如果证据里有明确数据，就提炼关键数据；如果没有，明确说“没有找到完整数据”。
4. 不要编造没有的数值。
5. 适合语音陪伴，但要比一句话更具体，最多 7 句话。
"""
    try:
        return chat_with_llm(
            [{"role": "user", "content": prompt}],
            llm_config,
            temperature=0.2,
            max_tokens=420,
            timeout=_browser_llm_timeout(llm_config, 180),
        ).strip()
    except Exception:
        return "我先帮你快速查到了这些相关结果，但本地模型暂时没能整理成完整结论：\n" + results_text


def _summarize_page(ctx: Dict[str, Any], question: str, llm_config: Dict[str, Any], *, video: bool = False) -> str:
    title = ctx.get("page_title") or ctx.get("title") or "当前页面"
    url = ctx.get("url") or ""
    search_query = ctx.get("search_query") or ""
    if video:
        transcript = "\n".join(ctx.get("transcript_like_lines") or [])
        visible = str(ctx.get("visible_text") or "")[:8000]
        only_title = not transcript.strip() and not visible.strip()
        if transcript:
            text = transcript
            source_desc = "字幕/时间戳线索"
        elif visible.strip():
            text = visible
            source_desc = "页面可见文本"
        else:
            text = f"窗口标题：{title}\nURL：{url}\n窗口信息：{ctx.get('window') or {}}"
            source_desc = "窗口标题和系统元数据"
        if only_title and _is_video_companion_question(question):
            instruction = (
                "用户想要陪伴式看视频，但你目前只有标题/窗口信息，不能假装看到了画面或完整字幕。"
                "请用朋友式语气，基于标题说一句你能陪他怎么聊，并主动说明如果要聊当前画面，可以让你分析当前窗口。"
                "回答要短，最多 4 句。"
            )
            max_tokens = 260
        else:
            instruction = (
                "你正在陪用户看一个视频或媒体内容。优先基于标题、页面文本、字幕/转写/时间戳线索回答；"
                "如果只有窗口标题，就诚实说明只能根据标题推测，并给出可以继续聊的方向；"
                "不要声称看到了当前视频画面，除非用户调用了视觉窗口分析。"
            )
            max_tokens = 520
    else:
        text = str(ctx.get("text") or "")[:8000]
        if not text.strip():
            text = f"窗口标题：{title}\nURL：{url}\n搜索关键词：{search_query}\n窗口信息：{ctx.get('window') or {}}"
        source_desc = "页面/窗口结构化文本"
        if search_query:
            instruction = (
                "用户正在浏览或搜索。请只基于当前页面/窗口已读取到的标题、URL、可访问文本回答；"
                "不要根据搜索词主动联网补充，也不要假装已读完整搜索结果。"
            )
            max_tokens = 220
        else:
            instruction = "优先基于页面/窗口中的结构化文本来回答；不要声称看到了不可见内容。"
            max_tokens = 520
    prompt = f"""你是一个桌面陪伴助手，当前任务是基于已有上下文回答用户。

用户问题：{question}
页面/窗口标题：{title}
URL：{url}
搜索关键词：{search_query}
上下文来源：{source_desc}
要求：{instruction}

可用上下文：
{text}

请中文回答，语气自然一点。先给一句直接结论，再给 1-4 个关键点。不要输出调试信息。"""
    return chat_with_llm(
        [{"role": "user", "content": prompt}],
        llm_config,
        temperature=0.35,
        max_tokens=max_tokens,
        timeout=_browser_llm_timeout(llm_config, 180),
    ).strip()

def browser_page_context_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    question = str(args.get("question") or context.get("user_text") or "总结当前页面")
    summarize = bool(args.get("summarize", True))
    page = get_active_page_context(config)
    result: Dict[str, Any] = {
        "tool": "browser_page_context",
        "ok": bool(page.get("ok")),
        "page": page,
        "source": page.get("source"),
        "elapsed_ms": 0,
    }
    if not page.get("ok"):
        answer = "我没有读取到足够的页面上下文。你可以改用“分析当前窗口”，我会走视觉模型看当前画面。"
        result.update({"ok": False, "error": page.get("error") or "无法读取当前页面上下文。", "answer": answer, "summary": answer})
    elif summarize:
        text = str(page.get("text") or "")
        title = str(page.get("page_title") or page.get("title") or "")
        if len(text.strip()) < 80 and not title.strip():
            answer = "当前页面可访问文本太少。你可以说“分析当前窗口”，我会用视觉模型看当前画面。"
            result.update({"ok": True, "answer": answer, "summary": answer, "content": {"answer": answer, "page_title": title, "source": page.get("source")}})
        else:
            try:
                answer = _summarize_page(page, question, _ctx_llm_config(context), video=False)
                result.update({"ok": True, "answer": answer, "summary": answer, "content": {"answer": answer, "page_title": page.get("page_title"), "url": page.get("url"), "source": page.get("source")}})
            except Exception as exc:
                preview = (text or title)[:1600]
                answer = f"我读取到了当前窗口的一些上下文，但总结模型暂时失败：{exc}\n\n可用片段：\n{preview}\n\n你也可以说“分析当前窗口”让我用视觉模型看当前画面。"
                result.update({"ok": True, "answer": answer, "summary": answer, "llm_error": str(exc), "content": {"answer": answer, "page_title": title, "source": page.get("source")}})
    else:
        answer = page.get("page_title") or page.get("title") or "已读取页面上下文。"
        result.update({"answer": answer, "summary": "已读取当前页面上下文。", "content": page})
    result["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
    log_event("browser", "browser_page_context_tool_finished", {"ok": result.get("ok"), "source": result.get("source"), "elapsed_ms": result.get("elapsed_ms"), "answer_preview": str(result.get("answer") or result.get("summary") or "")[:180]}, config)
    return result


def browser_video_context_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    question = str(args.get("question") or context.get("user_text") or "总结当前视频")
    summarize = bool(args.get("summarize", True))
    vc = get_active_video_context(config)
    result: Dict[str, Any] = {
        "tool": "browser_video_context",
        "ok": bool(vc.get("ok")),
        "video_context": vc,
        "source": vc.get("source"),
        "elapsed_ms": 0,
    }
    if not vc.get("ok"):
        answer = "我没有读取到足够的视频页面或窗口标题上下文。你可以说“分析当前窗口”，我会截取当前窗口画面给视觉模型。"
        result.update({"ok": False, "error": vc.get("error") or "无法读取视频页面上下文。", "answer": answer, "summary": answer})
    elif summarize:
        try:
            if _is_stats_question(question):
                answer = _answer_stats_with_search(vc, question, context | {"config": config}, _ctx_llm_config(context))
            else:
                answer = _summarize_page(vc, question, _ctx_llm_config(context), video=True)
            # If only title metadata was available, make the limitation explicit but keep it companion-like.
            if (not _is_stats_question(question)) and vc.get("source") == "window_title_video_context" and "只能" not in answer and "标题" not in answer[:80]:
                answer = "我现在主要是根据窗口标题和系统信息在判断，还没有读取到字幕或页面正文。\n" + answer
            result.update({"ok": True, "answer": answer, "summary": answer, "content": {"answer": answer, "page_title": vc.get("page_title"), "url": vc.get("url"), "time_hints": vc.get("time_hints"), "source": vc.get("source"), "is_video_like": vc.get("is_video_like")}})
        except Exception as exc:
            title = vc.get("page_title") or vc.get("title") or "当前视频/页面"
            answer = f"我读取到了当前视频/窗口标题：{title}。但文本模型总结暂时失败：{exc}\n如果你想聊当前画面，可以说“分析当前窗口”。"
            result.update({"ok": True, "answer": answer, "summary": answer, "llm_error": str(exc), "content": {"answer": answer, "page_title": title, "source": vc.get("source")}})
    else:
        answer = vc.get("summary_hint") or "已读取视频页面上下文。"
        result.update({"answer": answer, "summary": "已读取视频页面上下文。", "content": vc})
    result["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
    log_event("browser", "browser_video_context_tool_finished", {"ok": result.get("ok"), "source": result.get("source"), "elapsed_ms": result.get("elapsed_ms"), "answer_preview": str(result.get("answer") or result.get("summary") or "")[:180]}, config)
    return result


BROWSER_PAGE_CONTEXT_TOOL = Tool(
    name="browser_page_context",
    description="读取当前浏览器/页面/窗口的标题、URL 和可访问文本；比截图快。适合总结当前页面、文章、网页内容。",
    parameters={"type": "object", "properties": {"question": {"type": "string"}, "summarize": {"type": "boolean"}}, "required": []},
    handler=browser_page_context_handler,
    group="browser",
    timeout_seconds=240,
    result_max_chars=16000,
)

BROWSER_VIDEO_CONTEXT_TOOL = Tool(
    name="browser_video_context",
    description="读取当前视频/媒体页面或原生媒体窗口的标题、URL、字幕/时间戳/可见文本线索；适合视频总结和围绕视频内容聊天。需要当前画面时再用视觉窗口分析。",
    parameters={"type": "object", "properties": {"question": {"type": "string"}, "summarize": {"type": "boolean"}}, "required": []},
    handler=browser_video_context_handler,
    group="browser",
    timeout_seconds=240,
    result_max_chars=16000,
)
