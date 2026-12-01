import hashlib
import logging
import re
from io import BytesIO
from pathlib import Path

import pymupdf
from docling.datamodel.base_models import DocumentStream
from docling_core.types.doc import (
    CodeItem,
    DocItem,
    DocItemLabel,
    FormulaItem,
    ListItem,
    PictureItem,
    SectionHeaderItem,
    TableItem,
    TextItem,
    TitleItem,
)
from docling_core.types.doc.document import DoclingDocument

from src.core.config import MAX_PDF_PAGES, MAX_UPLOAD_BYTES
from src.ingestion.converter import DECORATIVE_MARKER, get_converter
from src.ingestion.elements import (
    BODY_KINDS,
    Element,
    ElementKind,
    ParsedDoc,
    sentinel,
)
from src.ingestion.text_cleaner import fix_arabic_digit_runs, is_rtl, normalize_text

log = logging.getLogger(__name__)

PDF_MIME = "application/pdf"
PDF_MAGIC = b"%PDF-"
RTL_SAMPLE_PAGES = 3

SKIPPED_LABELS = {
    DocItemLabel.CAPTION,
    DocItemLabel.PAGE_HEADER,
    DocItemLabel.PAGE_FOOTER,
}


class UnsupportedDocument(Exception):
    pass


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def inspect_pdf(data: bytes) -> tuple[int, bool]:
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        pages = doc.page_count
        sample = "\n".join(
            doc.load_page(i).get_text() for i in range(min(RTL_SAMPLE_PAGES, pages))
        )
    return pages, is_rtl(sample)


def validate(data: bytes, name: str) -> tuple[int, bool]:
    if not data:
        raise UnsupportedDocument(f"{name} is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UnsupportedDocument(
            f"{name} is {len(data) / 1e6:.1f} MB, over the "
            f"{MAX_UPLOAD_BYTES / 1e6:.0f} MB limit."
        )
    if not data.startswith(PDF_MAGIC):
        raise UnsupportedDocument(f"{name} is not a PDF. Only PDF is supported right now.")

    try:
        pages, rtl = inspect_pdf(data)
    except Exception as exc:
        raise UnsupportedDocument(f"{name} could not be opened: {exc}") from exc

    if pages > MAX_PDF_PAGES:
        raise UnsupportedDocument(f"{name} has {pages} pages, over the {MAX_PDF_PAGES} limit.")
    return pages, rtl


def _pages_of(item: DocItem) -> list[int]:
    return sorted({p.page_no for p in item.prov})


def _bbox_of(item: DocItem) -> list[float] | None:
    if not item.prov:
        return None
    box = item.prov[0].bbox
    return [box.l, box.t, box.r, box.b]


def _picture_description(item: PictureItem) -> str | None:
    text = None
    for annotation in getattr(item, "annotations", None) or []:
        candidate = getattr(annotation, "text", None)
        if candidate and str(candidate).strip():
            text = str(candidate).strip()
            break

    if text is None:
        meta = getattr(item, "meta", None)
        description = getattr(meta, "description", None) if meta else None
        candidate = getattr(description, "text", None) if description else None
        text = candidate.strip() if candidate else None

    if not text:
        return None
    if text.strip().rstrip(".").upper() == DECORATIVE_MARKER:
        return None
    return text


def _table_shape(item: TableItem) -> tuple[int, int]:
    data = getattr(item, "data", None)
    return int(getattr(data, "num_rows", 0) or 0), int(getattr(data, "num_cols", 0) or 0)


