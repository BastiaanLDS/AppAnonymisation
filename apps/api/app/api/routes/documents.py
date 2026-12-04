import csv
import hashlib
import io
import re
import uuid
import zipfile
from pathlib import PurePath
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.project_permissions import require_project_role
from app.core.settings import get_settings
from app.db.session import get_db
from app.domain.enums import ArtifactKind, BatchStatus, DocumentStatus
from app.models.batch import Batch
from app.models.document import Document
from app.models.document_artifact import DocumentArtifact
from app.models.project import Project
from app.models.project_member import ProjectMember
from app.schemas.documents import BatchUploadResponse, UploadedDocumentResponse
from app.services.object_storage import delete_original, upload_original

router = APIRouter(prefix="/projects/{project_id}/documents", tags=["documents"])

MAX_FILE_SIZE = 50 * 1024 * 1024
MAX_FILES_PER_BATCH = 10

SUPPORTED_TYPES = {
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".txt": "text/plain",
    ".csv": "text/csv",
}


def _safe_filename(filename: str) -> str:
    name = PurePath(filename.replace("\\", "/")).name
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return name[:200] or "document"


def _validate_content(extension: str, content: bytes) -> None:
    if not content:
        raise HTTPException(status_code=422, detail="Empty files are not allowed")

    if extension == ".xlsx":
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = set(archive.namelist())
                if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                    raise ValueError("Invalid XLSX package")
                if sum(item.file_size for item in archive.infolist()) > 200 * 1024 * 1024:
                    raise ValueError("XLSX package expands beyond the safety limit")
                if archive.testzip() is not None:
                    raise ValueError("Corrupt XLSX package")
        except (zipfile.BadZipFile, ValueError):
            raise HTTPException(status_code=422, detail="Invalid or corrupted XLSX file") from None
        return

    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            decoded = content.decode("cp1252")
        except UnicodeDecodeError:
            raise HTTPException(
                status_code=422,
                detail="TXT and CSV files must use UTF-8 or Windows-1252 encoding",
            ) from None

    if extension == ".csv":
        try:
            reader = csv.reader(io.StringIO(decoded), strict=True)
            next(reader, None)
            for _ in reader:
                pass
        except csv.Error:
            raise HTTPException(status_code=422, detail="Invalid CSV structure") from None


@router.get("", response_model=list[UploadedDocumentResponse])
def list_project_documents(
    project_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("viewer"))],
    db: Annotated[Session, Depends(get_db)],
) -> list[UploadedDocumentResponse]:
    """List active documents in a project for its members."""
    documents = db.scalars(
        select(Document)
        .where(
            Document.project_id == project_id,
            Document.deleted_at.is_(None),
        )
        .order_by(Document.created_at.desc(), Document.id)
    ).all()
    return [
        UploadedDocumentResponse(
            id=document.id,
            original_filename=document.original_filename,
            mime_type=document.mime_type,
            size_bytes=document.size_bytes,
            checksum_sha256=document.checksum_sha256,
            status=document.status,
            created_at=document.created_at,
        )
        for document in documents
    ]


@router.post(
    "/upload",
    response_model=BatchUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_project_documents(
    project_id: UUID,
    membership: Annotated[ProjectMember, Depends(require_project_role("editor"))],
    db: Annotated[Session, Depends(get_db)],
    files: Annotated[list[UploadFile], File(description="XLSX, TXT or CSV files")],
) -> BatchUploadResponse:
    if not files:
        raise HTTPException(status_code=422, detail="At least one file is required")
    if len(files) > MAX_FILES_PER_BATCH:
        raise HTTPException(
            status_code=422,
            detail=f"A batch cannot contain more than {MAX_FILES_PER_BATCH} files",
        )

    project = db.get(Project, project_id)
    if project is None or project.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Project not found")

    profile = project.profile
    prepared = []
    checksums = set()

    for uploaded in files:
        original_name = uploaded.filename or ""
        extension = PurePath(original_name.lower().replace("\\", "/")).suffix
        if extension not in SUPPORTED_TYPES:
            raise HTTPException(
                status_code=415,
                detail=f"Unsupported file type: {extension or 'no extension'}. Allowed: .xlsx, .txt, .csv",
            )
        safe_name = _safe_filename(original_name)
        content = await uploaded.read(MAX_FILE_SIZE + 1)
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail=f"{safe_name} exceeds the 50 MB per-file limit",
            )
        _validate_content(extension, content)
        checksum = hashlib.sha256(content).hexdigest()
        if checksum in checksums:
            raise HTTPException(status_code=409, detail="Duplicate file in this upload batch")
        checksums.add(checksum)
        existing = db.scalar(
            select(Document.id).where(
                Document.project_id == project_id,
                Document.checksum_sha256 == checksum,
                Document.deleted_at.is_(None),
            )
        )
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail=f"{safe_name} has already been imported into this project",
            )
        prepared.append((safe_name, SUPPORTED_TYPES[extension], content, checksum))

    batch = Batch(
        project_id=project_id,
        status=BatchStatus.PENDING,
        document_count=len(prepared),
        created_by=membership.user_id,
    )
    db.add(batch)
    db.flush()

    uploaded_keys = []
    documents = []
    try:
        for filename, mime_type, content, checksum in prepared:
            document_id = uuid.uuid4()
            storage_key = f"projects/{project_id}/documents/{document_id}/original/{filename}"
            upload_original(storage_key, content, mime_type)
            uploaded_keys.append(storage_key)

            document = Document(
                id=document_id,
                project_id=project_id,
                batch_id=batch.id,
                original_filename=filename,
                mime_type=mime_type,
                size_bytes=len(content),
                checksum_sha256=checksum,
                profile_id=profile.id,
                profile_version=profile.version,
                uploaded_by=membership.user_id,
                status=DocumentStatus.UPLOADED,
            )
            db.add(document)
            db.add(
                DocumentArtifact(
                    document_id=document_id,
                    kind=ArtifactKind.ORIGINAL,
                    storage_key=storage_key,
                    checksum_sha256=checksum,
                    size_bytes=len(content),
                )
            )
            documents.append(document)

        db.commit()
        for document in documents:
            db.refresh(document)
        return BatchUploadResponse(
            batch_id=batch.id,
            status=batch.status,
            document_count=len(documents),
            documents=[
                UploadedDocumentResponse(
                    id=document.id,
                    original_filename=document.original_filename,
                    mime_type=document.mime_type,
                    size_bytes=document.size_bytes,
                    checksum_sha256=document.checksum_sha256,
                    status=document.status,
                    created_at=document.created_at,
                )
                for document in documents
            ],
        )
    except Exception:
        db.rollback()
        for storage_key in uploaded_keys:
            try:
                delete_original(storage_key)
            except Exception:
                pass
        raise
