from fastapi import FastAPI
from sqlalchemy import text

from app.api.routes.auth import router as auth_router
from app.api.routes.projects import router as projects_router
from app.api.routes.project_invitations import router as project_invitations_router
from app.api.routes.profiles import router as profiles_router
from app.api.routes.entity_reviews import router as entity_reviews_router
from app.api.routes.entities import router as entities_router
from app.api.routes.documents import router as documents_router
from app.db.session import SessionLocal

app = FastAPI(title="AppAnonym API")
app.include_router(auth_router)
app.include_router(projects_router)
app.include_router(project_invitations_router)
app.include_router(profiles_router)
app.include_router(entities_router)
app.include_router(entity_reviews_router)
app.include_router(documents_router)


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
