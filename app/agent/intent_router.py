from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class IntentRoute:
    intent: str
    topic: str
    priority: int = 0
    handled_by: str = "agent"
    direct_tool: str = ""
    tool_args: Dict[str, Any] = field(default_factory=dict)
    force_skill: str = ""
    rewritten_text: str = ""
    memory_query: str = ""
    should_bypass_agent: bool = False
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "intent": self.intent,
            "topic": self.topic,
            "priority": self.priority,
            "handled_by": self.handled_by,
            "direct_tool": self.direct_tool,
            "tool_args": self.tool_args,
            "force_skill": self.force_skill,
            "rewritten_text": self.rewritten_text,
            "memory_query": self.memory_query,
            "should_bypass_agent": self.should_bypass_agent,
            "reason": self.reason,
        }


_CREATE_MEMORY = re.compile(r"(记住|记一下|帮我记|保存|记录|以后记得|请记得|remember|save)", re.I)
_UPDATE_MEMORY = re.compile(r"(修改|更新|改成|改为|替换|覆盖|更正|修正|已有记忆|那条记忆|这条记忆|update|modify|replace)", re.I)
_DELETE_MEMORY = re.compile(r"(忘记|删除|清除|移除|不要再记住|别再记|取消记住|forget|delete)", re.I)


def is_memory_create_request(text: str) -> bool:
    text = str(text or "")
    return bool(_CREATE_MEMORY.search(text) and not _UPDATE_MEMORY.search(text) and not _DELETE_MEMORY.search(text))


def is_memory_update_request(text: str) -> bool:
    return bool(_UPDATE_MEMORY.search(str(text or "")))


def is_memory_delete_request(text: str) -> bool:
    return bool(_DELETE_MEMORY.search(str(text or "")))


def extract_memory_delete_query(text: str) -> str:
    q = str(text or "").strip()
    # Keep enough natural language for robust matching; only remove command noise.
    for pat in [
        r"请", r"帮我", r"麻烦", r"把", r"给我", r"一下", r"掉", r"了",
        r"忘记", r"删除", r"清除", r"移除", r"不要再记住", r"别再记", r"取消记住",
        r"记忆", r"长期记忆", r"用户", r"你记住的",
    ]:
        q = re.sub(pat, "", q, flags=re.I)
    q = q.strip(" ，。！？!?:：；;")
    return q or str(text or "").strip()




def _extract_skill_create_args(text: str) -> Dict[str, Any]:
    raw = str(text or "").strip()
    name = ""
    m = re.search(r"([A-Za-z0-9_-]{2,})\s*(?:skill|Skill|技能)", raw)
    if m:
        name = m.group(1)
    if not name:
        m = re.search(r"(?:创建|新建|生成|写)(?:一个|个)?\s*([A-Za-z0-9_-]{2,})", raw, re.I)
        if m:
            name = m.group(1)
    if not name:
        name = "new_skill"

    desc = raw
    m = re.search(r"(?:用来|用于|作用是|功能是|可以|帮助我)(.+)$", raw)
    if m:
        desc = m.group(1).strip(" ：:，。")
    desc = desc or f"帮助完成 {name} 相关任务"
    description = desc if len(desc) <= 160 else desc[:160]
    body = f"""# {name} Skill

## When to Use

Use this skill when the user wants to {description}.

适合在用户需要以下能力时使用：

- {description}
- 需要结构化分析、检查或给出改进建议
- 需要把结果整理成清晰的中文结论

## When NOT to Use

Do not use this skill when:

- 用户只是普通闲聊
- 用户需要执行高风险本地命令
- 用户没有提供足够上下文且必须先澄清

## Workflow Guidance

1. 先确认用户的输入对象、目标和输出格式。
2. 优先读取用户提供的文件、文本或项目上下文。
3. 按“发现的问题 → 原因 → 修改建议 → 可直接使用的结果”组织答案。
4. 不要输出内部工具 JSON，不要假装已经读取不存在的文件。

## Response Style

- 中文回答
- 结论优先
- 条理清楚
- 建议尽量可执行
"""
    return {"name": name, "description": description, "body": body, "enable": True, "overwrite": False}



