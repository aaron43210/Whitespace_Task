# AI gateway service: the only place a model is called (FR-20).
# It has no database credentials. Its only input is GoalDraftInput, which has no Restricted fields (FR-23).
import os
from typing import Literal

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app import guards, providers

AI_ENABLED = os.environ.get("AI_ENABLED", "false").lower() == "true"
MAX_ATTEMPTS = 2   # one retry when the output fails the guard

app = FastAPI(title="AI gateway", version="1")
provider = providers.make_provider()


class GoalDraftInput(BaseModel):
    """The allow-listed input. extra='forbid': any other field (a note, an escalation flag) is rejected with 422."""
    model_config = ConfigDict(extra="forbid")
    statement: str = Field(min_length=5, max_length=500)
    competency: str = Field(min_length=2, max_length=100)
    role_type: Literal["finance", "non-finance"]
    sector: Literal["BFSI"]
    region: Literal["UAE", "KSA"]


def draft_levels(draft_input):
    """Purpose: guard the input, call the provider, guard the output (one retry).
    Returns: dict with outcome ok | blocked | schema_fail | error | timeout, plus levels when ok."""
    base = {"prompt_version": providers.PROMPT_VERSION, "model": provider.model}
    reason = guards.check_input(draft_input["statement"], draft_input["competency"])
    if reason is not None:
        return {**base, "outcome": "blocked", "detail": reason}
    problem = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            result = providers.timed_generate(provider, draft_input)
        except httpx.TimeoutException:
            return {**base, "outcome": "timeout", "detail": "provider timed out"}
        except (httpx.HTTPError, ValueError, KeyError) as error:
            return {**base, "outcome": "error", "detail": type(error).__name__}
        problem = guards.check_output(result["levels"])
        if problem is None:
            return {**base, "outcome": "ok", "levels": result["levels"], "input_tokens": result["input_tokens"],
                    "output_tokens": result["output_tokens"], "latency_ms": result["latency_ms"]}
    return {**base, "outcome": "schema_fail", "detail": problem}


@app.post("/v1/gas-levels")
def gas_levels(body: GoalDraftInput):
    if not AI_ENABLED:
        return JSONResponse(status_code=404, content={"title": "Not found", "status": 404})
    return draft_levels(body.model_dump())


@app.get("/healthz")
def healthz():
    return {"status": "ok", "ai_enabled": AI_ENABLED, "model": provider.model}
