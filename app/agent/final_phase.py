from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List

from app.agent.actions import parse_agent_action
from app.clients.llm import chat_with_llm
from app.core.final_reply import safe_final_reply
from app.utils.json_utils import extract_json

@dataclass
class AgentResult:
    answer: str
    topic: str = "日常闲聊"
    memory_should_update: bool = False
    tool_results: List[Dict[str, Any]] = field(default_factory=list)
    raw_actions: List[Dict[str, Any]] = field(default_factory=list)
    plan: str = ""
    observations: List[str] = field(default_factory=list)
    pending_confirmation: Dict[str, Any] | None = None


def _compact_json(result: Dict[str, Any], max_chars: int = 3500) -> str:
    # 只把对模型最有用的字段注入下一步，避免工具结果过大污染上下文。
    compact = {
        "ok": result.get("ok"),
        "tool": result.get("tool"),
        "summary": result.get("summary"),
        "error": result.get("error"),
        "details": result.get("details"),
        "mode": result.get("mode"),
        "queries": result.get("queries") or result.get("search_queries"),
        "results": result.get("results") or result.get("search_results"),
        "evidence_count": result.get("evidence_count"),
        "evidence_judge": result.get("evidence_judge"),
        "grounded_answer": result.get("grounded_answer"),
        "evidence_text": result.get("evidence_text"),
        "memories": result.get("memories"),
        "recent_messages": result.get("recent_messages"),
        "content": result.get("content"),
    }
    text = json.dumps({k: v for k, v in compact.items() if v not in [None, "", []]}, ensure_ascii=False, indent=2)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n...（内容过长，已截断）"
    return text


