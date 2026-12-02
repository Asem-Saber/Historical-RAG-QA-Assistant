import re
import uuid
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

CHUNK_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_DNS, "quire.ingestion")

SENTINEL_RE = re.compile(r"<!--e:(\d+)-->")


def sentinel(eid: int) -> str:
    return f"<!--e:{eid}-->"


def strip_sentinels(text: str) -> str:
    return SENTINEL_RE.sub("", text)


class ElementKind(StrEnum):
    HEADING = "heading"
    TEXT = "text"
    LIST = "list"
    TABLE = "table"
    PICTURE = "picture"
    CODE = "code"
    FORMULA = "formula"


class ChunkKind(StrEnum):
    TEXT = "text"
    TABLE = "table"
    PICTURE = "picture"


ATOMIC_KINDS: frozenset[ElementKind] = frozenset({ElementKind.TABLE, ElementKind.PICTURE})

BODY_KINDS: frozenset[ElementKind] = frozenset(
    {
        ElementKind.TEXT,
        ElementKind.LIST,
        ElementKind.TABLE,
        ElementKind.CODE,
        ElementKind.FORMULA,
    }
)


@dataclass(slots=True)
class Element:
    eid: int
    self_ref: str
    kind: ElementKind
    label: str
    level: int | None = None
    pages: list[int] = field(default_factory=list)
    bbox: list[float] | None = None
    text: str = ""
    caption: str | None = None
    description: str | None = None
    image_path: str | None = None
    table_html: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Element":
        return cls(
            eid=data["eid"],
            self_ref=data["self_ref"],
            kind=ElementKind(data["kind"]),
            label=data["label"],
            level=data.get("level"),
            pages=data.get("pages") or [],
            bbox=data.get("bbox"),
            text=data.get("text", ""),
            caption=data.get("caption"),
            description=data.get("description"),
            image_path=data.get("image_path"),
            table_html=data.get("table_html"),
        )


@dataclass(slots=True)
class ParsedDoc:
    document_id: str
    user_id: str
    content_hash: str
    source: str
    n_pages: int
    rtl: bool
    markdown: str
    elements: list[Element] = field(default_factory=list)

    def by_eid(self) -> dict[int, Element]:
        return {element.eid: element for element in self.elements}

    def meta(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("markdown")
        data.pop("elements")
        return data

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ParsedDoc":
        return cls(
            document_id=data["document_id"],
            user_id=data["user_id"],
            content_hash=data["content_hash"],
            source=data["source"],
            n_pages=data["n_pages"],
            rtl=data["rtl"],
            markdown=data["markdown"],
            elements=[Element.from_dict(e) for e in data.get("elements") or []],
        )


@dataclass(slots=True)
class Chunk:
    document_id: str
    user_id: str
    index: int
    kind: ChunkKind
    text: str
    raw_text: str
    heading_path: list[str] = field(default_factory=list)
    pages: list[int] = field(default_factory=list)
    bbox: list[float] | None = None
    element_refs: list[str] = field(default_factory=list)
    n_tokens: int = 0
    prev_id: str | None = None
    next_id: str | None = None
    image_path: str | None = None
    table_html: str | None = None

    @property
    def point_id(self) -> str:
        return str(uuid.uuid5(CHUNK_NAMESPACE, f"{self.document_id}:{self.index}"))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_payload(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "document_id": self.document_id,
            "content": self.text,
            "content_type": str(self.kind),
            "heading_path": self.heading_path,
            "pages": self.pages,
            "page_number": self.pages[0] if self.pages else None,
            "bbox": self.bbox,
            "element_refs": self.element_refs,
            "n_tokens": self.n_tokens,
            "prev_id": self.prev_id,
            "next_id": self.next_id,
            "table_html": self.table_html,
            "image_path": self.image_path,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Chunk":
        return cls(
            document_id=data["document_id"],
            user_id=data["user_id"],
            index=data["index"],
            kind=ChunkKind(data["kind"]),
            text=data["text"],
            raw_text=data["raw_text"],
            heading_path=data.get("heading_path") or [],
            pages=data.get("pages") or [],
            bbox=data.get("bbox"),
            element_refs=data.get("element_refs") or [],
            n_tokens=data.get("n_tokens", 0),
            prev_id=data.get("prev_id"),
            next_id=data.get("next_id"),
            image_path=data.get("image_path"),
            table_html=data.get("table_html"),
        )
