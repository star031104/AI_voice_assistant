from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

import requests

from app.screen.capture import image_to_data_url
from app.utils.logging import log_event, log_exception


def _vlm_cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    return ((config.get("screen", {}) or {}).get("vlm", {}) or {})


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts: List[str] = []
        for item in value:
            if isinstance(item, dict):
                if item.get("type") == "text" and item.get("text") is not None:
                    parts.append(str(item.get("text")))
                elif item.get("text") is not None:
                    parts.append(str(item.get("text")))
                elif item.get("content") is not None:
                    parts.append(_as_text(item.get("content")))
                else:
                    parts.append(str(item))
            else:
                parts.append(str(item))
        return "".join(parts)
    if isinstance(value, dict):
        for key in ("text", "content", "message", "response", "answer", "summary", "result"):
            if key in value:
                return _as_text(value.get(key))
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _extract_response_text(data: Any) -> str:
    if not isinstance(data, dict):
        return _as_text(data).strip()
    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0] or {}
        if isinstance(first, dict):
            msg = first.get("message")
            if isinstance(msg, dict):
                text = _as_text(msg.get("content"))
                if text.strip():
                    return text.strip()
            for key in ("text", "content", "delta"):
                text = _as_text(first.get(key))
                if text.strip():
                    return text.strip()
    for key in ("content", "response", "answer", "summary", "result", "text"):
        text = _as_text(data.get(key))
        if text.strip():
            return text.strip()
    return ""


def _clean_model_text(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    raw = re.sub(r"<think>[\s\S]*?</think>", "", raw, flags=re.I).strip()
    raw = re.sub(r"^```(?:json|markdown|text)?\s*", "", raw, flags=re.I).strip()
    raw = re.sub(r"\s*```$", "", raw).strip()
    # Some local models return JSON with answer-like fields even when asked not to.
    if raw.startswith("{") and raw.endswith("}"):
        try:
            obj = json.loads(raw)
            for key in ("answer", "summary", "response", "result", "content", "text"):
                val = obj.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
        except Exception:
            pass
    return raw


def _payload_variants(model: str, system_prompt: str, user_prompt: str, image_data_url: str, *, detail: str, temperature: float, max_tokens: int, formats: Iterable[str]) -> List[Dict[str, Any]]:
    payloads: List[Dict[str, Any]] = []
    for fmt in formats:
        fmt = str(fmt or "openai_image_url").strip().lower()
        if fmt == "openai_image_url_string":
            image_part: Any = {"type": "image_url", "image_url": image_data_url}
        elif fmt == "openai_image_url_no_detail":
            image_part = {"type": "image_url", "image_url": {"url": image_data_url}}
        elif fmt in {"input_image", "responses_style"}:
            image_part = {"type": "input_image", "image_url": image_data_url}
        else:
            image_part = {"type": "image_url", "image_url": {"url": image_data_url, "detail": detail}}
        payloads.append(
            {
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": [{"type": "text", "text": user_prompt}, image_part]},
                ],
                "temperature": temperature,
                "max_tokens": max_tokens,
                "stream": False,
            }
        )
    return payloads


def _base64_only(image_path: str | Path) -> str:
    return base64.b64encode(Path(image_path).read_bytes()).decode("ascii")


def _candidate_urls(url: str, base_url: str) -> List[str]:
    urls: List[str] = []
    if url:
        urls.append(url)
    if base_url:
        urls.append(base_url.rstrip("/") + "/chat/completions")
        if base_url.rstrip("/").endswith("/v1"):
            urls.append(base_url.rstrip("/")[:-3] + "/v1/chat/completions")
            urls.append(base_url.rstrip("/")[:-3] + "/chat/completions")
            urls.append(base_url.rstrip("/")[:-3] + "/completion")
        else:
            urls.append(base_url.rstrip("/") + "/v1/chat/completions")
            urls.append(base_url.rstrip("/") + "/completion")
    out = []
    for item in urls:
        if item and item not in out:
            out.append(item)
    return out


def _legacy_llamacpp_payload(prompt: str, image_b64: str, *, temperature: float, max_tokens: int) -> Dict[str, Any]:
    return {
        "prompt": prompt,
        "temperature": temperature,
        "n_predict": max_tokens,
        "image_data": [{"data": image_b64, "id": 0}],
        "stream": False,
    }


