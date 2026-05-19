from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List
import json

from app.clients.llm import chat_with_llm
from app.rag.answer_extractor import extract_answer_candidates
from app.search.policy import infer_answer_type


def fallback_answer_from_evidence(
    user_question: str,
    evidence_text: str,
    *,
    evidence: List[Dict[str, Any]] | None = None,
    evidence_judge: Dict[str, Any] | None = None,
    error: str | None = None,
) -> str:
    """Deterministic fallback when the local LLM times out during synthesis.

    This keeps a successful search from being reported as a total failure.  It
    does not invent facts; it only surfaces extracted candidates and short
    evidence snippets for the user to judge.
    """
    answer_type = infer_answer_type(user_question)
    evidence = list(evidence or [])
    judge = evidence_judge or {}
    candidates = list(judge.get("answer_candidates") or [])
    if not candidates and evidence:
        try:
            candidates = list(extract_answer_candidates(user_question, evidence, answer_type=answer_type).get("candidates") or [])
        except Exception:
            candidates = []

    lines: List[str] = []
    if candidates:
        top = candidates[:3]
        rendered = []
        for c in top:
            value = str(c.get("value") or "").strip()
            srcs = ", ".join([str(x) for x in (c.get("sources") or [])[:3] if x])
            if value:
                rendered.append(value + (f"（{srcs}）" if srcs else ""))
        if rendered:
            lines.append("本地总结模型超时，但检索链路已经找到候选答案：" + "；".join(rendered) + "。")
    if not lines:
        lines.append("本地总结模型超时，但搜索链路已经返回了相关证据。")

    snippets = []
    for e in evidence[:3]:
        sid = str(e.get("source_id") or "").strip()
        title = str(e.get("title") or "").strip()
        chunk = str(e.get("chunk") or e.get("snippet") or "").strip().replace("\n", " ")
        if len(chunk) > 180:
            chunk = chunk[:180] + "…"
        part = ""
        if sid:
            part += f"{sid} "
        if title:
            part += title
        if chunk:
            part += f"：{chunk}" if part else chunk
        if part:
            snippets.append(part)
    if snippets:
        lines.append("可用证据片段：" + " | ".join(snippets))
    if error:
        lines.append("生成阶段错误：" + str(error)[:160])
    return "\n".join(lines).strip()


def ground_answer_from_evidence(
    user_question: str,
    evidence_text: str,
    llm_config: Dict[str, Any],
    *,
    evidence: List[Dict[str, Any]] | None = None,
    evidence_judge: Dict[str, Any] | None = None,
) -> str:
    answer_type = infer_answer_type(user_question)
    candidates = extract_answer_candidates(user_question, evidence or [], answer_type=answer_type) if evidence is not None else {"answer_type": answer_type, "candidates": []}
    current_date = datetime.now().strftime("%Y-%m-%d")
    system_prompt = """
你是联网搜索结果的最终证据综合器。你只能根据给定证据回答，不能使用模型记忆补事实。

工作方式：
1. 先理解用户问题需要的答案形态：实体、日期、数值、是/否、步骤、列表、对比、定义或总结。
2. 从证据和候选答案中找出最直接支持的结论。
3. 如果证据包含发布时间、事件时间、版本时间，要结合“当前日期”避免把已经结束/已经更新的信息误说成尚未发生。
4. 如果证据只支持部分答案，只回答已支持部分。
5. 如果证据冲突，说明冲突并给出更可信来源的倾向，不要强行确定。
6. 保留来源编号，例如 [S1]、[S2]。不要输出 URL 全文，来源编号即可。
7. 不要输出搜索摘要列表，不要输出内部评分，不要输出调试信息。

只输出 JSON：
{
  "answer": "直接、自然、简洁的中文回答，含来源编号",
  "confidence": "high/medium/low",
  "supported_points": ["证据支持的要点"],
  "missing_info": ["证据缺失或不确定处"],
  "sources": ["S1", "S2"]
}
""".strip()
    payload = {
        "current_date": current_date,
        "user_question": user_question,
        "answer_type": answer_type,
        "candidate_answers": candidates,
        "evidence_judge": evidence_judge or {},
        "evidence": evidence_text,
    }
    user_prompt = json.dumps(payload, ensure_ascii=False, indent=2)
    return chat_with_llm(
        messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
        llm_config=llm_config,
        temperature=0.0,
        max_tokens=1000,
    ).strip()
