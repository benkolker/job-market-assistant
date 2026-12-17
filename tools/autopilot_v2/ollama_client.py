"""Local Ollama client with structured JSON schema outputs and 1-retry policy.

No paid or cloud APIs are ever called. Models are invoked in phases so with
OLLAMA_MAX_LOADED_MODELS=1 (16 GB RAM), only one model is loaded at a time.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.request
from pathlib import Path
from typing import Any, Optional

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")

MODELS = {
    "classifier": "qwen3:4b",
    "writer": os.environ.get("AUTOPILOT_V2_WRITER_MODEL", "qwen3:8b"),
    "checker": "gemma3:12b",
    "vision": "qwen3-vl:8b",
    "embed": "nomic-embed-text",
}


class OllamaError(RuntimeError):
    pass


def _post(path: str, payload: dict[str, Any], timeout: int = 120) -> dict[str, Any]:
    req = urllib.request.Request(
        f"{OLLAMA_HOST}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def list_installed_models() -> list[str]:
    req = urllib.request.Request(f"{OLLAMA_HOST}/api/tags")
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return [m["name"] for m in data.get("models", [])]


def chat_structured(
    model: str,
    prompt: str,
    schema: dict[str, Any],
    temperature: float = 0.0,
    images: Optional[list[Path]] = None,
    timeout: int = 120,
) -> tuple[Optional[dict[str, Any]], str]:
    """Call Ollama /api/chat with a JSON schema in `format`. Retries once on bad output.

    Returns (parsed_dict_or_None, error_reason).
    """
    msg: dict[str, Any] = {"role": "user", "content": prompt}
    if images:
        msg["images"] = [base64.b64encode(Path(p).read_bytes()).decode("ascii") for p in images]

    payload = {
        "model": model,
        "messages": [msg],
        "stream": False,
        "format": schema,
        "think": False,
        "options": {"temperature": temperature, "num_predict": 512},
    }

    last_err = ""
    for attempt in range(2):  # 1 retry on bad output
        try:
            res = _post("/api/chat", payload, timeout=timeout)
            raw = res.get("message", {}).get("content", "")
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed, ""
            last_err = f"schema error: non-object JSON on attempt {attempt + 1}"
        except TimeoutError as e:
            last_err = f"timeout: {e}"
        except Exception as e:
            last_err = f"schema error: {e}"
    return None, last_err


def embed_text(text: str, model: str = MODELS["embed"]) -> list[float]:
    res = _post("/api/embeddings", {"model": model, "prompt": text}, timeout=60)
    return res.get("embedding", [])


def list_loaded_models() -> list[str]:
    try:
        req = urllib.request.Request(f"{OLLAMA_HOST}/api/ps")
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [m["name"] for m in data.get("models", [])]
    except Exception:
        return []


def unload_all_models() -> list[str]:
    """Unload every currently loaded Ollama model (keep_alive=0) to free RAM."""
    loaded = list_loaded_models()
    unloaded: list[str] = []
    for m in loaded:
        try:
            _post("/api/generate", {"model": m, "prompt": "", "keep_alive": 0}, timeout=30)
            unloaded.append(m)
        except Exception:
            pass
    return unloaded
