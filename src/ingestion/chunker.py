import re
from functools import lru_cache

from src.core.config import (
    CHUNK_OVERLAP_TOKENS,
    CHUNK_TOKENS,
    MIN_CHUNK_CHARS,
    TOKENIZER,
)
from src.ingestion.elements import (
    ATOMIC_KINDS,
    SENTINEL_RE,
    Chunk,
    ChunkKind,
    Element,
    ElementKind,
    ParsedDoc,
    sentinel,
    strip_sentinels,
)

KIND_MAP = {
    ElementKind.TABLE: ChunkKind.TABLE,
    ElementKind.PICTURE: ChunkKind.PICTURE,
}

HEADING_RE = re.compile(r"^(#{1,6})\s+(\S.*)$")
FENCE_RE = re.compile(r"^\s*```")

SEPARATORS = ("\n\n", "\n", ". ", " ", "")


@lru_cache(maxsize=1)
def _encoding():
    import tiktoken

    return tiktoken.get_encoding(TOKENIZER)


def count_tokens(text: str) -> int:
    return len(_encoding().encode(text, disallowed_special=()))


def split_on_headings(markdown: str) -> list[tuple[list[str], str]]:
    sections: list[tuple[list[str], str]] = []
    stack: dict[int, str] = {}
    buffer: list[str] = []
    in_fence = False

    def flush() -> None:
        content = "\n".join(buffer).strip()
        if content:
            sections.append(([stack[lv] for lv in sorted(stack)], content))
        buffer.clear()

    for line in markdown.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            buffer.append(line)
            continue

        match = None if in_fence else HEADING_RE.match(line)
        if match:
            flush()
            level = len(match.group(1))
            stack = {lv: title for lv, title in stack.items() if lv < level}
            stack[level] = match.group(2).strip()
        else:
            buffer.append(line)

    flush()
    return sections


def _split_recursive(text: str, max_tokens: int, separators: tuple[str, ...]) -> list[str]:
    if count_tokens(text) <= max_tokens:
        return [text] if text.strip() else []
    if not separators:
        return [text]

    separator, rest = separators[0], separators[1:]
    if separator == "":
        return _hard_split(text, max_tokens)
    if separator not in text:
        return _split_recursive(text, max_tokens, rest)

    parts = text.split(separator)
    out: list[str] = []
    for index, part in enumerate(parts):
        piece = part + (separator if index < len(parts) - 1 else "")
        if count_tokens(piece) <= max_tokens:
            if piece.strip():
                out.append(piece)
        else:
            out.extend(_split_recursive(piece, max_tokens, rest))
    return out


def _hard_split(text: str, max_tokens: int) -> list[str]:
    encoding = _encoding()
    ids = encoding.encode(text, disallowed_special=())
    return [encoding.decode(ids[i : i + max_tokens]) for i in range(0, len(ids), max_tokens)]


def _overlap_tail(buffer: list[str], overlap_tokens: int) -> tuple[list[str], int]:
    if overlap_tokens <= 0:
        return [], 0
    tail: list[str] = []
    total = 0
    for piece in reversed(buffer):
        n = count_tokens(piece)
        if total + n > overlap_tokens:
            break
        tail.insert(0, piece)
        total += n
    return tail, total


def _merge(pieces: list[str], max_tokens: int, overlap_tokens: int) -> list[str]:
    chunks: list[str] = []
    buffer: list[str] = []
    used = 0

    for piece in pieces:
        n = count_tokens(piece)
        if buffer and used + n > max_tokens:
            chunks.append("".join(buffer))
            buffer, used = _overlap_tail(buffer, overlap_tokens)
        buffer.append(piece)
        used += n

    if buffer:
        chunks.append("".join(buffer))
    return [c for c in chunks if c.strip()]


def split_text(
    text: str,
    max_tokens: int = CHUNK_TOKENS,
    overlap_tokens: int = CHUNK_OVERLAP_TOKENS,
    separators: tuple[str, ...] = SEPARATORS,
) -> list[str]:
    if not text or not text.strip():
        return []
    if overlap_tokens >= max_tokens:
        raise ValueError("overlap_tokens must be smaller than max_tokens")
    return _merge(_split_recursive(text, max_tokens, separators), max_tokens, overlap_tokens)


