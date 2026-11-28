from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from app.core.logging import configure_logging
from app.api.v1 import documents, jobs
from app.db.database import engine
from sqlalchemy import text


configure_logging()


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield


app = FastAPI(
    title="PDF Research RAG Ingestion API",
    version="1.0.0",
    lifespan=lifespan,
)
app.include_router(documents.router, prefix="/api/v1/documents", tags=["documents"])
app.include_router(jobs.router, prefix="/api/v1/jobs", tags=["jobs"])

app.openapi_version = "3.0.3"


def custom_openapi() -> dict[str, Any]:
    if app.openapi_schema:
        return app.openapi_schema

    schema = get_openapi(
        title=app.title,
        version=app.version,
        openapi_version=app.openapi_version,
        routes=app.routes,
    )
    request_body = schema["paths"]["/api/v1/documents/upload"]["post"]["requestBody"]
    body_schema_ref = request_body["content"]["multipart/form-data"]["schema"]["$ref"]
    body_schema_name = body_schema_ref.rsplit("/", 1)[-1]
    schema["components"]["schemas"][body_schema_name]["properties"]["files"]["items"] = {
        "type": "string",
        "format": "binary",
    }

    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = custom_openapi


@app.get("/health")
def health() -> dict[str, str]:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ok"}
