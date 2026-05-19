from __future__ import annotations

import json
from typing import Any, Dict, List, Tuple

from app.agent.observation import observe_tool_result
from app.agent.reflection import reflect_on_tool_result


def run_reflection_phase(
    *,
    user_text: str,
    tool_name: str,
    result: Dict[str, Any],
    llm_config: Dict[str, Any],
    config: Dict[str, Any],
    recent_context: List[Dict[str, str]] | None = None,
    retry_counter: Dict[str, int] | None = None,
    max_retries: int = 1,
    args: Dict[str, Any] | None = None,
) -> Tuple[Any, Any, bool, str]:
    """Observe + reflect after a tool call.

    This is a dedicated phase so the round runner does not have to know all
    observation/reflection details. It returns observation, reflection,
    whether retry is still allowed, and the retry key.
    """
    obs = observe_tool_result(tool_name, result, user_text=user_text)
    reflection = reflect_on_tool_result(
        user_text=user_text,
        tool_name=tool_name,
        result=result,
        observation=obs,
        llm_config=llm_config,
        config=config,
        recent_context=recent_context or [],
    )
    key = f"{tool_name}:{json.dumps(args or {}, ensure_ascii=False, sort_keys=True)}"
    retry_counter = retry_counter if retry_counter is not None else {}
    retry_counter[key] = retry_counter.get(key, 0) + 1
    can_retry = (getattr(obs, "retryable", False) or getattr(reflection, "should_retry", False)) and retry_counter[key] <= max_retries
    return obs, reflection, can_retry, key
