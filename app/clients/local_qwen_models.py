from __future__ import annotations

"""Local Qwen3 embedding / reranker backends.

These helpers are intentionally lazy-loaded. Importing the application should not
load 4B models into memory; the model is loaded only when the first RAG request
needs dense retrieval or reranking.
"""

import os
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

import numpy as np

from app.config import resolve_path
from app.utils.logging import log_event


def _first_existing_path(values: Sequence[str | None]) -> str:
    for value in values:
        if not value:
            continue
        text = os.path.expandvars(str(value)).strip()
        if not text:
            continue
        # Windows absolute paths such as E:\LLM\models\... must be preserved on Windows.
        path = Path(text)
        candidates = [path]
        if not path.is_absolute() and not (len(text) >= 2 and text[1] == ":"):
            candidates.append(resolve_path(text))
        for candidate in candidates:
            if candidate.exists():
                return str(candidate)
        # When no local directory exists, return the model id as a last resort.
        # This keeps the code compatible with users who intentionally allow
        # transformers to resolve from the local HF cache by model id.
        return text
    return ""


def _cfg_path(config: Dict[str, Any], env_key: str) -> str:
    return _first_existing_path([
        os.getenv(env_key),
        config.get("model_path"),
        config.get("path"),
        config.get("model"),
    ])


def _dtype_from_config(torch_module: Any, dtype_name: str) -> Any:
    name = str(dtype_name or "auto").lower().strip()
    if name in {"auto", ""}:
        return "auto"
    if name in {"float16", "fp16", "half"}:
        return torch_module.float16
    if name in {"bfloat16", "bf16"}:
        return torch_module.bfloat16
    if name in {"float32", "fp32"}:
        return torch_module.float32
    return "auto"


def _select_device(torch_module: Any, device: str) -> str:
    requested = str(device or "auto").lower().strip()
    if requested in {"cuda", "gpu"}:
        return "cuda" if torch_module.cuda.is_available() else "cpu"
    if requested == "cpu":
        return "cpu"
    if requested == "mps":
        return "mps" if getattr(torch_module.backends, "mps", None) and torch_module.backends.mps.is_available() else "cpu"
    return "cuda" if torch_module.cuda.is_available() else "cpu"


def _last_token_pool(last_hidden_states: Any, attention_mask: Any) -> Any:
    # Qwen embedding examples use last-token pooling. This supports both left and
    # right padding and works for batched inference.
    import torch

    left_padding = bool((attention_mask[:, -1].sum() == attention_mask.shape[0]).item())
    if left_padding:
        return last_hidden_states[:, -1]
    sequence_lengths = attention_mask.sum(dim=1) - 1
    batch_size = last_hidden_states.shape[0]
    return last_hidden_states[torch.arange(batch_size, device=last_hidden_states.device), sequence_lengths]