def _direct_answer_from_tool(tool_name: str, result: Dict[str, Any], user_text: str = "") -> str:
    """
    对确定性环境类工具直接生成最终自然语言回复。

    这些工具的答案高度结构化，不应再交给 LLM 自由总结，
    否则容易被长期记忆或项目上下文污染，出现“工具成功但答非所问”。
    """
    tool_name = str(tool_name or "")
    content = result.get("content") or {}

    if tool_name in {"geolocation", "location_manager", "current_location", "get_location", "where_am_i"}:
        if not result.get("ok"):
            err = result.get("error") or result.get("summary") or "未知原因"
            return f"我现在无法自动获取你的当前位置，原因是：{err}"

        city = content.get("city") or content.get("city_name") or ""
        region = content.get("region") or content.get("region_name") or ""
        country = content.get("country_name") or content.get("country") or ""

        parts = [x for x in [city, region, country] if x]
        source = str(content.get("source") or content.get("provider") or "")
        if source == "browser":
            source_note = "这是基于浏览器授权定位得到的结果。"
        elif source == "windows":
            source_note = "这是基于 Windows 系统位置服务得到的结果。"
        elif source == "manual":
            source_note = "这是你手动设置的默认位置。"
        elif source == "ip":
            source_note = "这是基于网络 IP 的定位，可能会有一定误差。"
        else:
            source_note = "定位可能会有一定误差。"
        acc = content.get("accuracy_m")
        acc_text = f"精度约 {round(float(acc))} 米。" if acc not in [None, ""] else ""
        if parts:
            return "你现在大致在" + "，".join(parts) + "。" + source_note + acc_text
        lat, lon = content.get("latitude"), content.get("longitude")
        if lat not in [None, ""] and lon not in [None, ""]:
            return f"我获取到你当前的大致坐标：纬度 {lat}，经度 {lon}。" + source_note + acc_text
        return result.get("summary") or "我获取到了定位结果，但没有解析出明确城市。"

    if tool_name in {"weather", "local_weather"}:
        if not result.get("ok"):
            err = result.get("error") or result.get("summary") or "未知原因"
            return f"我暂时没查到这里的天气，原因是：{err}"

        loc = content.get("location") or content.get("requested_location") or "当地"
        weather = content.get("weather") or "天气情况未知"
        temp = content.get("temperature_C")
        feels = content.get("feels_like_C")
        humidity = content.get("humidity")
        wind = content.get("wind_kmph")

        pieces = [f"{loc}现在{weather}"]
        if temp not in [None, ""]:
            pieces.append(f"气温{temp}摄氏度")
        if feels not in [None, ""]:
            pieces.append(f"体感{feels}摄氏度")
        if humidity not in [None, ""]:
            pieces.append(f"湿度{humidity}%")
        if wind not in [None, ""]:
            pieces.append(f"风速{wind}公里每小时")
        return "，".join(pieces) + "。"


    if tool_name == "system_info":
        if not result.get("ok"):
            err = result.get("error") or result.get("summary") or "未知原因"
            return f"我暂时没能读取你的电脑配置，原因是：{err}"
        info = content or {}
        gpu_items = info.get("gpus") or []
        gpu_text = "未检测到 NVIDIA GPU 信息"
        if isinstance(gpu_items, list) and gpu_items:
            parts = []
            for g in gpu_items[:2]:
                name = g.get("name") or "未知 GPU"
                total = g.get("memory_total_mb") or "?"
                used = g.get("memory_used_mb") or "?"
                parts.append(f"{name}，显存约 {total} MB，当前占用约 {used} MB")
            gpu_text = "；".join(parts)
        cpu = info.get("processor") or info.get("machine") or "未知处理器"
        cpu_count = info.get("cpu_count") or "未知"
        mem_total = info.get("memory_total_gb") or "未知"
        mem_avail = info.get("memory_available_gb") or "未知"
        disk = info.get("disk") or {}
        disk_text = ""
        if isinstance(disk, dict) and disk:
            disk_text = f"磁盘剩余约 {disk.get('free_gb', '未知')} GB。"
        conda = info.get("conda") or {}
        env = conda.get("conda_default_env") or conda.get("conda_prefix") or "未识别"
        return (
            f"我读取到你的电脑配置了：系统是 {info.get('platform', '未知系统')}，CPU/架构信息是 {cpu}，"
            f"逻辑核心数约 {cpu_count}；内存总量约 {mem_total} GB，可用约 {mem_avail} GB；"
            f"GPU 信息：{gpu_text}。{disk_text}当前 Python/Conda 环境是 {env}。"
            "整体来看，这套配置很适合本地运行 GPT-SoVITS、RAG、普通 7B/8B 级本地模型推理，以及一些轻量 Agent 工作流。"
        )

    if tool_name == "healthcheck":
        if not result.get("ok") and result.get("level") == "ERROR":
            prefix = "系统自检发现错误。"
        else:
            prefix = "系统自检完成。"
        items = content.get("items") if isinstance(content, dict) else result.get("items")
        if not items:
            items = result.get("items") or []
        ok, warn, error = [], [], []
        for item in items[:30] if isinstance(items, list) else []:
            level = item.get("level")
            name = item.get("name") or item.get("item") or "检查项"
            msg = item.get("message") or item.get("detail") or ""
            line = f"{name}：{msg}"
            if level == "ERROR":
                error.append(line)
            elif level == "WARN":
                warn.append(line)
            else:
                ok.append(line)
        parts = [prefix]
        if error:
            parts.append("需要优先处理的问题：" + "；".join(error[:3]) + "。")
        if warn:
            parts.append("提醒项：" + "；".join(warn[:4]) + "。")
        if ok:
            parts.append(f"其余 {len(ok)} 项检查正常。")
        return "".join(parts)



    if tool_name == "skill_list":
        if not result.get("ok"):
            return f"我暂时没能列出 Skill，原因是：{result.get('error') or result.get('summary') or '未知原因'}"
        skills = result.get("skills") or []
        if not skills:
            return "当前没有发现已安装的 Skill。"
        total = int(result.get("count") or len(skills))
        enabled_count = result.get("enabled_count")
        disabled_count = result.get("disabled_count")
        if enabled_count is None or disabled_count is None:
            enabled_count = sum(1 for item in skills if item.get("enabled", True))
            disabled_count = total - int(enabled_count)
        lines = [f"当前共安装 {total} 个 Skill，其中启用 {enabled_count} 个，禁用 {disabled_count} 个："]
        for item in skills[:40]:
            name = item.get("name") or "unknown"
            mode = item.get("workflow") or "prompt"
            enabled = "启用" if item.get("enabled", True) else "禁用"
            desc = item.get("description") or ""
            lines.append(f"- {name}：{enabled}，{mode}。{desc[:80]}")
        if len(skills) > 40:
            lines.append(f"还有 {len(skills) - 40} 个未显示。")
        return "\n".join(lines)

    if tool_name == "skill_validate":
        report = result.get("report") or {}
        if result.get("ok"):
            return f"Skill 校验通过：{report.get('name') or report.get('path') or ''}。"
        warnings = report.get("warnings") or []
        errors = report.get("errors") or []
        detail = "；".join([str(x) for x in (errors or warnings)[:5]])
        return "Skill 校验失败" + (f"：{detail}" if detail else "。")

    if tool_name == "skill_inspect":
        if not result.get("ok"):
            return f"我暂时没能查看这个 Skill，原因是：{result.get('error') or result.get('summary') or '未知原因'}"
        name = result.get("name") or "这个 Skill"
        desc = result.get("description") or ""
        workflow = result.get("workflow_status") or "prompt"
        has_scripts = "有 scripts" if result.get("has_scripts") else "无 scripts"
        warnings = result.get("warnings") or []
        warn_text = f"\n提醒：{'；'.join(map(str, warnings[:3]))}" if warnings else ""
        return f"{name}：{desc}\n模式：{workflow}；{has_scripts}。{warn_text}"

    if tool_name == "search" or "evidence_judge" in result:
        if not result.get("ok"):
            return f"搜索没有成功：{result.get('error') or result.get('summary') or '未知原因'}"
        grounded = result.get("grounded_answer") or result.get("answer") or ""
        if grounded:
            # ground_answer_from_evidence intentionally returns JSON so the model
            # cannot smuggle unsupported facts. For direct tool fast-path, render
            # that JSON into natural Chinese instead of showing raw JSON.
            try:
                data = extract_json(str(grounded))
                if isinstance(data, dict) and data.get("answer"):
                    return str(data.get("answer") or "").strip()
            except Exception:
                pass
            return str(grounded).strip()
        evidence_text = result.get("evidence_text") or ""
        if evidence_text and "暂无可靠证据" not in evidence_text:
            # 不再把搜索标题/摘要列表直接展示给用户；没有 grounded_answer 时，至少展示证据片段，
            # 让最终回复仍然是“基于证据的总结”，而不是搜索结果页。
            return "我找到了以下可用证据，但还没能生成完整总结：\n" + evidence_text[:1200]
        judge = result.get("evidence_judge") or {}
        reason = judge.get("reason") or result.get("error") or "没有抓取到足够可靠的网页正文。"
        return f"这次搜索没有形成可靠结论：{reason}\n建议检查 SearXNG、网页抓取、Embedding/Reranker 服务是否正常，或换一个更具体的问法。"

    if tool_name == "skill_create":
        if result.get("requires_confirmation"):
            return result.get("message") or "创建 Skill 需要你确认。"
        if not result.get("ok"):
            return f"Skill 创建失败：{result.get('error') or result.get('summary') or '未知原因'}"
        name = result.get("name") or "新 Skill"
        path = result.get("path") or ""
        report = result.get("report") or {}
        warnings = report.get("warnings") or []
        lines = [f"已创建 Skill：{name}。"]
        if path:
            lines.append(f"位置：{path}")
        lines.append(f"你可以继续说“检查 {name} skill”或直接提出相关任务来测试它。")
        if warnings:
            lines.append("提醒：" + "；".join(map(str, warnings[:3])))
        return "\n".join(lines)

    if tool_name == "skill_install":
        if result.get("requires_confirmation"):
            return result.get("message") or "安装 Skill 需要你确认。"
        if not result.get("ok"):
            return f"Skill 安装失败：{result.get('error') or result.get('summary') or '未知原因'}"
        name = result.get("name") or "Skill"
        path = result.get("path") or ""
        report = result.get("report") or {}
        warnings = report.get("warnings") or []
        lines = [f"已安装 Skill：{name}。"]
        if path:
            lines.append(f"位置：{path}")
        lines.append("状态：" + ("启用" if report.get("enabled", True) else "禁用") + "。")
        if warnings:
            lines.append("提醒：" + "；".join(map(str, warnings[:4])))
        return "\n".join(lines)

    if tool_name == "skill_enable":
        if result.get("requires_confirmation"):
            return result.get("message") or "启用/禁用 Skill 需要你确认。"
        if not result.get("ok"):
            return f"Skill 状态修改失败：{result.get('error') or result.get('summary') or '未知原因'}"
        return result.get("summary") or f"Skill {result.get('name') or ''} 状态已更新。"

    if tool_name == "skill_uninstall":
        if result.get("requires_confirmation"):
            return result.get("message") or "卸载 Skill 需要你确认。"
        if not result.get("ok"):
            return f"Skill 卸载失败：{result.get('error') or result.get('summary') or '未知原因'}"
        name = result.get("name") or "Skill"
        if result.get("purged"):
            return f"已永久删除 Skill：{name}。"
        trash_path = result.get("trash_path") or ""
        if trash_path:
            return f"已卸载 Skill：{name}。\n已移到：{trash_path}\n如果需要恢复，可以把该目录移回 workspace/skills/{name}。"
        return f"已卸载 Skill：{name}。"

    if tool_name in {"browser_page_context", "browser_video_context"}:
        answer = result.get("answer") or result.get("summary") or (result.get("content") or {}).get("answer")
        if answer:
            return str(answer)
        if not result.get("ok"):
            return f"我暂时没读取到足够的页面/视频上下文：{result.get('error') or '未知原因'}。你可以说“分析当前窗口”，我会用视觉模型看当前画面。"
        return "我已经读取到当前页面/视频上下文，但还没有生成明确总结。你可以继续问我这个页面或视频的具体问题。"

    if tool_name in {"desktop_active_window", "desktop_context_summary", "desktop_accessibility_text", "desktop_content_summary"}:
        if tool_name == "desktop_content_summary" and result.get("answer"):
            return str(result.get("answer"))
        if not result.get("ok"):
            return f"我暂时无法读取当前窗口信息：{result.get('error') or '未知原因'}"
        if tool_name == "desktop_accessibility_text":
            text = result.get("text") or (result.get("content") or {}).get("text") or ""
            if text:
                return "我读取到了当前窗口暴露的可访问文本，主要内容如下：\n" + str(text)[:1800]
        if tool_name == "desktop_content_summary":
            return str(result.get("answer") or result.get("summary") or "我已经尝试读取并总结当前窗口内容。")
        answer = result.get("answer") or result.get("summary") or "我已经读取到当前活动窗口。"
        caps = result.get("capabilities") or {}
        if caps and caps.get("needs_vision_for_visible_content"):
            return str(answer)
        return str(answer)

    if tool_name in {"screen_capture", "screen_read_text", "screen_analyze", "screen_active_window_analyze", "screen_window_list", "screen_window_capture", "screen_window_analyze", "screen_watch_start", "screen_watch_stop", "screen_watch_status"}:
        if not result.get("ok"):
            # Keep user-facing output friendly; raw provider errors are logged in logs/debug/screen.log.
            summary = str(result.get("summary") or "").strip()
            if summary and not summary.startswith("工具失败") and "HTTP" not in summary:
                return summary
            return "我这次没能成功理解当前画面。本地视觉模型可能没有启动、接口地址不匹配，或图片输入格式不兼容。详细错误我已经写入日志。"
        if tool_name == "screen_capture":
            cap = result.get("content") or result.get("capture") or {}
            return f"已截取当前屏幕，尺寸约 {cap.get('width') or result.get('width')}x{cap.get('height') or result.get('height')}。截图只作为短期缓存使用，不会作为长期记忆保存。"
        if tool_name == "screen_read_text":
            text = result.get("visible_text") or (result.get("content") or {}).get("visible_text") or ""
            model = result.get("model") or (result.get("content") or {}).get("model") or "当前视觉模型"
            if not text.strip():
                return f"我截取了当前屏幕，但 视觉模型没有读到足够清晰的文字。当前模型：{model}。"
            return f"我用视觉模型读取了当前屏幕文字。当前模型：{model}。主要内容如下：\n{text[:1800]}"
        if tool_name in {"screen_analyze", "screen_active_window_analyze"}:
            answer = result.get("answer") or result.get("summary") or (result.get("content") or {}).get("answer") or ""
            scene = result.get("scene") or (result.get("content") or {}).get("scene") or "unknown"
            if answer:
                return answer
            return f"我已经分析了当前屏幕，场景初步判断为 {scene}，但没有生成足够明确的结论。"
        if tool_name == "screen_window_list":
            wins = result.get("windows") or (result.get("content") or {}).get("windows") or []
            if not wins:
                return "我没有读取到可见窗口。可以先打开目标应用或页面，再让我重新列出窗口。"
            lines = [f"我读取到 {len(wins)} 个可见窗口，前几个是："]
            for w in wins[:12]:
                title = w.get("title") or "未命名窗口"
                size = f"{w.get('width')}x{w.get('height')}"
                active = "，当前活动" if w.get("is_active") else ""
                lines.append(f"- {title}（{size}{active}）")
            lines.append("你可以继续说：分析某个窗口标题，或复制上面窗口标题的一部分让我分析。")
            return "\n".join(lines)
        if tool_name == "screen_window_capture":
            title = result.get("title") or ((result.get("content") or {}).get("title")) or result.get("query") or "目标窗口"
            return f"已截取窗口：{title}，尺寸约 {result.get('width')}x{result.get('height')}。截图只作为短期缓存使用。"
        if tool_name == "screen_window_analyze":
            answer = result.get("answer") or result.get("summary") or (result.get("content") or {}).get("answer") or ""
            if answer:
                return answer
            title = result.get("title") or result.get("query") or "目标窗口"
            return f"我已经截取并分析了 {title}，但没有生成足够明确的结论。"
        if tool_name == "screen_watch_start":
            return result.get("summary") or "已开始观察屏幕。你可以随时说“停止观察屏幕”。"
        if tool_name == "screen_watch_stop":
            return result.get("summary") or "已停止屏幕观察。"
        if tool_name == "screen_watch_status":
            last = result.get("last_frame") or {}
            status = "正在观察" if result.get("watching") else "未开启"
            summary = last.get("summary") or result.get("summary") or "暂无最近屏幕摘要。"
            return f"屏幕观察状态：{status}。\n最近摘要：{summary}"

    if tool_name == "current_time":
        if not result.get("ok"):
            err = result.get("error") or result.get("summary") or "未知原因"
            return f"我暂时无法读取当前时间，原因是：{err}"
        dt = content.get("datetime") or content.get("iso") or ""
        tz = content.get("timezone") or ""
        if dt:
            return f"现在是 {dt}" + (f"，时区是 {tz}。" if tz else "。")
        return result.get("summary") or "我读取到了当前时间。"

    return ""


