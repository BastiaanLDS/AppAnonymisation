from enum import StrEnum


class ProjectStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class TermKind(StrEnum):
    ALLOW = "allow"
    DENY = "deny"


class BatchStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    REVIEW = "review"
    COMPLETED = "completed"
    FAILED = "failed"


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    QUEUED = "queued"
    NORMALIZING = "normalizing"
    EXTRACTING = "extracting"
    DETECTING = "detecting"
    ENRICHING = "enriching"
    IN_REVIEW = "in_review"
    APPLYING = "applying"
    COMPLETED = "completed"
    FAILED = "failed"


class OriginKind(StrEnum):
    BORN_DIGITAL = "born_digital"
    SCANNED = "scanned"
    MIXED = "mixed"


class ArtifactKind(StrEnum):
    ORIGINAL = "original"
    NORMALIZED_PDF = "normalized_pdf"
    TEXT = "text"
    PREVIEW = "preview"
    ANONYMIZED_PDF = "anonymized_pdf"
    ANONYMIZED_DOCX = "anonymized_docx"
    ANONYMIZED_TEXT = "anonymized_text"
    ANONYMIZED_CSV = "anonymized_csv"
    ANONYMIZED_XLSX = "anonymized_xlsx"


class EntitySource(StrEnum):
    PRESIDIO = "presidio"
    SPACY = "spacy"
    REGEX = "regex"
    LLM = "llm"
    MANUAL = "manual"
    DENY_LIST = "deny_list"


class EntityStatus(StrEnum):
    SUGGESTED = "suggested"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    EDITED = "edited"


class AnonymizationStrategy(StrEnum):
    REDACT = "redact"
    PSEUDONYMIZE = "pseudonymize"
    MASK = "mask"
    GENERALIZE = "generalize"


class JobType(StrEnum):
    PIPELINE = "pipeline"
    NORMALIZE = "normalize"
    EXTRACT = "extract"
    DETECT = "detect"
    ENRICH = "enrich"
    APPLY = "apply"


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
