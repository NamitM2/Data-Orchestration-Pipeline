from __future__ import annotations

from contextlib import asynccontextmanager
from io import BytesIO

from fastapi import Depends, FastAPI, File, Query, UploadFile
from fastapi.responses import StreamingResponse

from app.auth import (
    JWTAuthenticationMiddleware,
    authenticate_user,
    create_access_token,
    require_processing_scope,
)
from app.config import get_settings
from app.models import (
    InputProfileRecord,
    JsonProcessingResponse,
    TokenRequest,
    TokenResponse,
    User,
)
from app.parsers import (
    parse_upload,
    render_csv_response,
    render_json_response,
    validate_json_records,
)
from app.persistence import (
    SqlAlchemyDeadLetterRepository,
    build_dead_letter_repository,
)
from app.services.enrichment import ProfileEnrichmentService


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    repository = build_dead_letter_repository(settings.database_url)
    if isinstance(repository, SqlAlchemyDeadLetterRepository):
        await repository.initialize()
    app.state.enrichment_service = ProfileEnrichmentService(repository)
    yield


app = FastAPI(
    title="Data Orchestration Pipeline",
    version="0.1.0",
    description=(
        "Upload CSV or JSON files for profile enrichment. "
        "Expected input keys and CSV headers: first_name, last_name, email."
    ),
    lifespan=lifespan,
)
app.add_middleware(JWTAuthenticationMiddleware)


def get_enrichment_service() -> ProfileEnrichmentService:
    return app.state.enrichment_service


@app.get("/health")
async def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/token", response_model=TokenResponse, tags=["auth"])
async def issue_token(payload: TokenRequest) -> TokenResponse:
    user = authenticate_user(payload.username, payload.password)
    if user is None:
        from fastapi import HTTPException, status

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    return create_access_token(user, get_settings())


@app.post(
    "/process/upload",
    response_class=StreamingResponse,
    tags=["processing"],
    summary="Process an uploaded CSV or JSON file",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {
                            "file": {
                                "type": "string",
                                "format": "binary",
                                "description": (
                                    "CSV or JSON file with headers / keys: "
                                    "first_name, last_name, email"
                                ),
                            }
                        },
                    }
                }
            },
        }
    },
)
async def process_upload(
    file: UploadFile = File(...),
    output_format: str | None = Query(
        default=None,
        description="Optional override for the response format: csv or json.",
    ),
    _: User = Depends(require_processing_scope),
    service: ProfileEnrichmentService = Depends(get_enrichment_service),
):
    records, detected_format = await parse_upload(file)
    result = await service.enrich(records)
    response_format = (output_format or detected_format).lower()

    if response_format == "csv":
        content = render_csv_response(result.records)
        media_type = "text/csv"
        filename = "enriched_profiles.csv"
    else:
        content = render_json_response(result)
        media_type = "application/json"
        filename = "enriched_profiles.json"

    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Manifest-Total-Records": str(result.manifest.total_records),
        "X-Manifest-Processed-Records": str(result.manifest.processed_records),
        "X-Manifest-Dead-Letter-Records": str(result.manifest.dead_letter_records),
        "X-Manifest-Manual-Review-Records": str(result.manifest.manual_review_records),
    }
    return StreamingResponse(BytesIO(content), media_type=media_type, headers=headers)


@app.post(
    "/process/json-records",
    response_model=JsonProcessingResponse,
    tags=["processing"],
    summary="Process JSON records directly",
)
async def process_json_records(
    records: list[InputProfileRecord],
    _: User = Depends(require_processing_scope),
    service: ProfileEnrichmentService = Depends(get_enrichment_service),
) -> JsonProcessingResponse:
    normalized = validate_json_records(records)
    return await service.enrich(normalized)