def _natural_final_fallback(messages: List[Dict[str, str]], llm_config: Dict[str, Any], agent_config: Dict[str, Any], reason: str = "") -> str:
    final_messages = messages + [
        {
            "role": "user",
            "content": (
                "请停止调用工具。现在只用自然语言给用户最终回复。"
                "回复要比一句话更完整：先给结论，再给 2 到 5 个关键点或必要解释；复杂问题要适度展开。"
                "不要输出 JSON，不要输出 Markdown 代码块，不要暴露内部 action。"
                f"\n原因：{reason}"
            ),
        }
    ]
    try:
        content = chat_with_llm(
            messages=final_messages,
            llm_config=llm_config,
            temperature=llm_config.get("temperature", 0.6),
            max_tokens=max(int(llm_config.get("max_tokens", 800) or 800), 900),
            timeout=agent_config.get("request_timeout", 120),
        ).strip()
        # 如果模型仍然输出 JSON，尝试解析；没有自然答案就给兜底。
        parsed = parse_agent_action(content)
        if parsed.action == "final" and parsed.answer and parsed.answer != content:
            return parsed.answer.strip()
        if content.startswith("{") and content.endswith("}"):
            return "好的，我已经处理好了。"
        return content or "好的，我已经处理好了。"
    except Exception:
        return "好的，我已经处理好了。"




def apply_evidence_caution(answer: str, tool_results: List[Dict[str, Any]]) -> str:
    """Make final answers respect insufficient search evidence.

    If the latest RAG/deep search explicitly says evidence is not enough, the
    final answer must not sound fully certain. This is intentionally generic and
    applies to any search-backed answer, not only a specific question type.
    """
    text = str(answer or "").strip()
    search_items = [x for x in tool_results if x.get("tool") == "search" or "evidence_judge" in x]
    if not search_items:
        return text
    item = search_items[-1]
    judge = item.get("evidence_judge") or {}
    evidence_count = int(item.get("evidence_count", 0) or 0)
    enough = bool(judge.get("enough", False)) if judge else evidence_count > 0
    if enough:
        return text
    caution_words = ["不确定", "证据不足", "没有找到", "无法确认", "可能", "需要进一步"]
    if any(w in text for w in caution_words):
        return text
    reason = judge.get("reason") or ("没有检索到可靠证据" if evidence_count <= 0 else "证据质量不足")
    return text + f"\n\n补充说明：这次检索的证据还不够充分，{reason}，所以以上结论需要保留一定不确定性。"
