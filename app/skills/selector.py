from __future__ import annotations

import re
from typing import Any, Dict, List

from app.skills.loader import load_skill_definitions, load_workflow_skills
from app.skills.models import SkillSelection


def _contains_any(text: str, words: List[str]) -> bool:
    return any(w and w.lower() in text.lower() for w in words)


def _default_trigger_score(skill_name: str, text: str) -> int:
    patterns = {
        "weather": ["天气", "气温", "温度", "下雨", "降雨", "湿度", "风速", "带伞", "适合出门", "我这里", "当地", "本地"],
        "time": ["几点", "当前时间", "今天日期", "星期几", "现在时间"],
        "healthcheck": ["自检", "健康检查", "启动失败", "检查项目", "诊断", "TTS不说话", "API失败", "报错"],
        "model_deployment": ["能部署什么", "跑什么模型", "本地模型", "llama.cpp", "量化", "Q4", "Q5", "显存", "大模型部署"],
        "search": ["查一下", "搜索", "官网", "最新", "资料", "新闻", "是什么", "怎么实现", "原理", "对比", "调研"],
        "gptsovits": ["GPT-SoVITS", "gpt-sovits", "tts", "参考音频", "ref_audio", "/tts", "语音合成"],
        "session_logs": ["刚才", "上次", "历史", "会话", "之前我们"],
        "blog_writer": ["写一篇博客", "博客", "文章", "Markdown"],
        "project_refactor": ["重构", "项目代码", "优化项目", "工程化", "目录结构"],
        "github_research": ["github", "GitHub", "仓库", "源码", "代码架构", "目录结构", "Tool 架构", "tools 架构", "OpenClaw"],
        "skill_creator": ["skill", "Skill", "创建skill", "创建 skill", "写skill", "写 skill", "安装skill", "安装 skill", "下载skill", "下载 skill", "openclaw", "claude code", "技能"],
        "valorant_vlr": ["vlr", "VLR", "vlr.gg", "无畏契约", "瓦罗兰特", "瓦洛兰特", "VALORANT", "valorant", "VCT", "ACS", "KAST", "ADR"],
    }
    words = patterns.get(skill_name, [])
    return 50 if _contains_any(text, words) else 0


def _tokenize(text: str) -> List[str]:
    text = str(text or "").lower()
    latin = re.findall(r"[a-z0-9_\-.]{2,}", text)
    chinese = re.findall(r"[\u4e00-\u9fff]{2,}", text)
    # keep short Chinese phrases by sliding window to improve description matching
    grams: List[str] = []
    for chunk in chinese:
        if len(chunk) <= 6:
            grams.append(chunk)
        else:
            grams.extend(chunk[i:i+2] for i in range(0, len(chunk)-1))
            grams.extend(chunk[i:i+3] for i in range(0, len(chunk)-2))
    return list(dict.fromkeys(latin + grams))


def _description_score(user_text: str, skill_text: str) -> int:
    if not user_text or not skill_text:
        return 0
    low_user = user_text.lower()
    low_skill = skill_text.lower()
    score = 0
    for tok in _tokenize(low_user):
        if len(tok) >= 2 and tok in low_skill:
            score += 8 if re.search(r"[\u4e00-\u9fff]", tok) else 12
    if low_user in low_skill:
        score += 60
    return min(score, 120)


def select_relevant_skills(user_text: str, config: Dict[str, Any], limit: int = 4, include_workflow: bool = True) -> List[SkillSelection]:
    """Select prompt-style skills by metadata description/body, Claude/OpenClaw style.

    This does not execute workflows. It only decides which SKILL.md files should be
    loaded into the Agent prompt as capability instructions.
    """
    text = str(user_text or "")
    selections: List[SkillSelection] = []
    for skill in load_skill_definitions(config).values():
        score = 0
        reasons: List[str] = []
        if skill.name.lower() in text.lower():
            score += 80
            reasons.append("name matched")
        default_score = _default_trigger_score(skill.name, text)
        if default_score:
            score += default_score
            reasons.append("builtin trigger matched")
        desc_blob = "\n".join([skill.description, skill.body[:2500]])
        desc_score = _description_score(text, desc_blob)
        if desc_score:
            score += desc_score
            reasons.append("description/body matched")
        for trig in skill.workflow.triggers or []:
            try:
                if trig and re.search(str(trig), text, flags=re.I):
                    score += 100
                    reasons.append("workflow trigger matched")
                    break
            except re.error:
                if str(trig) in text:
                    score += 80
                    reasons.append("workflow trigger literal matched")
                    break
        if not include_workflow and skill.workflow.enabled:
            score = max(0, score - 20)
        if score > 0:
            selections.append(SkillSelection(skill=skill, score=score, reason=", ".join(reasons)))
    selections.sort(key=lambda x: x.score, reverse=True)
    return selections[: max(1, int(limit or 1))]


def select_workflow_skills(user_text: str, config: Dict[str, Any], limit: int = 2) -> List[SkillSelection]:
    cfg = (config.get("skills", {}) or {}).get("workflow_engine", {}) or {}
    if cfg.get("enabled") is False:
        return []
    text = str(user_text or "")
    selections: List[SkillSelection] = []
    for skill in load_workflow_skills(config).values():
        workflow = skill.workflow
        if not workflow.auto_execute and not cfg.get("execute_non_auto", False):
            continue
        score = workflow.priority
        trigger_score = 0
        if workflow.triggers:
            for trig in workflow.triggers:
                try:
                    if trig and re.search(str(trig), text, flags=re.I):
                        trigger_score += 100
                except re.error:
                    if str(trig) in text:
                        trigger_score += 80
        else:
            trigger_score += _default_trigger_score(skill.name, text)

        # Workflow 自动执行必须保守：只允许明确 trigger / 内置触发命中后执行。
        # 旧版本用 description/body 做语义兜底，导致“你好，能做什么”、
        # “列出当前安装的 skills”这类泛化问题误触发 model_deployment / weather。
        # 如果确实想让下载来的 workflow 仅靠语义触发，可在配置里显式打开
        # skills.workflow_engine.semantic_fallback=true。
        if trigger_score <= 0 and bool(cfg.get("semantic_fallback", False)):
            trigger_score += _description_score(text, skill.description + "\n" + skill.body[:1200])
        if trigger_score <= 0:
            continue
        selections.append(SkillSelection(skill=skill, score=score + trigger_score, reason="workflow selected"))
    selections.sort(key=lambda x: x.score, reverse=True)
    return selections[: max(1, int(limit or 1))]