def _extract_skill_name(text: str) -> str:
    raw = str(text or "").strip()
    # Prefer explicit English package names before/after skill.
    patterns = [
        r"([A-Za-z0-9_-]{2,})\s*(?:skill|Skill|技能|能力包)",
        r"(?:skill|Skill|技能|能力包)\s*[:：]?\s*([A-Za-z0-9_-]{2,})",
        r"(?:启用|禁用|卸载|删除|移除|移到|检查|校验|查看|安装)\s*(?:这个|该|一个|本地)?\s*([A-Za-z0-9_-]{2,})",
    ]
    for pat in patterns:
        m = re.search(pat, raw, re.I)
        if m:
            candidate = m.group(1).strip(" ：:，。,.！!？?")
            if candidate.lower() not in {"skill", "skills"}:
                return candidate
    return ""


def _extract_install_source(text: str) -> str:
    raw = str(text or "").strip()
    quoted = re.search(r"[\"'“”‘’]([^\"'“”‘’]+(?:\.zip|\.md|\.markdown|/SKILL\.md|\\SKILL\.md))?[\"'“”‘’]", raw, re.I)
    if quoted and quoted.group(1):
        return quoted.group(1).strip()
    m = re.search(r"(https?://\S+|[A-Za-z]:\\[^\s]+|/[^\s]+|\.\\[^\s]+|\./[^\s]+)", raw)
    if m:
        return m.group(1).strip(" ，。,.！!？?")
    return ""


def _route_skill_management(text: str) -> IntentRoute | None:
    raw = str(text or "")
    # Skill 包管理类请求必须优先于 memory_delete，否则“删除 xxx skill”会被误判为删除记忆。
    if not re.search(r"skills?|Skill|技能|skill包|Skill包|能力包", raw, re.I):
        return None

    if re.search(r"(列出|显示|有哪些|当前安装|列表|list)", raw, re.I):
        return IntentRoute("skill_list", "Skill 列表", 940, "tool", "skill_list", {"include_disabled": True}, should_bypass_agent=True, reason="用户要求列出已安装 Skill，直接调用 skill_list。")

    if re.search(r"(卸载|删除|移除|uninstall|remove)", raw, re.I):
        name = _extract_skill_name(raw)
        purge = bool(re.search(r"(永久|彻底|purge)", raw, re.I))
        return IntentRoute("skill_uninstall", "卸载 Skill", 935, "tool", "skill_uninstall", {"name": name, "purge": purge}, should_bypass_agent=bool(name), reason="用户要求卸载 Skill，直接调用 skill_uninstall。")

    if re.search(r"(禁用|停用|disable)", raw, re.I):
        name = _extract_skill_name(raw)
        return IntentRoute("skill_disable", "禁用 Skill", 934, "tool", "skill_enable", {"name": name, "enabled": False}, should_bypass_agent=bool(name), reason="用户要求禁用 Skill，直接调用 skill_enable(enabled=false)。")

    if re.search(r"(启用|开启|enable)", raw, re.I):
        name = _extract_skill_name(raw)
        return IntentRoute("skill_enable", "启用 Skill", 933, "tool", "skill_enable", {"name": name, "enabled": True}, should_bypass_agent=bool(name), reason="用户要求启用 Skill，直接调用 skill_enable(enabled=true)。")

    if re.search(r"(检查|校验|validate)", raw, re.I):
        name = _extract_skill_name(raw)
        return IntentRoute("skill_validate", "Skill 校验", 930, "tool", "skill_validate", {"name": name}, should_bypass_agent=bool(name), reason="用户要求校验 Skill，直接调用 skill_validate。")

    if re.search(r"(查看|详情|inspect|介绍)", raw, re.I):
        name = _extract_skill_name(raw)
        return IntentRoute("skill_inspect", "Skill 详情", 925, "tool", "skill_inspect", {"name": name}, should_bypass_agent=bool(name), reason="用户要求查看 Skill 详情，直接调用 skill_inspect。")

    if re.search(r"(创建|新建|生成|写|制作)", raw, re.I):
        return IntentRoute("skill_create", "创建 Skill", 920, "tool", "skill_create", _extract_skill_create_args(raw), should_bypass_agent=True, reason="用户明确要求创建 Skill，直接进入 skill_create，写入前仍由工具权限确认。")

    if re.search(r"(安装|下载|导入|install)", raw, re.I):
        source = _extract_install_source(raw)
        name = _extract_skill_name(raw)
        args = {"source": source}
        if name:
            args["name"] = name
        return IntentRoute("skill_install", "安装 Skill", 915, "tool", "skill_install", args, should_bypass_agent=bool(source), reason="用户要求安装 Skill；如果已提供 source，直接调用 skill_install。")

    return None



