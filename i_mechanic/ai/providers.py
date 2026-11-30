"""Provider configuration and HTTP helpers for supported model services."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

PROVIDERS = {
    "lmstudio": {
        "base_url_env": "LMSTUDIO_BASE_URL",
        "base_url": "http://localhost:1234/v1",
        "model_env": "LMSTUDIO_MODEL",
        "model": "local-model",
        "api_key_env": "LMSTUDIO_API_KEY",
        "kind": "openai",
    },
    "ollama": {
        "base_url_env": "OLLAMA_BASE_URL",
        "base_url": "http://localhost:11434",
        "model_env": "OLLAMA_MODEL",
        "model": "llama3.2",
        "api_key_env": "OLLAMA_API_KEY",
        "kind": "ollama",
    },
    "openai": {
        "base_url_env": "OPENAI_BASE_URL",
        "base_url": "https://api.openai.com/v1",
        "model_env": "OPENAI_MODEL",
        "model": "gpt-4o-mini",
        "api_key_env": "OPENAI_API_KEY",
        "kind": "openai",
    },
    "openrouter": {
        "base_url_env": "OPENROUTER_BASE_URL",
        "base_url": "https://openrouter.ai/api/v1",
        "model_env": "OPENROUTER_MODEL",
        "model": "openai/gpt-4o-mini",
        "api_key_env": "OPENROUTER_API_KEY",
        "kind": "openai",
    },
    "groq": {
        "base_url_env": "GROQ_BASE_URL",
        "base_url": "https://api.groq.com/openai/v1",
        "model_env": "GROQ_MODEL",
        "model": "llama-3.3-70b-versatile",
        "api_key_env": "GROQ_API_KEY",
        "kind": "openai",
    },
    "together": {
        "base_url_env": "TOGETHER_BASE_URL",
        "base_url": "https://api.together.xyz/v1",
        "model_env": "TOGETHER_MODEL",
        "model": "meta-llama/Meta-Llama-3.1-8B-Instruct-Turbo",
        "api_key_env": "TOGETHER_API_KEY",
        "kind": "openai",
    },
}


def provider_defaults(provider):
    """Return environment-aware URL, model, and credential setting for a provider."""
    try:
        config = PROVIDERS[provider]
    except KeyError as exc:
        raise ValueError(f"Unsupported AI provider: {provider}") from exc
    return {
        "base_url": os.environ.get(config["base_url_env"], config["base_url"]),
        "model": os.environ.get(config["model_env"], config["model"]),
        "api_key_env": config["api_key_env"],
    }


def list_models(provider="lmstudio", base_url=None):
    """Return models exposed by a provider, or raise an actionable error."""
    config = PROVIDERS.get(provider)
    if config is None:
        raise ValueError(f"Unsupported AI provider: {provider}")
    defaults = provider_defaults(provider)
    endpoint = (base_url or defaults["base_url"]).rstrip("/")
    request_url = f"{endpoint}/api/tags" if config["kind"] == "ollama" else f"{endpoint}/models"
    headers = {}
    api_key = os.environ.get(config["api_key_env"])
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(request_url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            response_data = json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{provider} model-list request returned HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Could not connect to {provider} at {endpoint}. "
            "Check that the service is reachable and verify its URL."
        ) from exc

    if config["kind"] == "ollama":
        return [model["name"] for model in response_data.get("models", []) if model.get("name")]
    return [model["id"] for model in response_data.get("data", []) if model.get("id")]


def post_engineer_request(request_url, payload, headers):
    """POST a JSON model request with the configured timeout."""
    request = urllib.request.Request(
        request_url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=int(os.environ.get("AI_REQUEST_TIMEOUT", "300"))) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"API returned HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not connect to the AI server: {exc}") from exc
