# Provider adapters. Swapping the model = changing LLM_PROVIDER / LLM_BASE_URL / LLM_MODEL (FR-20).
# R1 adds residency routing: region UAE -> UAE-hosted endpoint, KSA -> KSA-hosted endpoint.
import json
import os
import time

import httpx

PROMPT_VERSION = "gas_levels/v1"
PROMPT_FILE = os.path.join(os.path.dirname(__file__), "prompts", "gas_levels_v1.txt")


class NullProvider:
    """Offline template provider: no network, no key. Used for tests, evals and AI-free demos."""
    model = "null-template-v1"

    def generate(self, draft_input):
        statement = draft_input["statement"]
        # Use the outcome after "so that" when the statement has one
        outcome = statement
        lowered = statement.lower()
        if "so that" in lowered:
            outcome = statement[lowered.index("so that") + len("so that"):].strip(" :")
        levels = [
            {"level": -2, "description": "Fewer than 1 in 4 cases: " + outcome + " (worse than today)"},
            {"level": -1, "description": "About 1 in 4 cases, the same as at baseline: " + outcome},
            {"level": 0, "description": "Most cases (3 in 4) each month: " + outcome},
            {"level": 1, "description": "Every case for 2 consecutive months: " + outcome},
            {"level": 2, "description": "Every case for 3 months, and coaches 1 peer to do the same: " + outcome},
        ]
        return {"levels": levels, "input_tokens": 0, "output_tokens": 0}


class OpenAICompatibleProvider:
    """Any OpenAI-compatible chat endpoint (Groq by default, or an in-country host)."""

    def __init__(self, base_url, model, api_key):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        with open(PROMPT_FILE) as prompt_file:   # with closes the file automatically
            self.system_prompt = prompt_file.read()

    def generate(self, draft_input):
        user_text = ("Goal statement: " + draft_input["statement"] + "\nCompetency: " + draft_input["competency"] +
                     "\nRole type: " + draft_input["role_type"] + "\nSector: " + draft_input["sector"])
        body = {
            "model": self.model, "temperature": 0.2, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": self.system_prompt}, {"role": "user", "content": user_text}],
        }
        reply = httpx.post(self.base_url + "/chat/completions", json=body, timeout=15,
                           headers={"Authorization": "Bearer " + self.api_key})
        reply.raise_for_status()
        data = reply.json()
        content = json.loads(data["choices"][0]["message"]["content"])
        usage = data.get("usage", {})
        return {"levels": content.get("levels"), "input_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens")}


def make_provider():
    name = os.environ.get("LLM_PROVIDER", "null")
    if name == "openai_compatible" and os.environ.get("LLM_API_KEY"):
        return OpenAICompatibleProvider(os.environ.get("LLM_BASE_URL", ""), os.environ.get("LLM_MODEL", ""), os.environ["LLM_API_KEY"])
    return NullProvider()


def timed_generate(provider, draft_input):
    start = time.time()
    result = provider.generate(draft_input)
    result["latency_ms"] = int((time.time() - start) * 1000)
    return result