def _extract_window_query(text: str) -> str:
    raw = str(text or "").strip()
    # Explicit quoted window title wins. Example: 分析“项目管理”窗口。
    m = re.search(r"[\"“”'‘’]([^\"“”'‘’]{1,80})[\"“”'‘’]", raw)
    if m:
        return m.group(1).strip()

    # Generic title-fragment extraction. Do not hard-code specific apps here;
    # the user may pass any visible window title or broad category keyword.
    patterns = [
        r"(?:分析|看看|看一下|读取|识别|解释|截取|截图|截屏)\s*([^，。！？!?,]{1,60}?)(?:窗口|页面|应用|程序)",
        r"(?:窗口|页面|应用|程序)\s*[:：]?\s*([^，。！？!?,]{1,60})",
        r"([^，。！？!?,]{1,60}?)(?:窗口|页面|应用|程序)",
    ]
    stop_words = {"当前", "这个", "目标", "指定", "打开的", "可见", "所有", "列表", "一下", "现在"}
    for pat in patterns:
        m = re.search(pat, raw, re.I)
        if not m:
            continue
        q = m.group(1).strip(" 的这个当前请帮我麻烦你")
        q = re.sub(r"^(一下|这个|当前|目标|指定)", "", q).strip()
        if q and q.lower() not in stop_words:
            return q
    return ""


def _extract_search_query(text: str) -> str:
    q = str(text or "").strip()
    q = re.sub(r"^(帮我|请|麻烦你)?\s*(搜索一下|搜一下|查一下|查询一下|检索一下|搜索|查询|查找)\s*", "", q, flags=re.I).strip()
    return q or str(text or "").strip()



def _is_current_fact_query(text: str) -> bool:
    raw = str(text or "")
    return bool(
        re.search(r"(20[0-9]{2}|今天|现在|最新|近期|本届|本赛季)", raw, re.I)
        and re.search(r"(是谁|谁是|冠军|夺冠|获胜|结果|比分|决赛|winner|champion|final|什么时候|哪位|哪个)", raw, re.I)
    ) or bool(
        re.search(r"(羽毛球|网球|足球|篮球|公开赛|open|bwf|wta|atp|世界杯|世锦赛)", raw, re.I)
        and re.search(r"(是谁|谁是|冠军|夺冠|结果|比分|决赛|winner|champion|final)", raw, re.I)
    )


def _explicit_search_mode(text: str, query: str) -> str:
    raw = str(text or "")
    q = str(query or raw)
    if re.search(r"(深度|详细调研|多来源|可靠来源|证据|依据|引用|交叉验证)", raw, re.I):
        return "deep"
    if re.search(r"(官网|链接|网址|入口|下载|地址)$", q, re.I):
        return "rag"
    if _is_current_fact_query(q):
        return "rag"
    return "auto"

def disambiguate_user_text(text: str) -> str:
    """Resolve common ambiguous queries in this project context.

    The project is an AI/LLM voice agent. When the user asks about Transformer
    without electrical-power context, the intended topic is almost always the AI
    Transformer architecture rather than an electrical transformer.
    """
    raw = str(text or "")
    if re.search(r"Transformer|transformer", raw, re.I):
        if not re.search(r"变压器|电力|交流电|电压|电路|电气|绕组|铁芯|升压|降压", raw, re.I):
            if not re.search(r"自注意力|神经网络|架构|模型|AI|人工智能|NLP|大模型|LLM", raw, re.I):
                return raw.replace("Transformer", "人工智能领域的 Transformer 神经网络架构（自注意力机制）")
    return raw


