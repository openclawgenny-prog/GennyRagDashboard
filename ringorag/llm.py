"""
llm.py — OpenClaw Gateway LLM bridge for ringorag.

Uses the Gateway /v1/chat/completions endpoint (OpenAI-compatible).
Model field must be "openclaw:main" regardless of which underlying model is used.
A model hint can be passed; it is included as a note in the system prompt.
"""

import json
import os
from typing import Any, Optional

import openai

GATEWAY_URL = os.environ.get("OPENCLAW_GATEWAY_URL", "http://127.0.0.1:18789")
GATEWAY_TOKEN = os.environ.get(
    "OPENCLAW_GATEWAY_TOKEN",
    "188fbc1f92735e5baf0b2a0d9c9c3e19ae89424e96e5ba1a",
)
GATEWAY_MODEL = "openclaw:main"
DEFAULT_MAX_TOKENS = 512
DEFAULT_TEMPERATURE = 0.7


def _client() -> openai.OpenAI:
    return openai.OpenAI(
        base_url=f"{GATEWAY_URL}/v1",
        api_key=GATEWAY_TOKEN,
    )


def chat(
    prompt: str,
    *,
    system: Optional[str] = None,
    model: Optional[str] = None,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    temperature: float = DEFAULT_TEMPERATURE,
) -> str:
    """Send a user prompt and return the assistant's reply as a string.

    Args:
        prompt: The user message.
        system: Optional system prompt.
        model: Optional model hint (e.g. "github-copilot/gpt-4o"). Passed as a
               note inside the system prompt; the actual HTTP call always uses
               model="openclaw:main".
        max_tokens: Maximum tokens in the response.
        temperature: Sampling temperature.

    Returns:
        The assistant reply text.
    """
    messages = []

    system_parts = []
    if model:
        system_parts.append(f"[model-hint: {model}]")
    if system:
        system_parts.append(system)
    if system_parts:
        messages.append({"role": "system", "content": " ".join(system_parts)})

    messages.append({"role": "user", "content": prompt})

    response = _client().chat.completions.create(
        model=GATEWAY_MODEL,
        messages=messages,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    return response.choices[0].message.content or ""


def chat_json(
    prompt: str,
    *,
    system: Optional[str] = None,
    model: Optional[str] = None,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    temperature: float = 0.0,
) -> Any:
    """Send a prompt, parse and return the response as JSON.

    Raises json.JSONDecodeError if the response cannot be parsed.
    """
    json_system = "Respond with valid JSON only, no markdown fences."
    combined_system = f"{json_system} {system}" if system else json_system
    raw = chat(
        prompt,
        system=combined_system,
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    # Strip markdown fences if present
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        # remove first and last fence lines
        text = "\n".join(lines[1:-1] if lines[-1].startswith("```") else lines[1:])
    return json.loads(text)


class LLMClient:
    """Simple stateful wrapper around the chat function."""

    def __init__(
        self,
        *,
        model: Optional[str] = None,
        system: Optional[str] = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        temperature: float = DEFAULT_TEMPERATURE,
    ):
        self.model = model
        self.system = system
        self.max_tokens = max_tokens
        self.temperature = temperature

    def complete(self, prompt: str, **kwargs) -> str:
        return chat(
            prompt,
            system=kwargs.get("system", self.system),
            model=kwargs.get("model", self.model),
            max_tokens=kwargs.get("max_tokens", self.max_tokens),
            temperature=kwargs.get("temperature", self.temperature),
        )
