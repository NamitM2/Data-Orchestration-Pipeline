from __future__ import annotations

import csv
import io
import json
from typing import Any, Literal

from fastapi import HTTPException, UploadFile, status

from app.models import InputProfileRecord, JsonProcessingResponse, OutputProfileRecord

SupportedFormat = Literal["csv", "json"]

CSV_HEADERS = [
    "first_name",
    "last_name",
    "email",
    "occupation",
    "career_track",
    "status",
    "specialty_code",
    "uuid",
    "error_reason",
]


async def parse_upload(
    file: UploadFile,
) -> tuple[list[dict[str, Any]], SupportedFormat]:
    extension = file.filename.rsplit(".", 1)[-1].lower() if file.filename else ""
    content = await file.read()

    if extension == "csv":
        return parse_csv(content.decode("utf-8")), "csv"
    if extension == "json":
        return parse_json(content.decode("utf-8")), "json"

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Unsupported file type. Upload a .csv or .json file.",
    )


def parse_csv(content: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(content))
    return [dict(row) for row in reader]


def parse_json(content: str) -> list[dict[str, Any]]:
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Malformed JSON payload.",
        ) from exc

    if not isinstance(payload, list):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="JSON input must be an array of records.",
        )
    normalized: list[dict[str, Any]] = []
    for item in payload:
        if isinstance(item, dict):
            normalized.append(item)
        else:
            normalized.append({"first_name": None, "last_name": None, "email": None})
    return normalized


def validate_json_records(records: list[InputProfileRecord]) -> list[dict[str, Any]]:
    return [record.model_dump() for record in records]


def render_json_response(response: JsonProcessingResponse) -> bytes:
    return response.model_dump_json(indent=2).encode("utf-8")


def render_csv_response(records: list[OutputProfileRecord]) -> bytes:
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=CSV_HEADERS)
    writer.writeheader()
    for record in records:
        writer.writerow(record.model_dump())
    return output.getvalue().encode("utf-8")