def route_intent(user_text: str) -> IntentRoute:
    text = str(user_text or "").strip()
    low = text.lower()
    rewritten = disambiguate_user_text(text)

    skill_route = _route_skill_management(text)
    if skill_route is not None:
        return skill_route

    if is_memory_delete_request(text):
        q = extract_memory_delete_query(text)
        return IntentRoute(
            intent="memory_delete",
            topic="删除记忆",
            priority=1000,
            handled_by="tool",
            direct_tool="memory_delete",
            tool_args={"query": q},
            memory_query=q,
            should_bypass_agent=True,
            reason="用户明确要求忘记/删除记忆，必须直接进入 memory_delete，禁止记忆抽取。",
        )

    if is_memory_create_request(text):
        return IntentRoute(
            intent="memory_create",
            topic="用户信息记录",
            priority=980,
            handled_by="memory_extractor",
            should_bypass_agent=True,
            reason="用户要求保存新记忆，由 Memory Gate + Memory Extractor 统一处理，不调用工具。",
        )

    if re.search(r"(系统状态|自检|健康检查|检查系统|项目状态|诊断一下|检查项目)", text, re.I):
        return IntentRoute("healthcheck", "系统自检", 900, "tool", "healthcheck", {}, should_bypass_agent=True, reason="确定性自检工具可直接完成目标。")

    if re.search(r"(我现在在哪|我现在在哪里|当前位置|当前地点|地理位置|我在哪)$", text, re.I) or text in {"我现在在哪", "我现在在哪里", "我在哪"}:
        return IntentRoute("location", "用户位置", 900, "tool", "geolocation", {}, should_bypass_agent=True, reason="用户只询问当前位置，geolocation 可直接回答。")


    # Skill 包管理类请求必须优先直达 skill_* 工具，避免被 weather/search/github workflow 误触发。
    if re.search(r"(列出|显示|有哪些|当前安装|列表).*(skills?|Skill|技能|skill包|Skill包|能力包)|skills?\s*(list|列表)", text, re.I):
        return IntentRoute("skill_list", "Skill 列表", 940, "tool", "skill_list", {"include_disabled": True}, should_bypass_agent=True, reason="用户要求列出已安装 Skill，直接调用 skill_list。")

    if re.search(r"(检查|校验|validate).*(skills?|Skill|技能|能力包)", text, re.I):
        m = re.search(r"([A-Za-z0-9_-]{2,})\s*(?:skill|Skill|技能)?", text)
        name = m.group(1) if m else ""
        return IntentRoute("skill_validate", "Skill 校验", 930, "tool", "skill_validate", {"name": name}, should_bypass_agent=True, reason="用户要求校验 Skill，直接调用 skill_validate。")

    if re.search(r"(查看|详情|inspect|介绍).*(skills?|Skill|技能|能力包)", text, re.I):
        m = re.search(r"([A-Za-z0-9_-]{2,})\s*(?:skill|Skill|技能)", text)
        name = m.group(1) if m else ""
        return IntentRoute("skill_inspect", "Skill 详情", 925, "tool", "skill_inspect", {"name": name}, should_bypass_agent=True, reason="用户要求查看 Skill 详情，直接调用 skill_inspect。")

    if re.search(r"(创建|新建|生成|写|制作).{0,20}(skills?|Skill|技能|能力包)", text, re.I):
        return IntentRoute("skill_create", "创建 Skill", 920, "tool", "skill_create", _extract_skill_create_args(text), should_bypass_agent=True, reason="用户明确要求创建 Skill，直接进入 skill_create，写入前仍由工具权限确认。")

    if re.search(r"(安装|下载|导入).{0,20}(skills?|Skill|技能|能力包)", text, re.I):
        m = re.search(r"(https?://\S+|[A-Za-z]:\\[^\s]+|/[^\s]+|\.\\[^\s]+)", text)
        source = m.group(1) if m else ""
        return IntentRoute("skill_install", "安装 Skill", 915, "tool", "skill_install", {"source": source}, should_bypass_agent=bool(source), reason="用户要求安装 Skill；如果已提供 source，直接调用 skill_install。")

    if re.search(r"(现在几点|当前时间|今天日期|今天星期|几点了|现在时间)", text, re.I):
        return IntentRoute("time", "当前时间", 850, "tool", "current_time", {}, should_bypass_agent=True, reason="用户只询问时间，current_time 可直接回答。")

    if re.search(r"(电脑配置怎么样|本机配置怎么样|我的电脑配置|显卡.*怎么样|GPU.*怎么样|CPU.*怎么样|内存.*怎么样)", text, re.I) and not re.search(r"(部署|模型|大模型|llama|量化|Q4|Q5)", text, re.I):
        return IntentRoute("system_info", "电脑配置", 850, "tool", "system_info", {}, should_bypass_agent=True, reason="用户只询问本机硬件概况，system_info 可直接回答。")

    # Esports data / VLR explicit lookup: route to the Valorant VLR Skill package,
    # not to a generic browser/video tool. The Skill owns VLR-specific parsing.
    if re.search(r"(vlr\.gg|\bvlr\b|无畏契约|瓦罗兰特|瓦洛兰特|valorant|VCT|瓦).{0,40}(数据|战绩|表现|状态|选手|队伍|stats|rating|acs|adr|kast|kd|查询|查看|查一下)", text, re.I):
        return IntentRoute("valorant_vlr", "无畏契约/VLR 数据查询", 893, "skill", force_skill="valorant_vlr", rewritten_text=text, reason="用户显式要求查询无畏契约/VLR 数据，进入 valorant_vlr Skill Package。")


    if re.search(r"^(帮我|请|麻烦你)?\s*(搜索一下|搜一下|查一下|查询一下|检索一下|搜索|查询|查找)", text, re.I):
        query = _extract_search_query(rewritten)
        # 显式“查一下”也走 RAG：先搜网页，再抓取正文、排序、总结，避免只返回 snippets。
        mode = _explicit_search_mode(text, query)
        return IntentRoute("search", "资料搜索", 830, "tool", "search", {"query": query, "mode": mode, "category": "资料"}, should_bypass_agent=True, reason="用户明确要求搜索，直接调用 search；事实类问题自动升级到 RAG 证据链。")

    if _is_current_fact_query(text):
        return IntentRoute("search", "实时事实查询", 825, "tool", "search", {"query": rewritten, "mode": "rag", "category": "事实查询"}, should_bypass_agent=True, reason="用户询问当前/赛事/结果类事实，直接联网 RAG，避免模型凭旧知识回答。")

    # Screen observer requests: explicit, user-initiated only.
    if re.search(r"(停止|关闭|结束).{0,8}(观察|监控|看).{0,8}(屏幕|电脑画面|画面)", text, re.I):
        return IntentRoute("screen_watch_stop", "屏幕观察", 890, "tool", "screen_watch_stop", {}, should_bypass_agent=True, reason="用户明确要求停止屏幕观察。")

    if re.search(r"(开始|开启|启动).{0,8}(观察|监控|看).{0,8}(屏幕|电脑画面|画面)", text, re.I):
        return IntentRoute("screen_watch_start", "桌面观察", 889, "tool", "screen_watch_start", {"use_vlm": False}, should_bypass_agent=True, reason="用户明确要求开始观察，默认使用快速窗口元数据；只有内容级问题才截图调用视觉模型。")

    if re.search(r"(屏幕观察|观察屏幕|监控屏幕).{0,8}(状态|开着|运行|有没有)", text, re.I):
        return IntentRoute("screen_watch_status", "屏幕观察状态", 888, "tool", "screen_watch_status", {}, should_bypass_agent=True, reason="用户要求查看屏幕观察状态。")

    if re.search(r"(截图|截屏).{0,8}(当前屏幕|屏幕|电脑画面|当前画面)", text, re.I):
        return IntentRoute("screen_capture", "当前屏幕截图", 887, "tool", "screen_capture", {}, should_bypass_agent=True, reason="用户明确要求截取当前屏幕。")

    if re.search(r"(读取|识别|提取).{0,12}(屏幕|画面|当前屏幕).{0,8}(文字|文本)", text, re.I) or re.search(r"(屏幕|当前画面).{0,8}(文字|文本)", text, re.I):
        return IntentRoute("screen_read_text", "屏幕文字读取", 886, "tool", "screen_read_text", {"question": text}, should_bypass_agent=True, reason="用户明确要求读取屏幕文字，使用配置中的视觉模型读图。")


    # Current media/person/player stats: use current page/video title as context and do RAG web lookup.
    # This prevents short local-context failures for questions like "这个选手最近数据怎么样" while watching a match.
    if re.search(r"(这个|这位|他|她|选手|队伍|人物|主播|作者|玩家|player|team|选手名|名字|jingg|something).{0,18}(最近|近期|当前|现在|本赛季|这赛季).{0,16}(数据|战绩|表现|状态|胜率|排名|rating|stats|kda|kd|acs|adr|成绩)|(.{0,20}(数据怎么样|表现怎么样|打得怎么样|状态怎么样|stats))", text, re.I):
        return IntentRoute("browser_video_context", "当前视频/人物数据查询", 892, "tool", "browser_video_context", {"question": text, "summarize": True}, should_bypass_agent=True, reason="用户询问当前视频/人物/选手近期数据，优先结合当前视频标题和联网证据总结。")

    # Browser/video context: text-first, Sider-like path. Use page metadata, visible text, captions/timestamps before screenshots.
    if (
        re.search(r"(总结|概括|讲什么|讲了什么|讲的是什么|内容是什么|在讲什么|聊聊|一起看|陪我看|看会).{0,18}(视频|播放|直播|媒体|影片|节目|番剧|课程)", text, re.I)
        or re.search(r"(这个|当前|现在).{0,8}(视频|播放|直播|媒体|影片|节目|番剧|课程).{0,16}(讲什么|讲了什么|讲的是什么|内容|总结|概括|聊|看)", text, re.I)
        or re.search(r"(跟我|陪我|一起).{0,8}(看|聊).{0,8}(视频|播放|直播|影片|节目|番剧)", text, re.I)
    ):
        return IntentRoute("browser_video_context", "当前视频上下文", 891, "tool", "browser_video_context", {"question": text, "summarize": True}, should_bypass_agent=True, reason="用户要求理解视频/媒体内容，优先读取页面标题、字幕/时间戳和可访问文本；只有当前画面问题才截图调用 VLM。")

    if re.search(r"(总结|概括|提炼|梳理|主要内容|讲什么|在讲什么).{0,14}(当前|这个|现在).{0,8}(页面|网页|文章|文档|窗口|内容)", text, re.I) or re.search(r"(这个|当前|现在).{0,8}(页面|网页|文章|文档|窗口).{0,10}(讲什么|主要内容|总结|概括)", text, re.I):
        return IntentRoute("browser_page_context", "当前页面上下文", 890, "tool", "browser_page_context", {"question": text, "summarize": True}, should_bypass_agent=True, reason="用户要求总结当前页面/窗口内容，优先使用浏览器/Accessibility 文本；不足时再提示使用视觉分析。")

    if re.search(r"(读取|识别|提取).{0,12}(当前|这个|现在).{0,8}(页面|网页|窗口|应用|文档).{0,8}(文字|文本|内容)", text, re.I):
        return IntentRoute("desktop_accessibility_text", "当前窗口可访问文本读取", 888, "tool", "desktop_accessibility_text", {}, should_bypass_agent=True, reason="用户要求读取当前窗口文字，优先使用 Windows UI Automation。")



    if re.search(r"(当前|现在|活动).{0,8}(窗口|应用|程序).{0,8}(是什么|哪个|名称|标题)", text, re.I):
        return IntentRoute("desktop_active_window", "当前活动窗口", 885, "tool", "desktop_active_window", {}, should_bypass_agent=True, reason="用户询问当前活动窗口，直接读取系统窗口元数据。")

    if re.search(r"(列出|显示|查看).{0,8}(窗口|打开的窗口|当前窗口)", text, re.I):
        return IntentRoute("screen_window_list", "窗口列表", 884, "tool", "screen_window_list", {}, should_bypass_agent=True, reason="用户要求列出当前可见窗口。")

    if re.search(r"(截取|截图|截屏).{0,20}(窗口|页面|应用|程序)", text, re.I):
        q = _extract_window_query(text)
        if q:
            return IntentRoute("screen_window_capture", "指定窗口截图", 883, "tool", "screen_window_capture", {"query": q, "activate": True}, should_bypass_agent=True, reason="用户要求截取指定窗口。")

    if re.search(r"(分析|看看|看一下|解释|识别|读取).{0,12}(当前|活动|这个|现在).{0,8}(窗口|页面|应用|程序)", text, re.I):
        return IntentRoute("screen_active_window_analyze", "当前活动窗口内容分析", 883, "tool", "screen_active_window_analyze", {"question": text, "mode": "vision"}, should_bypass_agent=True, reason="用户要求分析当前/活动窗口内容，截取当前活动窗口并由视觉模型直接回答。")

    if re.search(r"(分析|看看|看一下|解释|识别|读取).{0,20}(窗口|页面|应用|程序)", text, re.I):
        q = _extract_window_query(text)
        if q:
            return IntentRoute("screen_window_analyze", "指定窗口分析", 882, "tool", "screen_window_analyze", {"query": q, "question": text, "activate": True}, should_bypass_agent=True, reason="用户要求分析指定窗口。")

    if re.search(r"(我现在|现在我|当前我).{0,8}(在干什么|在做什么|在看什么|正在干什么|正在做什么|正在看什么)", text, re.I) or text in {"我现在在干什么", "我现在在做什么", "我现在在看什么"}:
        return IntentRoute("desktop_context_summary", "当前活动窗口", 886, "tool", "desktop_context_summary", {}, should_bypass_agent=True, reason="用户询问当前在做什么，优先读取 Windows 活动窗口元数据，避免不必要的截图和视觉模型调用。")

    if re.search(r"(分析|看看|看一下|解释|识别|读取|帮我看|一起看).{0,16}((这个|当前|现在).{0,8}(页面|网页|画面|窗口|内容|视频|东西)|页面|网页|画面|窗口|内容|视频|东西)", text, re.I) or re.search(r"(我该怎么回|怎么回复|如何回复|帮我回|帮我想.*回复|想个回复|回复建议|草拟回复|可见对话|当前对话|输入框|画面.*发生了什么|视频.*发生了什么|当前画面.*什么|跟我一起看)", text, re.I):
        return IntentRoute("screen_active_window_analyze", "当前活动窗口内容分析", 885, "tool", "screen_active_window_analyze", {"question": text, "mode": "vision"}, should_bypass_agent=True, reason="用户要求理解当前可见内容，截取当前活动窗口并直接由视觉模型回答。")

    if re.search(r"(分析|看看|看一下|识别|解释).{0,12}(当前屏幕|屏幕|电脑画面|当前画面)", text, re.I):
        return IntentRoute("screen_analyze", "屏幕分析", 884, "tool", "screen_analyze", {"question": text, "use_vlm": True, "mode": "vision"}, should_bypass_agent=True, reason="用户明确要求基于当前屏幕回答，使用配置中的视觉模型分析。")

    if re.search(r"(天气|气温|温度|下雨|降雨|湿度|风速|带伞|适合出门)", text, re.I):
        return IntentRoute("weather", "天气", 800, "skill", force_skill="weather", rewritten_text=rewritten, reason="天气由 weather Skill Workflow 编排 geolocation + search。")

    if re.search(r"(github|仓库|源码|代码架构|目录结构|repo|repository|Tool 架构|tools 架构|OpenClaw.*Tool|OpenClaw.*源码)", text, re.I):
        return IntentRoute("github_research", "GitHub 项目调研", 780, "skill", force_skill="github_research", rewritten_text=rewritten, reason="GitHub/源码架构类问题走专用 Research Skill。")

    if re.search(r"(调研|深度调研|详细调研|对比|综述|多个来源|可靠来源|架构设计|最新.*框架|有哪些.*框架)", text, re.I):
        return IntentRoute("deep_research", "资料调研", 720, "skill", force_skill="search", rewritten_text=rewritten, reason="研究/对比类任务走 search/deep research。")

    if rewritten != text:
        return IntentRoute("disambiguated_question", "技术介绍", 600, "agent", rewritten_text=rewritten, reason="已做查询消歧。")

    return IntentRoute("general", "日常闲聊", 0, "agent", rewritten_text=rewritten)
