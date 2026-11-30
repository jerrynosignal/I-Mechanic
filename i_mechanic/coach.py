#!/usr/bin/env python3
"""Compatibility facade for telemetry analysis and AI provider APIs."""
from __future__ import annotations

import argparse
import json

from .ai.engineer import run_engineer
from .ai.prompts import INSTRUCTION
from .ai.providers import PROVIDERS, list_models, provider_defaults
from .ai.schemas import SCHEMA
from .analysis.brief import build_brief as _build_session_brief
from .telemetry.adapters.acc import ACCAdapter

__all__ = [
    "INSTRUCTION",
    "PROVIDERS",
    "SCHEMA",
    "build_brief",
    "list_models",
    "main",
    "provider_defaults",
    "run_engineer",
]


def build_brief(ld_path):
    """Preserve the historical file-path API over the adapter pipeline."""
    return _build_session_brief(ACCAdapter().load(ld_path))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("ld")
    parser.add_argument(
        "feedback",
        nargs="?",
        default="No specific feedback given. Diagnose from telemetry alone and flag any balance/pressure/temperature issues.",
    )
    parser.add_argument("--no-llm", action="store_true", help="Only print the telemetry brief, skip the LLM step.")
    parser.add_argument("--provider", choices=tuple(PROVIDERS), default="lmstudio")
    parser.add_argument("--model", help="Model identifier; defaults to the selected provider's configured model.")
    parser.add_argument("--base-url", help="AI server URL; defaults to the selected provider's configured URL.")
    args = parser.parse_args()

    brief = build_brief(args.ld)
    print("=" * 70)
    print("TELEMETRY BRIEF")
    print("=" * 70)
    print(json.dumps(brief, indent=2, ensure_ascii=False))
    if "error" in brief:
        print("\n[brief error]", brief["error"])
        return
    if args.no_llm:
        return

    print("\n" + "=" * 70)
    print("I, MECHANIC — SETUP SUGGESTIONS")
    print("=" * 70)
    try:
        result = run_engineer(brief, args.feedback, args.model, args.base_url, args.provider)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except Exception as error:  # noqa: BLE001 - keep the telemetry brief available when AI fails
        print(f"[LLM step failed: {error}]")
        print("Run with --no-llm to get just the brief. The brief above is the LLM-ready input.")


if __name__ == "__main__":
    main()
