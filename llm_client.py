"""
llm_client.py — lets label_to_rules.py call an OpenAI-compatible gateway (Hopscotch) instead of Google.

`OpenAICompatClient` mimics the slice of google-genai the script uses
(`client.models.generate_content(model=, contents=, config=)` returning `.text` and
`.usage_metadata`), so the extraction code is the same for both providers.

Structured output: gateways differ in JSON-schema support, so the schema is put in the
system prompt and JSON mode is requested; if the gateway rejects JSON mode, it retries
without it. Pydantic validation + the repair loop in label_to_rules.py do the rest.

.env (in the folder you run from):
    HOPSCOTCH_BASE_URL=https://api.hopscotchlabs.ai/v1
    HOPSCOTCH_MODEL=<gemini model id from Hopscotch's model list>
    HOPSCOTCH_API_KEY=<your key>
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from types import SimpleNamespace


def load_dotenv(path: str = ".env") -> None:
    """Minimal .env reader (KEY=VALUE, # comments). Existing env vars win."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.split(" #", 1)[0].strip().strip('"').strip("'")
        os.environ.setdefault(k.strip(), v)


def _strip_fences(text: str) -> str:
    m = re.search(r"```(?:json)?\s*(.*?)```", text or "", re.S)
    return (m.group(1) if m else (text or "")).strip()


class _Models:
    def __init__(self, oai):
        self._oai = oai
        self._json_mode = True

    def generate_content(self, model, contents, config):
        system = getattr(config, "system_instruction", None) or ""
        schema = getattr(config, "response_schema", None)
        if schema is not None:
            if not isinstance(schema, dict):
                schema = schema.model_json_schema()
            system += ("\n\nReturn ONLY a JSON object matching this JSON schema (no prose, no code fences):\n"
                       + json.dumps(schema))
        messages = [{"role": "system", "content": system}] if system else []
        for c in contents:
            role = "assistant" if getattr(c, "role", "user") == "model" else "user"
            text = "".join(getattr(p, "text", "") or "" for p in c.parts)
            messages.append({"role": role, "content": text})
        kw = dict(model=model, messages=messages, temperature=getattr(config, "temperature", 0) or 0,
                  max_tokens=getattr(config, "max_output_tokens", None) or 32_000)
        if self._json_mode:
            try:
                resp = self._oai.chat.completions.create(response_format={"type": "json_object"}, **kw)
            except Exception as e:                         # gateway/model without JSON mode
                if "response_format" not in str(e) and "json" not in str(e).lower():
                    raise
                self._json_mode = False
                resp = self._oai.chat.completions.create(**kw)
        else:
            resp = self._oai.chat.completions.create(**kw)
        u = getattr(resp, "usage", None)
        details = getattr(u, "completion_tokens_details", None)
        reasoning = getattr(details, "reasoning_tokens", 0) or 0 if details else 0
        usage = SimpleNamespace(
            prompt_token_count=getattr(u, "prompt_tokens", 0) or 0,
            # OpenAI-style completion_tokens already include reasoning; split them so cost isn't double-counted
            candidates_token_count=(getattr(u, "completion_tokens", 0) or 0) - reasoning,
            thoughts_token_count=reasoning)
        return SimpleNamespace(text=_strip_fences(resp.choices[0].message.content), usage_metadata=usage)


class OpenAICompatClient:
    def __init__(self, base_url: str, api_key: str):
        from openai import OpenAI
        # max_retries: the SDK retries 429/5xx/connection errors with exponential backoff
        self.models = _Models(OpenAI(base_url=base_url, api_key=api_key, max_retries=6, timeout=120))


def hopscotch_client() -> OpenAICompatClient:
    load_dotenv()
    base, key = os.environ.get("HOPSCOTCH_BASE_URL"), os.environ.get("HOPSCOTCH_API_KEY")
    if not base or not key:
        raise SystemExit("Set HOPSCOTCH_BASE_URL and HOPSCOTCH_API_KEY (in .env or your shell).")
    return OpenAICompatClient(base, key)