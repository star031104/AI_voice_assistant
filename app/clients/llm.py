from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import requests

from app.config import get_llm_api_key
from app.utils.logging import log_event, log_exception


def build_chat_url(base_url: str) -> str:
    base_url = str(base_url).rstrip("/")
    if base_url.endswith("/chat/completions"):
        return base_url
    return base_url + "/chat/completions"


def _fallback_models(llm_config: Dict[str, Any]) -> List[str]:
    models: List[str] = []
    primary = str(llm_config.get("model") or "").strip()
    if primary:
        models.append(primary)
    for item in llm_config.get("fallback_models", []) or []:
        item = str(item or "").strip()
        if item and item not in models:
            models.append(item)
    return models


def _post_chat(
    *,
    url: str,
    api_key: str,
    model: str,
    messages: List[Dict[str, str]],
    llm_config: Dict[str, Any],
    temperature: Optional[float],
    max_tokens: Optional[int],
    timeout: int,
) -> str:
    payload = {
        "model": model,
        "messages": messages,
        "temperature": llm_config.get("temperature", 0.6) if temperature is None else temperature,
        "max_tokens": llm_config.get("max_tokens", 500) if max_tokens is None else max_tokens,
    }

    # Qwen local/OpenAI-compatible runtimes: explicitly disable thinking mode.
    # Different OpenAI-compatible servers may accept either enable_thinking
    # or chat_template_kwargs.enable_thinking; sending both keeps local and
    # remote deployments configurable.
    if "enable_thinking" in llm_config:
        payload["enable_thinking"] = bool(llm_config.get("enable_thinking"))
    if "chat_template_kwargs" in llm_config:
        payload["chat_template_kwargs"] = llm_config.get("chat_template_kwargs") or {}

    extra_body = llm_config.get("extra_body") or {}
    if isinstance(extra_body, dict):
        payload.update(extra_body)
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    response = requests.post(url, headers=headers, json=payload, timeout=timeout)
    if response.status_code != 200:
        raise RuntimeError(f"LLM调用失败：{response.status_code} {response.text}")
    data = response.json()
    return data["choices"][0]["message"]["content"]


def chat_with_llm(
    messages: List[Dict[str, str]],
    llm_config: Dict[str, Any],
    temperature: Optional[float] = None,
    max_tokens: Optional[int] = None,
    timeout: Optional[int] = None,
) -> str:
    """OpenAI-compatible chat call with graceful degradation.

    降级策略：
    1. 每个模型按 request_retries 自动重试。
    2. 主模型失败后，按 llm.fallback_models 依次切备用模型。
    3. 全部失败后抛出包含清晰原因的 RuntimeError，由上层生成友好回复。
    """
    api_key = get_llm_api_key(llm_config)
    url = build_chat_url(llm_config.get("base_url", ""))
    timeout = int(timeout or llm_config.get("request_timeout", 120))
    retries = int(llm_config.get("request_retries", 1))
    retry_delay = float(llm_config.get("retry_delay_seconds", 0.6))
    models = _fallback_models(llm_config)
    if not models:
        raise RuntimeError("LLM配置错误：缺少 llm.model。")

    last_error = ""
    start = time.perf_counter()
    for model_idx, model in enumerate(models):
        for attempt in range(retries + 1):
            try:
                call_start = time.perf_counter()
                content = _post_chat(
                    url=url,
                    api_key=api_key,
                    model=model,
                    messages=messages,
                    llm_config=llm_config,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout=timeout,
                )
                log_event(
                    "agent",
                    "llm_call_finished",
                    {
                        "model": model,
                        "fallback_model": model_idx > 0,
                        "attempt": attempt + 1,
                        "elapsed_ms": round((time.perf_counter() - call_start) * 1000, 2),
                        "total_elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
                        "chars": len(content),
                    },
                )
                return content
            except (requests.Timeout, requests.ConnectionError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                log_exception(
                    "agent",
                    "llm_retryable_failed",
                    exc,
                    extra={"model": model, "attempt": attempt + 1, "fallback_model": model_idx > 0},
                )
            except Exception as exc:
                last_error = str(exc)
                log_exception(
                    "agent",
                    "llm_call_failed",
                    exc,
                    extra={"model": model, "attempt": attempt + 1, "fallback_model": model_idx > 0},
                )
                # 4xx/JSON结构类错误通常重试无意义，直接尝试备用模型。
                break
            if attempt < retries and retry_delay > 0:
                time.sleep(retry_delay)
        if model_idx < len(models) - 1:
            log_event("agent", "llm_switch_fallback_model", {"from": model, "to": models[model_idx + 1], "last_error": last_error})

    raise RuntimeError(f"LLM调用失败，主模型和备用模型均不可用：{last_error or '未知错误'}")
