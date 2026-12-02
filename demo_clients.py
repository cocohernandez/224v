"""
demo_clients.py — a notes-reading client for SYNTHETIC data only, so the demo runs without the Stanford VPN.

concordance_pipeline.py reads patient notes with SecureGPT (Stanford VPN; required for real notes / PHI).
The bundled synthetic dataset has no PHI, so the demo can read it with Gemini through Hopscotch instead.
`HopscotchNotesClient` has the same `json_call(prompt, schema, name, effort)` method as
concordance_pipeline.SecureGPT, so the pipeline code is unchanged.

Never use this client for real patient notes.
"""
from __future__ import annotations

import json
import os
import re

from llm_client import load_dotenv

SYNTHETIC_PATH = "data/synthetic_dataset.csv"


class HopscotchNotesClient:
    """Drop-in for concordance_pipeline.SecureGPT on synthetic data (Gemini via Hopscotch)."""

    def __init__(self, api_key=None, model_id=None, url=None):
        load_dotenv()
        from openai import OpenAI
        base, key = os.environ.get("HOPSCOTCH_BASE_URL"), os.environ.get("HOPSCOTCH_API_KEY")
        if not base or not key:
            raise RuntimeError("Set HOPSCOTCH_BASE_URL and HOPSCOTCH_API_KEY in .env to run the synthetic demo.")
        self.model_id = os.environ.get("HOPSCOTCH_MODEL") or "google/gemini-3.1-flash-lite"
        self._oai = OpenAI(base_url=base, api_key=key, max_retries=6, timeout=300)

    def json_call(self, prompt: str, schema: dict, name: str, effort: str) -> dict:
        system = ("Return ONLY a JSON object matching this JSON schema (no prose, no code fences):\n"
                  + json.dumps(schema))
        resp = self._oai.chat.completions.create(
            model=self.model_id, temperature=0, response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}])
        text = resp.choices[0].message.content or ""
        m = re.search(r"\{.*\}", text, re.S)
        return json.loads(m.group(0) if m else text)
