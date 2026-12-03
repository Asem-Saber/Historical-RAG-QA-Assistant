from dataclasses import dataclass

WORKFLOW_ID_PREFIX = "ingest"


def workflow_id(document_id: str) -> str:
    return f"{WORKFLOW_ID_PREFIX}-{document_id}"


@dataclass
class IngestParams:
    document_id: str
    user_id: str
    storage_uri: str
    filename: str
    rtl: bool | None = None
    fix_digits: bool = False
    describe_pictures: bool | None = None


@dataclass
class StatusParams:
    document_id: str
    status: str
    chunk_count: int | None = None
    error_message: str | None = None


@dataclass
class ParseParams:
    document_id: str
    user_id: str
    storage_uri: str
    filename: str
    rtl: bool | None = None
    fix_digits: bool = False
    describe_pictures: bool | None = None


@dataclass
class ParseResult:
    parsed_uri: str
    n_pages: int
    n_elements: int
    rtl: bool


@dataclass
class ChunkParams:
    document_id: str
    user_id: str
    parsed_uri: str


@dataclass
class ChunkResult:
    chunks_uri: str
    n_chunks: int


@dataclass
class IndexParams:
    document_id: str
    user_id: str
    chunks_uri: str


@dataclass
class IndexResult:
    indexed: int


@dataclass
class SagaParams:
    document_id: str
    user_id: str
    error: str


@dataclass
class IngestResult:
    document_id: str
    status: str
    n_pages: int
    n_chunks: int
    indexed: int
