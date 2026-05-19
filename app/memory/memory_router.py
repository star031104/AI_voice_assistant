from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict


CONTACT_PATTERNS = [
    ("qq", re.compile(r"\bQQ\b|QQ号", re.I)),
    ("wechat", re.compile(r"微信|WeChat", re.I)),
    ("phone", re.compile(r"手机号|手机|电话|联系电话|\b1[3-9]\d{9}\b", re.I)),
    ("email", re.compile(r"邮箱|email|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", re.I)),
]

PRIVATE_PATTERNS = [
    re.compile(r"常住地|住址|住在|居住地|地址", re.I),
    re.compile(r"QQ|微信|手机号|手机|电话|邮箱|联系方式", re.I),
    re.compile(r"身份证|银行卡|密码|token|api[_-]?key|secret", re.I),
]

PROJECT_PATTERNS = [
    re.compile(r"项目|代码|仓库|部署|博客|论文|毕业设计|任务|TODO|技术文档|工作区|workspace", re.I),
]

PREFERENCE_PATTERNS = [
    re.compile(r"我喜欢|我不喜欢|偏好|习惯|默认|以后回答|语气|回复风格|从现在开始", re.I),
]

DELETE_MEMORY_PATTERNS = [
    re.compile(r"忘记|删除.*记忆|不要再记住|别再记|清除.*记忆|移除.*记忆|取消记住|把.*忘了", re.I),
    re.compile(r"forget|delete.*memory", re.I),
]

REVEAL_SENSITIVE_PATTERNS = [
    re.compile(r"我的.*(QQ|微信|手机号|手机|电话|邮箱|联系方式|常住地|住址)", re.I),
    re.compile(r"我.*(QQ|微信|手机号|手机|电话|邮箱|联系方式|常住地|住址).*(是多少|是什么|在哪|哪里)", re.I),
    re.compile(r"你记得.*(QQ|微信|手机号|手机|电话|邮箱|联系方式|常住地|住址)", re.I),
]


@dataclass
class MemoryRoute:
    should_save: bool
    target: str = "memory"      # memory | workspace | session | cache | none
    category: str = "general"
    sensitive: bool = False
    source: str = "user_explicit"
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "should_save": self.should_save,
            "target": self.target,
            "category": self.category,
            "sensitive": self.sensitive,
            "source": self.source,
            "reason": self.reason,
        }


def is_delete_memory_intent(text: str) -> bool:
    text = str(text or "")
    return any(p.search(text) for p in DELETE_MEMORY_PATTERNS)


def is_sensitive_text(text: str) -> bool:
    text = str(text or "")
    return any(p.search(text) for p in PRIVATE_PATTERNS)


def should_reveal_sensitive(query: str) -> bool:
    query = str(query or "")
    return any(p.search(query) for p in REVEAL_SENSITIVE_PATTERNS)


def memory_category(text: str, mtype: str = "", topic: str = "") -> str:
    joined = " ".join([str(text or ""), str(mtype or ""), str(topic or "")])
    for name, pat in CONTACT_PATTERNS:
        if pat.search(joined):
            return "contact"
    if re.search(r"常住地|居住地|住址|地址|住在", joined, re.I):
        return "location"
    if re.search(r"电脑|显卡|CPU|GPU|笔记本|设备|配置", joined, re.I):
        return "device"
    if any(p.search(joined) for p in PREFERENCE_PATTERNS):
        return "preference"
    if any(p.search(joined) for p in PROJECT_PATTERNS):
        return "project"
    return "general"


def route_memory_item(item: Dict[str, Any], user_text: str = "") -> MemoryRoute:
    """判断一条信息应该进入 memory / workspace / session / cache。

    分层规则：
    - 用户个人信息、偏好、联系方式、设备配置：memory.json
    - 项目设定、长期任务、技术文档：workspace，但需要用户明确要求写入工作区
    - 临时对话上下文：session
    - 搜索网页内容：cache / RAG evidence，不进长期记忆
    """
    content = str(item.get("content") or "")
    # 删除/忘记类内容不是要保存的事实。无论记忆抽取器是否误判 should_remember，都直接拒绝保存。
    if is_delete_memory_intent(user_text) or is_delete_memory_intent(content):
        return MemoryRoute(False, "none", "delete_request", False, "user_explicit", "用户正在删除/忘记记忆，不保存删除请求本身")

    mtype = str(item.get("type") or "")
    topic = str(item.get("topic") or "")
    item_text = " ".join([content, mtype, topic, str(item.get("object") or "")])
    full_text = " ".join([user_text or "", item_text])
    category = memory_category(item_text, mtype, topic)
    sensitive = is_sensitive_text(item_text) or is_sensitive_text(full_text) or category in {"contact", "location"}

    if sensitive or category in {"contact", "location", "device", "preference"}:
        return MemoryRoute(True, "memory", category, sensitive, "user_explicit", "用户个人信息/偏好/联系方式只保存到 memory.json")

    if category == "project":
        # 只有用户明确说写入工作区/项目文档/任务清单，才建议 workspace；否则仍保存 memory，避免误写文件。
        if re.search(r"写入工作区|记录到工作区|保存到工作区|写进PROJECT|写进TASKS|任务清单|项目文档", user_text or "", re.I):
            return MemoryRoute(True, "workspace", category, False, "user_explicit", "用户明确要求写入工作区")
        return MemoryRoute(True, "memory", category, False, "user_explicit", "项目相关信息默认保存到 memory，避免误写 workspace")

    if item.get("should_remember"):
        return MemoryRoute(True, "memory", category, sensitive, "user_explicit", "记忆抽取器标记 should_remember")

    return MemoryRoute(False, "none", category, sensitive, "unknown", "没有长期保存价值")


def mask_sensitive_text(text: str) -> str:
    text = str(text or "")
    # QQ
    text = re.sub(r"(QQ(?:是|号是|：|:)?\s*)([0-9]{5,12})", lambda m: m.group(1) + _mask_keep_edges(m.group(2)), text, flags=re.I)
    # 微信
    text = re.sub(r"(微信(?:是|号是|：|:)?\s*)([A-Za-z0-9_\-]{5,30})", lambda m: m.group(1) + _mask_keep_edges(m.group(2)), text, flags=re.I)
    # 手机号
    text = re.sub(r"\b(1[3-9]\d{9})\b", lambda m: _mask_keep_edges(m.group(1), 3, 2), text)
    # 邮箱
    text = re.sub(r"([A-Za-z0-9._%+-]{2})[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", r"\1***\2", text)
    return text


def _mask_keep_edges(value: str, left: int = 2, right: int = 2) -> str:
    value = str(value or "")
    if len(value) <= left + right:
        return "*" * len(value)
    return value[:left] + "*" * max(3, len(value) - left - right) + value[-right:]
