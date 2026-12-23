from uuid import UUID

import jwt
from fastapi import FastAPI, Request
from sqlalchemy import text

from app.api.routes.auth import router as auth_router
from app.api.routes.admin_users import router as admin_users_router
from app.api.routes.admin_audit import router as admin_audit_router
from app.api.routes.projects import router as projects_router
from app.api.routes.project_invitations import router as project_invitations_router
from app.api.routes.profiles import router as profiles_router
from app.api.routes.entity_reviews import router as entity_reviews_router
from app.api.routes.entities import router as entities_router
from app.api.routes.documents import router as documents_router
from app.api.routes.document_extraction import router as document_extraction_router
from app.api.routes.document_detection import router as document_detection_router
from app.api.routes.document_anonymization import router as document_anonymization_router
from app.db.session import SessionLocal
from app.core.audit import record_audit
from app.core.security import decode_token
from app.core.settings import get_settings

app = FastAPI(title="AppAnonym API", version="1.0.0")
app.include_router(auth_router)
app.include_router(admin_users_router)
app.include_router(admin_audit_router)
app.include_router(projects_router)
app.include_router(project_invitations_router)
app.include_router(profiles_router)
app.include_router(entities_router)
app.include_router(entity_reviews_router)
app.include_router(documents_router)
app.include_router(document_extraction_router)
app.include_router(document_detection_router)
app.include_router(document_anonymization_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/db-test")
def db_test():
    db = SessionLocal()
    try:
        result = db.execute(text("SELECT 1"))
        return {"database": "ok", "result": result.scalar()}
    finally:
        db.close()

from fastapi.openapi.utils import get_openapi


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema

    schema = get_openapi(
        title=app.title,
        version=app.version,
        routes=app.routes,
    )

    # Keep Swagger UI file inputs working with arrays of UploadFile.
    # FastAPI 0.129.1+ emits contentMediaType for binary uploads, but
    # Swagger UI currently expects the OpenAPI 3.0 format=binary form.
    schema["openapi"] = "3.0.3"
    components = schema.get("components", {}).get("schemas", {})
    for component in components.values():
        for prop in component.get("properties", {}).values():
            if prop.get("contentMediaType") == "application/octet-stream":
                prop.pop("contentMediaType", None)
                prop["format"] = "binary"

            items = prop.get("items")
            if isinstance(items, dict) and items.get("contentMediaType") == "application/octet-stream":
                items.pop("contentMediaType", None)
                items["format"] = "binary"

    app.openapi_schema = schema
    return app.openapi_schema



@app.middleware("http")
async def audit_project_mutations(request: Request, call_next):
    response = await call_next(request)
    if (
        (request.url.path == "/projects" or request.url.path.startswith("/projects/"))
        and (
            request.method in {"POST", "PUT", "PATCH", "DELETE"}
            or (request.method == "GET" and "/anonymized-" in request.url.path)
        )
        and response.status_code < 400
    ):
        authorization = request.headers.get("authorization", "")
        if authorization.lower().startswith("bearer "):
            try:
                claims = decode_token(
                    authorization[7:].strip(),
                    get_settings().jwt_secret,
                    "access",
                )
                subject_id = UUID(claims["sub"])
                actor_id = UUID(claims.get("act", claims["sub"]))
                with SessionLocal.begin() as db:
                    record_audit(
                        db,
                        action="project.api_mutation",
                        actor_id=actor_id,
                        subject_user_id=subject_id,
                        details={
                            "method": request.method,
                            "path": request.url.path,
                            "status_code": response.status_code,
                        },
                        request=request,
                    )
            except (jwt.PyJWTError, KeyError, ValueError, TypeError):
                pass
            except Exception:
                # Audit failures must not turn a completed business action into a failed response.
                pass
    return response


app.openapi = custom_openapi
