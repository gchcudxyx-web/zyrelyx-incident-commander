"""Reasoning provider layer.

Safety-critical decisions (diagnosis rules, guardrails, verification) are
deterministic and auditable. An optional LLM only *narrates* findings for
humans. Bring your own key via environment variables; with no key the
deterministic provider produces the full demo offline and free of charge:

    LLM_API_KEY=... LLM_BASE_URL=https://api.openai.com/v1 LLM_MODEL=gpt-4o-mini
Any OpenAI-compatible endpoint works. Failures fall back silently.
"""
from __future__ import annotations

import json
import os
import urllib.request


class DeterministicProvider:
    name = "deterministic (offline, no API key)"

    def narrate(self, prompt: str, fallback: str) -> str:
        return fallback


class OpenAICompatibleProvider:
    def __init__(self, api_key: str, base_url: str, model: str):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.name = f"llm:{model} @ {self.base_url}"

    def narrate(self, prompt: str, fallback: str) -> str:
        try:
            body = json.dumps({
                "model": self.model,
                "messages": [
                    {"role": "system", "content": "You are an SRE incident narrator. Be concise and factual."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2,
                "max_tokens": 220,
            }).encode()
            req = urllib.request.Request(
                f"{self.base_url}/chat/completions", data=body,
                headers={"Content-Type": "application/json",
                         "Authorization": f"Bearer {self.api_key}"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
            text = data["choices"][0]["message"]["content"].strip()
            return text or fallback
        except Exception:
            return fallback  # never let narration break the incident loop


def provider_from_env() -> DeterministicProvider | OpenAICompatibleProvider:
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not key:
        return DeterministicProvider()
    return OpenAICompatibleProvider(
        api_key=key,
        base_url=os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1"),
        model=os.environ.get("LLM_MODEL", "gpt-4o-mini"),
    )
