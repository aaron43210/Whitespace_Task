# AI gateway service: the only place a model is called (FR-20).
# It has no database credentials. Its only input is GoalDraftInput, which has no Restricted fields (FR-23).
import collections
import hashlib
import json
import os
import threading
import time
from typing import Literal

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app import guards, providers

AI_ENABLED = os.environ.get("AI_ENABLED", "false").lower() == "true"
MAX_ATTEMPTS = 2   # one retry, after a provider error or an output that fails the guard
MAX_IN_FLIGHT = 4  # model calls at the same time (cost and provider rate limits)
BREAKER_FAILURES = 3   # consecutive provider failures that open the breaker
BREAKER_OPEN_SECONDS = 60
CACHE_SIZE = 256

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


# Load protection (PRD v1 section 8.5). Per process; the gateway runs one worker.
in_flight = threading.BoundedSemaphore(MAX_IN_FLIGHT)
cache = collections.OrderedDict()   # sha256(input) -> ok result, least recently used first
key_locks = {}                      # sha256(input) -> lock, so the same input calls the model once (single-flight)
state_lock = threading.Lock()
breaker = {"failures": 0, "open_until": 0.0}


def input_key(draft_input):
    return hashlib.sha256(json.dumps(draft_input, sort_keys=True).encode()).hexdigest()


def call_with_retry(draft_input):
    """Purpose: guard the input, call the provider, guard the output (one retry).
    Returns: dict with outcome ok | blocked | schema_fail | error | timeout, plus levels when ok."""
    base = {"prompt_version": providers.PROMPT_VERSION, "model": provider.model}
    reason = guards.check_input(draft_input["statement"], draft_input["competency"])
    if reason is not None:
        return {**base, "outcome": "blocked", "detail": reason}
    failure = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            result = providers.timed_generate(provider, draft_input)
        except httpx.TimeoutException:
            failure = {**base, "outcome": "timeout", "detail": "provider timed out"}
            continue
        except (httpx.HTTPError, ValueError, KeyError) as error:
            failure = {**base, "outcome": "error", "detail": type(error).__name__}
            continue
        problem = guards.check_output(result["levels"])
        if problem is None:
            # Keep only the two allowed keys, so a model's extra fields never reach the database or the UI
            levels = [{"level": item["level"], "description": item["description"].strip()} for item in result["levels"]]
            return {**base, "outcome": "ok", "levels": levels, "input_tokens": result["input_tokens"],
                    "output_tokens": result["output_tokens"], "latency_ms": result["latency_ms"]}
        failure = {**base, "outcome": "schema_fail", "detail": problem}
    return failure


def draft_levels(draft_input):
    """Purpose: draft levels with cache, single-flight, in-flight limit and circuit breaker around the model call.
    Returns: the call_with_retry result, or outcome 'unavailable' when the breaker is open or 4 calls are running."""
    base = {"prompt_version": providers.PROMPT_VERSION, "model": provider.model}
    key = input_key(draft_input)
    with state_lock:
        lock = key_locks.setdefault(key, threading.Lock())
    with lock:
        # Cache hit: a repeat draft is free (also serves callers that waited on the same in-flight key)
        with state_lock:
            if key in cache:
                cache.move_to_end(key)
                return cache[key]
            if time.time() < breaker["open_until"]:
                return {**base, "outcome": "unavailable", "detail": "AI provider is failing; write the levels manually"}
        if not in_flight.acquire(blocking=False):
            return {**base, "outcome": "unavailable", "detail": "AI is busy; try again shortly"}
        try:
            result = call_with_retry(draft_input)
        finally:
            in_flight.release()
        with state_lock:
            key_locks.pop(key, None)
            if result["outcome"] in ("timeout", "error"):
                breaker["failures"] = breaker["failures"] + 1
                if breaker["failures"] >= BREAKER_FAILURES:
                    breaker["open_until"] = time.time() + BREAKER_OPEN_SECONDS
            else:
                breaker["failures"] = 0
            if result["outcome"] == "ok":
                cache[key] = result
                if len(cache) > CACHE_SIZE:
                    cache.popitem(last=False)
        return result


@app.post("/v1/gas-levels")
def gas_levels(body: GoalDraftInput):
    if not AI_ENABLED:
        return JSONResponse(status_code=404, content={"title": "Not found", "status": 404})
    result = draft_levels(body.model_dump())
    if result["outcome"] == "unavailable":
        return JSONResponse(status_code=503, content=result)
    return result


@app.get("/healthz")
def healthz():
    return {"status": "ok", "ai_enabled": AI_ENABLED, "model": provider.model}
