from __future__ import annotations

import hashlib
import re
import uuid
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import EmailStr, TypeAdapter, ValidationError

from app.models import (
    DeadLetterAudit,
    JsonProcessingResponse,
    OutputManifest,
    OutputProfileRecord,
)
from app.persistence import DeadLetterRepository

EMAIL_ADAPTER = TypeAdapter(EmailStr)


class EnrichmentState(TypedDict):
    pending_records: list[dict]
    current_record: dict | None
    processed_records: list[OutputProfileRecord]
    dead_letter_records: list[OutputProfileRecord]
    manifest: OutputManifest | None


def _normalize_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def pull_next_record(state: EnrichmentState) -> EnrichmentState:
    pending = list(state["pending_records"])
    current = pending.pop(0) if pending else None
    return {
        "pending_records": pending,
        "current_record": current,
    }


def route_after_pull(state: EnrichmentState) -> Literal["validator", "finalize"]:
    return "validator" if state["current_record"] is not None else "finalize"


def validator_node(state: EnrichmentState) -> EnrichmentState:
    record = dict(state["current_record"] or {})
    record["first_name"] = _normalize_text(record.get("first_name"))
    record["last_name"] = _normalize_text(record.get("last_name"))
    record["email"] = _normalize_text(record.get("email"))

    try:
        if not record.get("email"):
            raise ValueError("Email is required")
        record["email"] = str(EMAIL_ADAPTER.validate_python(record["email"]))
        record["status"] = "validated"
        record["error_reason"] = None
    except (ValidationError, ValueError):
        record["status"] = "dead_letter"
        record["error_reason"] = "Missing or invalid email."

    return {"current_record": record}


def route_after_validation(
    state: EnrichmentState,
) -> Literal["categorizer", "dead_letter"]:
    current = state["current_record"] or {}
    return "dead_letter" if current.get("status") == "dead_letter" else "categorizer"


def categorizer_node(state: EnrichmentState) -> EnrichmentState:
    record = dict(state["current_record"] or {})
    first_name = record.get("first_name") or ""
    if re.search(r"[^A-Za-z]", first_name):
        record["career_track"] = "manual_review"
    else:
        initial = first_name[:1].upper()
        if initial and "A" <= initial <= "F":
            record["career_track"] = "clinical_research"
        else:
            record["career_track"] = "advanced_analytics"
    return {"current_record": record}


def route_after_categorizer(
    state: EnrichmentState,
) -> Literal["clinical_research", "advanced_analytics", "manual_review"]:
    track = (state["current_record"] or {}).get("career_track")
    if track == "clinical_research":
        return "clinical_research"
    if track == "manual_review":
        return "manual_review"
    return "advanced_analytics"


def clinical_research_node(state: EnrichmentState) -> EnrichmentState:
    record = dict(state["current_record"] or {})
    surname_length = len(record.get("last_name") or "")
    record["occupation"] = "Doctor"
    record["specialty_code"] = (surname_length * 7) % 10
    record["uuid"] = None
    record["status"] = "processed"
    return {"current_record": record}


def advanced_analytics_node(state: EnrichmentState) -> EnrichmentState:
    record = dict(state["current_record"] or {})
    email = record.get("email") or ""
    digest = hashlib.sha256(email.encode("utf-8")).hexdigest()
    record["occupation"] = "Scientist"
    record["uuid"] = str(uuid.UUID(digest[:32]))
    record["specialty_code"] = None
    record["status"] = "processed"
    return {"current_record": record}


def manual_review_node(state: EnrichmentState) -> EnrichmentState:
    record = dict(state["current_record"] or {})
    record["occupation"] = "Unknown"
    record["status"] = "pending_review"
    record["specialty_code"] = None
    record["uuid"] = None
    return {"current_record": record}


