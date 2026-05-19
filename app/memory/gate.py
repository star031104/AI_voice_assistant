from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Any


@dataclass
class MemoryGateResult:
    should_run: bool
    reason: str
    confidence: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {"should_run": self.should_run, "reason": self.reason, "confidence": self.confidence}


TRIVIAL_PATTERNS = [
    r"^哈+$", r"^哈哈+", r"^哦+$", r"^嗯+$", r"^好+$", r"^谢谢$", r"^谢啦$",
    r"^你好[啊呀]?$", r"^嗨$", r"^在吗$", r"^晚安$", r"^早上好$",
]

DELETE_MEMORY_PATTERNS = [
    r"忘记", r"删除.*记忆", r"不要再记住", r"别再记", r"清除.*记忆",
    r"移除.*记忆", r"取消记住", r"把.*忘了", r"forget", r"delete.*memory",
]

EXPLICIT_MEMORY_PATTERNS = [
    r"记住", r"记一下", r"帮我记", r"保存", r"记录", r"以后", r"从现在开始", r"我的偏好", r"我喜欢", r"我不喜欢",
    r"常住地", r"QQ", r"微信", r"手机号", r"联系方式", r"邮箱", r"我的电脑", r"我的项目", r"我的博客",
]


QUERY_MEMORY_PATTERNS = [
    r"我的.*是多少", r"我的.*是什么", r"我.*喜欢什么", r"你还记得.*吗",
    r"告诉我.*(微信|QQ|手机号|邮箱|偏好|常住地|地址|电脑配置)",
    r"(微信|QQ|手机号|邮箱|常住地|地址|偏好).*是多少",
]

LONG_TERM_PATTERNS = [
    r"我喜欢", r"我不喜欢", r"我常用", r"我正在", r"我打算", r"我习惯", r"我希望你", r"以后回答", r"默认", r"从今以后",
    r"设备", r"电脑", r"显卡", r"模型", r"项目", r"论文", r"博客", r"工作流", r"常住", r"联系方式",
]


def should_run_memory_classifier(user_text: str, reply: str = "", memory_should_update: bool = False, runtime_config: Dict[str, Any] | None = None) -> MemoryGateResult:
    runtime_config = runtime_config or {}
    if not runtime_config.get("enable_memory", True):
        return MemoryGateResult(False, "runtime.enable_memory=false", 1.0)

    mode = runtime_config.get("memory_update_mode", "agent_gate")
    if mode == "always":
        return MemoryGateResult(True, "配置为 always", 1.0)
    if mode == "off":
        return MemoryGateResult(False, "配置为 off", 1.0)

    text = str(user_text or "").strip()
    if not text:
        return MemoryGateResult(False, "空输入", 1.0)

    # 删除/忘记类指令绝不能再进入记忆抽取，否则会把“用户要求忘记X”保存成新记忆。
    if any(re.search(p, text, re.I) for p in DELETE_MEMORY_PATTERNS):
        return MemoryGateResult(False, "用户正在删除/忘记记忆，禁止抽取新记忆", 1.0)

    # 询问已保存的信息不是“新增记忆”。否则会把助手回答再次写回长期记忆，
    # 甚至导致用户删除后又被 session/reply 重新抽取保存。
    if any(re.search(p, text, re.I) for p in QUERY_MEMORY_PATTERNS) and not any(re.search(p, text, re.I) for p in [r"记住", r"保存", r"记录", r"更新", r"修改", r"改成", r"改为"]):
        return MemoryGateResult(False, "用户在查询记忆，不抽取新记忆", 0.95)

    if memory_should_update:
        return MemoryGateResult(True, "Agent final 标记 memory_should_update", 0.95)

    if any(re.search(p, text, re.I) for p in EXPLICIT_MEMORY_PATTERNS):
        return MemoryGateResult(True, "用户显式表达记忆/长期信息", 0.92)

    if len(text) <= 8 and any(re.search(p, text, re.I) for p in TRIVIAL_PATTERNS):
        return MemoryGateResult(False, "低价值短闲聊，跳过记忆抽取", 0.9)

    if any(re.search(p, text, re.I) for p in LONG_TERM_PATTERNS):
        return MemoryGateResult(True, "检测到长期偏好/项目/设备/联系方式等信息", 0.75)

    return MemoryGateResult(False, "未检测到长期记忆价值", 0.65)