class MarkdownBuilder:
    def __init__(self, doc: DoclingDocument, assets_dir: Path | None, rtl: bool, fix_digits: bool):
        self.doc = doc
        self.assets_dir = assets_dir
        self.rtl = rtl
        self.fix_digits = fix_digits
        self.blocks: list[str] = []
        self.elements: list[Element] = []
        self._next_eid = 0
        self._n_tables = 0
        self._n_pictures = 0

    def clean(self, raw: str) -> str:
        text = normalize_text(raw)
        return fix_arabic_digit_runs(text) if self.fix_digits else text

    def _add(self, item: DocItem, kind: ElementKind, markdown: str, **fields) -> None:
        eid = self._next_eid
        self._next_eid += 1
        self.elements.append(
            Element(
                eid=eid,
                self_ref=item.self_ref,
                kind=kind,
                label=str(item.label),
                pages=_pages_of(item),
                bbox=_bbox_of(item),
                **fields,
            )
        )
        if kind is ElementKind.HEADING:
            self.blocks.append(markdown)
        else:
            self.blocks.append(f"{sentinel(eid)}\n{markdown}")

    def add_heading(self, item: TextItem, level: int) -> None:
        text = self.clean(getattr(item, "text", ""))
        if text:
            prefix = "#" * max(1, min(level, 6))
            self._add(item, ElementKind.HEADING, f"{prefix} {text}", level=level, text=text)

    def add_text(self, item: TextItem, kind: ElementKind = ElementKind.TEXT) -> None:
        text = self.clean(getattr(item, "text", ""))
        if text:
            self._add(item, kind, text, text=text)

    def add_list_item(self, item: ListItem) -> None:
        text = self.clean(getattr(item, "text", ""))
        if text:
            marker = f"{item.marker} " if getattr(item, "enumerated", False) else "- "
            self._add(item, ElementKind.LIST, f"{marker}{text}", text=text)

    def add_code(self, item: CodeItem) -> None:
        text = self.clean(getattr(item, "text", ""))
        if not text:
            return
        language = str(getattr(item, "code_language", "") or "")
        language = "" if language.lower() in {"", "unknown"} else language
        self._add(item, ElementKind.CODE, f"```{language}\n{text}\n```", text=text)

    def add_formula(self, item: FormulaItem) -> None:
        text = self.clean(getattr(item, "text", ""))
        if text:
            self._add(item, ElementKind.FORMULA, f"$$\n{text}\n$$", text=text)

    def add_table(self, item: TableItem) -> None:
        rows, cols = _table_shape(item)
        markdown = self.clean(item.export_to_markdown(doc=self.doc))
        if not markdown:
            return

        if rows <= 1 or cols <= 1:
            text = self.clean(re.sub(r"[|\-\s]{3,}", " ", markdown.replace("|", " ")))
            if text:
                self._add(item, ElementKind.TEXT, text, text=text)
            return

        self._n_tables += 1
        caption = self.clean(item.caption_text(self.doc)) or None
        try:
            html = item.export_to_html(doc=self.doc)
        except Exception:
            html = None

        self._add(
            item,
            ElementKind.TABLE,
            markdown,
            text=markdown,
            caption=caption,
            table_html=html,
        )

    def add_picture(self, item: PictureItem) -> None:
        self._n_pictures += 1
        index = self._n_pictures
        caption = self.clean(item.caption_text(self.doc)) or None
        description = _picture_description(item)

        relative: str | None = None
        if self.assets_dir is not None:
            try:
                image = item.get_image(self.doc)
            except Exception:
                image = None
            if image is not None:
                images_dir = self.assets_dir / "images"
                images_dir.mkdir(parents=True, exist_ok=True)
                image.save(images_dir / f"picture-{index}.png", "PNG")
                relative = f"images/picture-{index}.png"

        lines = [f"![picture-{index}]({relative or ''})"]
        if caption:
            lines.append(f"**{caption}**")
        if description:
            lines.append(f"*{description}*")

        self._add(
            item,
            ElementKind.PICTURE,
            "\n\n".join(lines),
            text=description or caption or "",
            caption=caption,
            description=description,
            image_path=relative,
        )

    def markdown(self) -> str:
        return "\n\n".join(self.blocks) + "\n"


def build_elements(
    doc: DoclingDocument,
    assets_dir: Path | None = None,
    rtl: bool = False,
    fix_digits: bool = False,
) -> MarkdownBuilder:
    builder = MarkdownBuilder(doc, assets_dir, rtl, fix_digits)

    for item, _level in doc.iterate_items(with_groups=False):
        if not isinstance(item, DocItem) or item.label in SKIPPED_LABELS:
            continue
        if isinstance(item, TitleItem):
            builder.add_heading(item, 1)
        elif isinstance(item, SectionHeaderItem):
            builder.add_heading(item, getattr(item, "level", 1) + 1)
        elif isinstance(item, TableItem):
            builder.add_table(item)
        elif isinstance(item, PictureItem):
            builder.add_picture(item)
        elif isinstance(item, CodeItem):
            builder.add_code(item)
        elif isinstance(item, FormulaItem):
            builder.add_formula(item)
        elif isinstance(item, ListItem):
            builder.add_list_item(item)
        elif isinstance(item, TextItem):
            builder.add_text(item)

    return builder


def parse(
    data: bytes,
    source: str,
    document_id: str,
    user_id: str,
    assets_dir: Path | None = None,
    rtl: bool | None = None,
    fix_digits: bool = False,
    describe_pictures: bool | None = None,
) -> ParsedDoc:
    pages, detected_rtl = validate(data, source)
    rtl = detected_rtl if rtl is None else rtl

    converter = get_converter(rtl=rtl, describe_pictures=describe_pictures)
    stream = DocumentStream(name=source, stream=BytesIO(data))

    try:
        doc = converter.convert(stream).document
    except Exception as exc:
        raise UnsupportedDocument(f"{source} could not be parsed: {exc}") from exc

    builder = build_elements(doc, assets_dir, rtl, fix_digits)

    if not any(e.kind in BODY_KINDS and e.text for e in builder.elements):
        raise UnsupportedDocument(
            f"{source} produced no body text. If it is a scan, enable OCR."
        )

    return ParsedDoc(
        document_id=document_id,
        user_id=user_id,
        content_hash=content_hash(data),
        source=source,
        n_pages=len(doc.pages) or pages,
        rtl=rtl,
        markdown=builder.markdown(),
        elements=builder.elements,
    )