def dead_letter_node(state: EnrichmentState) -> EnrichmentState:
    current = state["current_record"] or {}
    record = OutputProfileRecord(
        first_name=current.get("first_name"),
        last_name=current.get("last_name"),
        email=current.get("email"),
        occupation=None,
        career_track="dead_letter",
        status="dead_letter",
        specialty_code=None,
        uuid=None,
        error_reason=current.get("error_reason", "Validation failed."),
    )
    return {
        "current_record": None,
        "dead_letter_records": list(state["dead_letter_records"]) + [record],
    }


def aggregator_node(state: EnrichmentState) -> EnrichmentState:
    current = state["current_record"] or {}
    record = OutputProfileRecord(
        first_name=current.get("first_name"),
        last_name=current.get("last_name"),
        email=current.get("email"),
        occupation=current.get("occupation"),
        career_track=current.get("career_track"),
        status=current.get("status", "processed"),
        specialty_code=current.get("specialty_code"),
        uuid=current.get("uuid"),
        error_reason=current.get("error_reason"),
    )
    return {
        "current_record": None,
        "processed_records": list(state["processed_records"]) + [record],
    }


def route_after_aggregation(state: EnrichmentState) -> Literal["pull_next", "finalize"]:
    return "pull_next" if state["pending_records"] else "finalize"


def finalize_node(state: EnrichmentState) -> EnrichmentState:
    processed_records = list(state["processed_records"])
    dead_letters = list(state["dead_letter_records"])
    manual_review_count = sum(
        1 for record in processed_records if record.status == "pending_review"
    )
    manifest = OutputManifest(
        total_records=len(processed_records) + len(dead_letters),
        processed_records=len(processed_records),
        dead_letter_records=len(dead_letters),
        manual_review_records=manual_review_count,
    )
    return {"manifest": manifest}


def build_enrichment_graph():
    graph = StateGraph(EnrichmentState)
    graph.add_node("pull_next", pull_next_record)
    graph.add_node("validator", validator_node)
    graph.add_node("categorizer", categorizer_node)
    graph.add_node("clinical_research", clinical_research_node)
    graph.add_node("advanced_analytics", advanced_analytics_node)
    graph.add_node("manual_review", manual_review_node)
    graph.add_node("dead_letter", dead_letter_node)
    graph.add_node("aggregator", aggregator_node)
    graph.add_node("finalize", finalize_node)

    graph.add_edge(START, "pull_next")
    graph.add_conditional_edges("pull_next", route_after_pull)
    graph.add_conditional_edges("validator", route_after_validation)
    graph.add_conditional_edges("categorizer", route_after_categorizer)
    graph.add_edge("clinical_research", "aggregator")
    graph.add_edge("advanced_analytics", "aggregator")
    graph.add_edge("manual_review", "aggregator")
    graph.add_conditional_edges("aggregator", route_after_aggregation)
    graph.add_conditional_edges("dead_letter", route_after_aggregation)
    graph.add_edge("finalize", END)
    return graph.compile()


class ProfileEnrichmentService:
    def __init__(self, dead_letter_repository: DeadLetterRepository) -> None:
        self.dead_letter_repository = dead_letter_repository
        self.graph = build_enrichment_graph()

    async def enrich(self, records: list[dict]) -> JsonProcessingResponse:
        state: EnrichmentState = {
            "pending_records": list(records),
            "current_record": None,
            "processed_records": [],
            "dead_letter_records": [],
            "manifest": None,
        }
        result = await self.graph.ainvoke(state)

        for dead_letter in result["dead_letter_records"]:
            await self.dead_letter_repository.store(
                DeadLetterAudit(
                    first_name=dead_letter.first_name,
                    last_name=dead_letter.last_name,
                    email=dead_letter.email,
                    error_reason=dead_letter.error_reason or "Validation failed.",
                )
            )

        all_records = list(result["processed_records"]) + list(
            result["dead_letter_records"]
        )
        return JsonProcessingResponse(
            manifest=result["manifest"],
            records=all_records,
        )