class LocalQwenEmbeddingBackend:
    def __init__(self, config: Dict[str, Any]) -> None:
        self.config = dict(config or {})
        self.model_path = _cfg_path(self.config, "QWEN3_EMBEDDING_MODEL_PATH")
        self.tokenizer = None
        self.model = None
        self.device = "cpu"
        self.lock = threading.RLock()

    def load(self) -> None:
        with self.lock:
            if self.model is not None and self.tokenizer is not None:
                return
            if not self.model_path:
                raise RuntimeError("本地 Embedding 模型路径为空。请设置 rag.embedding.model_path 或环境变量 QWEN3_EMBEDDING_MODEL_PATH。")
            try:
                import torch
                import torch.nn.functional as F  # noqa: F401
                from transformers import AutoModel, AutoTokenizer
            except Exception as exc:
                raise RuntimeError("本地 Qwen3-Embedding 需要安装 transformers/torch/accelerate。请执行 pip install -r requirements.txt。") from exc

            trust_remote_code = bool(self.config.get("trust_remote_code", True))
            local_files_only = bool(self.config.get("local_files_only", True))
            self.device = _select_device(torch, str(self.config.get("device", "auto")))
            torch_dtype = _dtype_from_config(torch, str(self.config.get("torch_dtype", "auto")))
            kwargs: Dict[str, Any] = {"trust_remote_code": trust_remote_code}
            if torch_dtype != "auto":
                kwargs["torch_dtype"] = torch_dtype
            elif self.device == "cuda":
                kwargs["torch_dtype"] = torch.float16
            if bool(self.config.get("low_cpu_mem_usage", True)):
                kwargs["low_cpu_mem_usage"] = True

            self.tokenizer = AutoTokenizer.from_pretrained(self.model_path, trust_remote_code=trust_remote_code, local_files_only=local_files_only)
            self.model = AutoModel.from_pretrained(self.model_path, local_files_only=local_files_only, **kwargs)
            self.model.to(self.device)
            self.model.eval()
            log_event("rag", "local_embedding_loaded", {"model_path": self.model_path, "device": self.device}, None)

    @staticmethod
    def _format_query(text: str, instruction: str) -> str:
        instruction = str(instruction or "").strip()
        if not instruction:
            return str(text or "")
        return f"Instruct: {instruction}\nQuery: {text}"

    def encode(self, texts: Iterable[str], *, is_query: bool = False) -> List[List[float]]:
        texts = [str(t or "").strip() for t in texts]
        texts = [t for t in texts if t]
        if not texts:
            return []
        self.load()
        assert self.model is not None and self.tokenizer is not None

        import torch
        import torch.nn.functional as F

        max_chars = int(self.config.get("max_chars_per_text", 1200))
        batch_size = max(1, int(self.config.get("batch_size", 4)))
        max_length = max(128, int(self.config.get("max_length", 4096)))
        instruction = str(self.config.get("query_instruction") or "Given a web search query, retrieve relevant passages that answer the query.")

        prepared = []
        for t in texts:
            clipped = t[:max_chars]
            prepared.append(self._format_query(clipped, instruction) if is_query else clipped)

        vectors: List[List[float]] = []
        with torch.inference_mode():
            for i in range(0, len(prepared), batch_size):
                batch = prepared[i:i + batch_size]
                encoded = self.tokenizer(
                    batch,
                    padding=True,
                    truncation=True,
                    max_length=max_length,
                    return_tensors="pt",
                )
                encoded = {k: v.to(self.device) for k, v in encoded.items()}
                outputs = self.model(**encoded)
                pooled = _last_token_pool(outputs.last_hidden_state, encoded["attention_mask"])
                pooled = F.normalize(pooled, p=2, dim=1)
                vectors.extend(pooled.detach().float().cpu().numpy().tolist())
        return vectors


