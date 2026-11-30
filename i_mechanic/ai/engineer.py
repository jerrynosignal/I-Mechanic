"""Structured race-engineer requests and response parsing."""
from __future__ import annotations

import json
import os
import urllib.error

from .prompts import INSTRUCTION
from .providers import PROVIDERS, post_engineer_request, provider_defaults
from .schemas import SCHEMA


def run_engineer(brief, feedback, model=None, base_url=None, provider="lmstudio", project_context=None):
    """Request a structured setup assessment from the selected provider."""
    item = json.dumps({
        "telemetry_brief": brief,
        "driver_feedback": feedback,
        "project_context": project_context,
    })
    config = PROVIDERS.get(provider)
    if config is None:
        raise ValueError(f"Unsupported AI provider: {provider}")
    defaults = provider_defaults(provider)
    selected_model = model or defaults["model"]
    messages = [
        {"role": "system", "content": INSTRUCTION},
        {"role": "user", "content": item},
    ]
    endpoint = (base_url or defaults["base_url"]).rstrip("/")
    if config["kind"] == "ollama":
        request_url = f"{endpoint}/api/chat"
        payload = {
            "model": selected_model,
            "messages": messages,
            "format": SCHEMA,
            "stream": False,
            "options": {"num_predict": int(os.environ.get("AI_MAX_OUTPUT_TOKENS", "4096"))},
        }
    else:
        request_url = f"{endpoint}/chat/completions"
        payload = {
            "model": selected_model,
            "messages": messages,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "race_engineer_assessment", "schema": SCHEMA},
            },
            "max_tokens": int(os.environ.get("AI_MAX_OUTPUT_TOKENS", "4096")),
        }
    headers = {"Content-Type": "application/json"}
    api_key = os.environ.get(config["api_key_env"])
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        response_data = post_engineer_request(request_url, payload, headers)
    except (RuntimeError, urllib.error.HTTPError, urllib.error.URLError) as structured_error:
        if config["kind"] == "ollama":
            raise
        fallback_messages = [
            {
                "role": "system",
                "content": INSTRUCTION + " Return ONLY valid JSON matching this schema: " + json.dumps(SCHEMA),
            },
            {"role": "user", "content": item},
        ]
        fallback_payload = {
            "model": selected_model,
            "messages": fallback_messages,
            "max_tokens": int(os.environ.get("AI_MAX_OUTPUT_TOKENS", "4096")),
        }
        try:
            response_data = post_engineer_request(request_url, fallback_payload, headers)
        except (RuntimeError, urllib.error.HTTPError, urllib.error.URLError) as fallback_error:
            raise RuntimeError(
                f"{provider} structured output failed ({structured_error}); "
                f"plain-JSON fallback also failed ({fallback_error})."
            ) from fallback_error

    content = (
        response_data["message"]["content"]
        if config["kind"] == "ollama"
        else response_data["choices"][0]["message"]["content"]
    )
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        return parse_json_response(content)


def parse_json_response(content):
    """Accept JSON wrapped in a markdown fence or brief model preamble."""
    cleaned = content.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start >= 0 and end > start:
            return json.loads(cleaned[start : end + 1])
        raise
