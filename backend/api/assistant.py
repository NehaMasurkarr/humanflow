import json
import os
import re
from functools import lru_cache
from threading import Lock
from typing import Annotated, TypedDict

from fastapi import APIRouter, Depends, HTTPException
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field

from backend.analytics_models import AnalyticsFilters, AnalyticsPage
from backend.services.analytics import AnalyticsRepository
from backend.services.globe import GlobeRepository, get_repository

router = APIRouter(prefix="/v1", tags=["assistant"])
EXAMPLES = {
    "corridors": "Which routes are largest? Rank migration corridors, pairs and paths.",
    "origins": "Which origins sent the most? Where did migrants come from? Top sending countries.",
    "destinations": "Which destinations received the most? Where did migrants go? Top hosts.",
    "trends": "Show trends over time. How has the total changed across years? History.",
    "net": "Rank states by net interstate migration, inflows minus outflows.",
}
lock = Lock()


class Question(BaseModel):
    model_config = {"extra": "forbid"}
    question: str = Field(min_length=3, max_length=300)
    filters: AnalyticsFilters


class State(TypedDict, total=False):
    request: Question
    candidates: list[str]
    intent: str
    engine: str
    page: AnalyticsPage
    answer: str


def terms(text):
    return set(re.findall(r"[a-z]+", text.lower())) - set(
        "a in the which are how show did by most top and of is migration migrants where".split()
    )


def retrieve(state: State):
    text = state["request"].question
    if re.search(
        r";|--|/\*|\b(select|drop|delete|insert|update|alter|ignore|execute|union)\b", text, re.I
    ):
        raise HTTPException(422, "Ask a migration question in plain language.")
    tokens = terms(text)
    scores = {key: len(terms(example) & tokens) for key, example in EXAMPLES.items()}
    if not max(scores.values()) or tokens & {
        "why",
        "cause",
        "forecast",
        "predict",
        "lowest",
        "smallest",
    }:
        raise HTTPException(
            422, "Ask about top corridors, origins, destinations, trends or ACS net."
        )
    for key in EXAMPLES:
        if key in tokens:
            scores[key] += 3
    ranked = sorted(scores, key=scores.get, reverse=True)
    if ranked[0] in tokens:
        return {"candidates": ranked[:1]}
    return {"candidates": ranked[:3]}


@lru_cache(maxsize=1)
def model(path):
    from llama_cpp import Llama

    return Llama(model_path=path, n_ctx=1024, n_threads=4, n_gpu_layers=0, verbose=False)


def plan(state: State):
    choices = state["candidates"]
    path = os.getenv("HUMANFLOW_CHAT_MODEL")
    if not path or len(choices) == 1:
        return {"intent": choices[0], "engine": "Keyword retrieval"}
    if not lock.acquire(timeout=5):
        raise HTTPException(503, "Assistant is busy. Try again shortly.")
    try:
        from llama_cpp import LlamaGrammar

        context = "\n".join(f"{key}: {EXAMPLES[key]}" for key in choices)
        grammar = LlamaGrammar.from_string(
            "root ::= " + " | ".join(json.dumps(key) for key in choices), verbose=False
        )
        response = model(path).create_chat_completion(
            messages=[
                {"role": "system", "content": "Choose the best query label.\n" + context},
                {"role": "user", "content": state["request"].question},
            ],
            grammar=grammar,
            max_tokens=10,
            temperature=0,
        )
        label = response["choices"][0]["message"]["content"]
        if not isinstance(label, str) or label.strip() not in choices:
            raise ValueError("Unexpected query label")
        return {"engine": "Qwen", "intent": label.strip()}
    except (ImportError, RuntimeError, ValueError, OSError, KeyError, IndexError, TypeError) as exc:
        raise HTTPException(503, "Local assistant model unavailable.") from exc
    finally:
        lock.release()


def query(state: State):
    request, intent = state["request"], state["intent"]
    if intent not in EXAMPLES:
        raise HTTPException(422, "Unsupported analysis")
    years = set(re.findall(r"\b\d{4}\b", request.question))
    if years and years != {str(request.filters.year)}:
        raise HTTPException(422, "Choose the requested year on the dashboard first.")
    match = re.search(r"\btop\s+(\d{1,3})\b", request.question, re.I)
    limit = int(match[1]) if match else 10
    if not 1 <= limit <= 20:
        raise HTTPException(422, "Request between 1 and 20 results.")
    filters = request.filters.model_copy(
        update={
            "limit": limit,
            "offset": 0,
            "side": "origin" if intent == "origins" else "destination",
        }
    )
    kind = "rankings" if intent in ("origins", "destinations") else intent
    return kind, filters


def explain(state: State):
    page = state["page"]
    rows = [r for r in page.items if r.value is not None]
    if not rows:
        return {"answer": "No reported values match this selection."}
    first, last = rows[0], rows[-1]
    if page.kind == "trends":
        answer = f"{first.label}: {first.value:,.0f}."
        if len(rows) > 1:
            answer += f" {last.label}: {last.value:,.0f} ({last.value - first.value:+,.0f})."
    else:
        answer = f"{first.label} leads with {first.value:,.0f}."
        if len(rows) > 1:
            answer += f" The gap to {rows[1].label} is {first.value - rows[1].value:,.0f}."
    return {"answer": f"{page.measure.label} · {state['intent']} · {answer}"}


def execute(state: State, runtime: Runtime[GlobeRepository]):
    kind, filters = query(state)
    text = state["request"].question
    for match in re.finditer(
        r"\b(from|to)\s+(.+?)(?=\s+(?:to|from|in|for|during)\s|[?.!]|$)", text, re.I
    ):
        field = "origin_id" if match[1].lower() == "from" else "destination_id"
        level = "country" if filters.mode == "global" else "state"
        rows = runtime.context.connection.execute(
            "SELECT id FROM humanflow.geographies WHERE level=%s AND "
            "(lower(name)=lower(%s) OR iso3=upper(%s))",
            (level, match[2].strip(), match[2].strip()),
        ).fetchall()
        if len(rows) != 1 or getattr(filters, field) not in (None, rows[0]["id"]):
            raise HTTPException(422, "Check the place name and selected geographic filters.")
        filters = filters.model_copy(update={field: rows[0]["id"]})
    return {"page": AnalyticsRepository(runtime.context).report(kind, filters)}


graph = StateGraph(State, context_schema=GlobeRepository)
graph.add_sequence([retrieve, plan, execute, explain])
graph.add_edge(START, "retrieve")
graph.add_edge("explain", END)
assistant = graph.compile()


@router.post("/assistant")
def ask(request: Question, repository: Annotated[GlobeRepository, Depends(get_repository)]):
    result = assistant.invoke({"request": request}, context=repository)
    page = result["page"]
    return dict(
        answer=result["answer"],
        rows=page.items,
        note=page.note,
        sources=page.sources,
        filters=page.filters,
        intent=result["intent"],
        engine=result["engine"],
    )