def call_vision_model(config: Dict[str, Any], image_path: str | Path, prompt: str) -> Dict[str, Any]:
    cfg = _vlm_cfg(config)
    if not cfg.get("enabled", False):
        return {"ok": False, "error": "screen.vlm.enabled=false，视觉模型未启用。"}

    base_url = str(cfg.get("base_url") or "").rstrip("/")
    configured_url = str(cfg.get("url") or (f"{base_url}/chat/completions" if base_url else "")).strip()
    urls = _candidate_urls(configured_url, base_url)
    if not urls:
        return {"ok": False, "error": "缺少视觉模型接口地址，请配置 screen.vlm.url 或 screen.vlm.base_url。"}

    primary_model = str(cfg.get("model") or "").strip() or "local-vlm"
    fallback_models = [str(x).strip() for x in (cfg.get("fallback_models") or []) if str(x).strip()]
    models: List[str] = [primary_model]
    for item in fallback_models:
        if item not in models:
            models.append(item)

    timeout = int(cfg.get("request_timeout", 120) or 120)
    max_tokens = int(cfg.get("max_tokens", 900) or 900)
    temperature = float(cfg.get("temperature", 0.2) or 0.2)
    detail = str(cfg.get("detail", "auto") or "auto")

    api_key = str(cfg.get("api_key", "") or "").strip()
    env_name = str(cfg.get("api_key_env", "VISION_API_KEY") or "VISION_API_KEY")
    if not api_key and env_name:
        api_key = os.getenv(env_name, "").strip()
    allow_no_key = bool(cfg.get("allow_no_api_key", False))
    if not api_key and not allow_no_key:
        return {"ok": False, "error": f"缺少视觉模型 API Key，请设置环境变量 {env_name}，或在配置中填写 screen.vlm.api_key。"}

    user_prompt = prompt.strip() or "请分析这张屏幕截图，说明用户正在做什么，并给出有用建议。"
    system_prompt = str(cfg.get("system_prompt") or "").strip() or (
        "你是通用屏幕理解助手。只分析当前可见截图，不猜测不可见内容；"
        "涉及聊天、输入框或沟通内容时只提供建议，不要声称已经替用户发送、点击或执行操作；"
        "如果用户要求读取文字，请直接根据截图中的可见文字转写。"
    )
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    image_data_url = image_to_data_url(image_path)
    image_b64 = image_data_url.split(",", 1)[1] if "," in image_data_url else _base64_only(image_path)
    configured_format = str(cfg.get("payload_format", "auto") or "auto").strip().lower()
    if configured_format == "auto":
        formats = ["openai_image_url", "openai_image_url_no_detail", "openai_image_url_string", "input_image"]
    else:
        formats = [configured_format]

    errors: List[str] = []
    log_event("screen", "vlm_call_started", {"models": models, "urls": urls, "image_path": str(image_path), "prompt_preview": user_prompt[:180]}, config)
    for model_idx, model in enumerate(models):
        payloads = _payload_variants(model, system_prompt, user_prompt, image_data_url, detail=detail, temperature=temperature, max_tokens=max_tokens, formats=formats)
        for endpoint in urls:
            is_legacy_completion = endpoint.rstrip("/").endswith("/completion") and not endpoint.rstrip("/").endswith("/chat/completions")
            endpoint_payloads = []
            if is_legacy_completion:
                endpoint_payloads = [_legacy_llamacpp_payload(system_prompt + "\n\n" + user_prompt, image_b64, temperature=temperature, max_tokens=max_tokens)]
            else:
                endpoint_payloads = payloads
            for payload_idx, payload in enumerate(endpoint_payloads):
                try:
                    resp = requests.post(endpoint, headers=headers, json=payload, timeout=timeout)
                    if resp.status_code >= 400:
                        errors.append(f"{model}@{endpoint}/payload{payload_idx}: HTTP {resp.status_code}: {resp.text[:500]}")
                        log_event("screen", "vlm_payload_failed", {"model": model, "endpoint": endpoint, "payload_idx": payload_idx, "status": resp.status_code, "body_preview": resp.text[:240]}, config)
                        continue
                    try:
                        data = resp.json()
                    except Exception as exc:
                        errors.append(f"{model}@{endpoint}/payload{payload_idx}: 响应不是 JSON：{exc}; body={resp.text[:300]}")
                        continue
                    content = _clean_model_text(_extract_response_text(data))
                    if not content:
                        errors.append(f"{model}@{endpoint}/payload{payload_idx}: 视觉模型没有返回有效文本。raw={str(data)[:500]}")
                        log_event("screen", "vlm_empty_text", {"model": model, "endpoint": endpoint, "payload_idx": payload_idx, "raw_preview": str(data)[:300]}, config)
                        continue
                    log_event("screen", "vlm_call_finished", {"model": model, "endpoint": endpoint, "payload_idx": payload_idx, "chars": len(content)}, config)
                    return {
                        "ok": True,
                        "model": model,
                        "primary_model": primary_model,
                        "fallback_model": model_idx > 0,
                        "endpoint": endpoint,
                        "payload_format_index": payload_idx,
                        "provider": cfg.get("provider") or "openai_compatible",
                        "answer": content,
                        "raw_usage": data.get("usage") if isinstance(data, dict) else None,
                    }
                except Exception as exc:
                    errors.append(f"{model}@{endpoint}/payload{payload_idx}: {exc}")
                    log_exception("screen", "vlm_request_exception", exc, config=config, extra={"model": model, "endpoint": endpoint, "payload_idx": payload_idx})
                    continue
    error_msg = "视觉模型调用失败：" + "；".join(errors[-8:])
    log_event("screen", "vlm_call_failed", {"error": error_msg[:1200]}, config)
    return {"ok": False, "error": error_msg}


def call_siliconflow_vlm(config: Dict[str, Any], image_path: str | Path, prompt: str) -> Dict[str, Any]:
    return call_vision_model(config, image_path, prompt)


def read_visible_text_with_vlm(config: Dict[str, Any], image_path: str | Path, *, user_text: str = "") -> Dict[str, Any]:
    prompt = f"""请直接读取这张当前屏幕截图中的可见文字。\n\n用户请求：{user_text or '读取当前屏幕文字'}\n\n要求：\n1. 尽量按屏幕布局和阅读顺序转写能看清的文字。\n2. 不需要额外解释画面，也不要补充截图中不存在的内容。\n3. 看不清的地方用“[看不清]”标注。\n4. 如果文字很多，优先保留与用户请求最相关的部分。"""
    return call_vision_model(config, image_path, prompt)