class LocalQwenRerankerBackend:
    def __init__(self, config: Dict[str, Any]) -> None:
        self.config = dict(config or {})
        self.model_path = _cfg_path(self.config, "QWEN3_RERANKER_MODEL_PATH")
        self.tokenizer = None
        self.model = None
        self.device = "cpu"
        self.true_token_id: int | None = None
        self.false_token_id: int | None = None
        self.lock = threading.RLock()

    def load(self) -> None:
        with self.lock:
            if self.model is not None and self.tokenizer is not None:
                return
            if not self.model_path:
                raise RuntimeError("本地 Reranker 模型路径为空。请设置 rag.rerank.model_path 或环境变量 QWEN3_RERANKER_MODEL_PATH。")
            try:
                import torch
                from transformers import AutoModelForCausalLM, AutoTokenizer
            except Exception as exc:
                raise RuntimeError("本地 Qwen3-Reranker 需要安装 transformers/torch/accelerate。请执行 pip install -r requirements.txt。") from exc

            trust_remote_code = bool(self.config.get("trust_remote_code", True))
            local_files_only = bool(self.config.get("local_files_only", True))
            self.device = _select_device(torch, str(self.config.get("device", "auto")))
            torch_dtype = _dtype_from_config(torch, str(self.config.get("torch_dtype", "auto")))
            kwargs: Dict[str, Any] = {"trust_remote_code": trust_remote_code}
            if torch_dtype != "auto":
                kwargs["torch_dtype"] = torch_dtype
            elif self.device == "cuda":
                kwargs["torch_dtype"] = torch.float16
            if bool(self.config.get("low_cpu_mem_usage", True)):
                kwargs["low_cpu_mem_usage"] = True

            self.tokenizer = AutoTokenizer.from_pretrained(self.model_path, trust_remote_code=trust_remote_code, padding_side="left", local_files_only=local_files_only)
            if self.tokenizer.pad_token is None:
                self.tokenizer.pad_token = self.tokenizer.eos_token
            self.model = AutoModelForCausalLM.from_pretrained(self.model_path, local_files_only=local_files_only, **kwargs)
            self.model.to(self.device)
            self.model.eval()
            self.true_token_id = self._single_token_id("yes")
            self.false_token_id = self._single_token_id("no")
            log_event("rag", "local_reranker_loaded", {"model_path": self.model_path, "device": self.device}, None)

    def _single_token_id(self, token: str) -> int:
        assert self.tokenizer is not None
        ids = self.tokenizer.encode(token, add_special_tokens=False)
        if not ids:
            raise RuntimeError(f"Reranker 无法解析 token: {token}")
        return int(ids[-1])

    def _build_prompt(self, query: str, document: str) -> str:
        instruction = str(self.config.get("instruction") or "Given a web search query, retrieve relevant passages that answer the query.").strip()
        query = str(query or "").strip()
        document = str(document or "").strip()
        messages = [
            {
                "role": "system",
                "content": "Judge whether the Document meets the requirements based on the Query and the Instruct provided. Note that the answer can only be \"yes\" or \"no\".",
            },
            {
                "role": "user",
                "content": f"<Instruct>: {instruction}\n<Query>: {query}\n<Document>: {document}",
            },
        ]
        if self.tokenizer is not None and hasattr(self.tokenizer, "apply_chat_template"):
            try:
                return self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
            except Exception:
                pass
        return (
            "<|im_start|>system\n"
            "Judge whether the Document meets the requirements based on the Query and the Instruct provided. Note that the answer can only be \"yes\" or \"no\".\n"
            "<|im_end|>\n<|im_start|>user\n"
            f"<Instruct>: {instruction}\n<Query>: {query}\n<Document>: {document}\n"
            "<|im_end|>\n<|im_start|>assistant\n"
        )

    def score(self, query: str, documents: Sequence[str]) -> List[Tuple[int, float]]:
        documents = [str(d or "").strip() for d in documents]
        if not documents:
            return []
        self.load()
        assert self.model is not None and self.tokenizer is not None
        assert self.true_token_id is not None and self.false_token_id is not None

        import torch

        max_docs = int(self.config.get("max_documents", len(documents)))
        max_chars = int(self.config.get("max_chars_per_doc", 1600))
        batch_size = max(1, int(self.config.get("batch_size", 2)))
        max_length = max(256, int(self.config.get("max_length", 4096)))
        pairs = [(i, doc[:max_chars]) for i, doc in enumerate(documents[:max_docs])]
        scores: List[Tuple[int, float]] = []
        with torch.inference_mode():
            for start in range(0, len(pairs), batch_size):
                batch_pairs = pairs[start:start + batch_size]
                prompts = [self._build_prompt(str(query or ""), doc) for _, doc in batch_pairs]
                inputs = self.tokenizer(
                    prompts,
                    padding=True,
                    truncation=True,
                    max_length=max_length,
                    return_tensors="pt",
                )
                inputs = {k: v.to(self.device) for k, v in inputs.items()}
                outputs = self.model(**inputs)
                logits = outputs.logits[:, -1, [self.false_token_id, self.true_token_id]]
                probs = torch.softmax(logits.float(), dim=-1)[:, 1].detach().cpu().numpy().tolist()
                scores.extend((idx, float(score)) for (idx, _), score in zip(batch_pairs, probs))
        # If max_documents clipped the input, omitted docs receive a zero score upstream.
        return scores


_EMBEDDING_BACKENDS: Dict[str, LocalQwenEmbeddingBackend] = {}
_RERANKER_BACKENDS: Dict[str, LocalQwenRerankerBackend] = {}
_LOCK = threading.RLock()


def get_embedding_backend(config: Dict[str, Any]) -> LocalQwenEmbeddingBackend:
    model_key = _cfg_path(config, "QWEN3_EMBEDDING_MODEL_PATH") or str(config.get("model") or "")
    with _LOCK:
        backend = _EMBEDDING_BACKENDS.get(model_key)
        if backend is None:
            backend = LocalQwenEmbeddingBackend(config)
            _EMBEDDING_BACKENDS[model_key] = backend
        return backend


def get_reranker_backend(config: Dict[str, Any]) -> LocalQwenRerankerBackend:
    model_key = _cfg_path(config, "QWEN3_RERANKER_MODEL_PATH") or str(config.get("model") or "")
    with _LOCK:
        backend = _RERANKER_BACKENDS.get(model_key)
        if backend is None:
            backend = LocalQwenRerankerBackend(config)
            _RERANKER_BACKENDS[model_key] = backend
        return backend