def _clean(text: str) -> str:
    text = strip_sentinels(text)
    if "<!--e" in text:
        raise RuntimeError(f"sentinel split mid-comment: {text[:80]!r}")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _split_on_sentinels(content: str) -> list[tuple[int | None, str]]:
    parts = SENTINEL_RE.split(content)
    blocks: list[tuple[int | None, str]] = []
    if parts[0].strip():
        blocks.append((None, parts[0]))
    for eid, body in zip(parts[1::2], parts[2::2]):
        blocks.append((int(eid), body))
    return blocks


def _is_retrievable(element: Element) -> bool:
    if element.kind is ElementKind.PICTURE:
        return bool(element.caption or element.description)
    return True


def _union_bbox(elements: list[Element]) -> list[float] | None:
    boxes = [e.bbox for e in elements if e.bbox]
    if not boxes:
        return None
    return [
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    ]


class MarkdownChunker:
    def __init__(
        self,
        max_tokens: int = CHUNK_TOKENS,
        overlap_tokens: int = CHUNK_OVERLAP_TOKENS,
        min_chars: int = MIN_CHUNK_CHARS,
    ) -> None:
        self.max_tokens = max_tokens
        self.overlap_tokens = overlap_tokens
        self.min_chars = min_chars

    def chunk(self, parsed: ParsedDoc) -> list[Chunk]:
        elements = parsed.by_eid()
        drafts: list[tuple[ChunkKind, str, list[str], list[Element]]] = []

        for heading_path, content in split_on_headings(parsed.markdown):
            run: list[tuple[int, str]] = []

            for eid, body in _split_on_sentinels(content):
                element = elements.get(eid) if eid is not None else None

                if element is not None and element.kind in ATOMIC_KINDS:
                    drafts.extend(self._flush(run, heading_path, elements))
                    run = []
                    if _is_retrievable(element):
                        drafts.append(
                            (KIND_MAP[element.kind], _clean(body), heading_path, [element])
                        )
                elif eid is not None:
                    run.append((eid, body))

            drafts.extend(self._flush(run, heading_path, elements))

        return self._finalise(drafts, parsed)

    def _flush(
        self,
        run: list[tuple[int, str]],
        heading_path: list[str],
        elements: dict[int, Element],
    ) -> list[tuple[ChunkKind, str, list[str], list[Element]]]:
        if not run:
            return []

        annotated = "\n\n".join(f"{sentinel(eid)}\n{body.strip()}" for eid, body in run)
        out = []
        carried: list[Element] = []

        for piece in split_text(annotated, self.max_tokens, self.overlap_tokens):
            eids = [int(m) for m in SENTINEL_RE.findall(piece)]
            piece_elements = [elements[e] for e in eids if e in elements]
            if piece_elements:
                carried = piece_elements
            else:
                piece_elements = carried[-1:]

            text = _clean(piece)
            if len(text) < self.min_chars:
                continue
            out.append((ChunkKind.TEXT, text, heading_path, piece_elements))
        return out

    def _finalise(self, drafts, parsed: ParsedDoc) -> list[Chunk]:
        chunks: list[Chunk] = []

        for index, (kind, raw_text, heading_path, elements) in enumerate(
            [d for d in drafts if d[1]]
        ):
            prefix = " > ".join(heading_path)
            text = f"{prefix}\n\n{raw_text}" if prefix else raw_text
            chunks.append(
                Chunk(
                    document_id=parsed.document_id,
                    user_id=parsed.user_id,
                    index=index,
                    kind=kind,
                    text=text,
                    raw_text=raw_text,
                    heading_path=list(heading_path),
                    pages=sorted({p for e in elements for p in e.pages}),
                    bbox=_union_bbox(elements),
                    element_refs=[e.self_ref for e in elements],
                    n_tokens=count_tokens(text),
                    image_path=next((e.image_path for e in elements if e.image_path), None),
                    table_html=next((e.table_html for e in elements if e.table_html), None),
                )
            )

        for i, chunk in enumerate(chunks):
            chunk.prev_id = chunks[i - 1].point_id if i else None
            chunk.next_id = chunks[i + 1].point_id if i + 1 < len(chunks) else None
        return chunks


def chunk_document(parsed: ParsedDoc, **kwargs) -> list[Chunk]:
    return MarkdownChunker(**kwargs).chunk(parsed)
