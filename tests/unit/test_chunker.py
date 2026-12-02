from src.ingestion.chunker import (
    MarkdownChunker,
    count_tokens,
    split_on_headings,
    split_text,
)
from src.ingestion.elements import (
    Chunk,
    ChunkKind,
    Element,
    ElementKind,
    ParsedDoc,
    sentinel,
)

DOC_ID = "doc1"
USER_ID = "user1"


def element(eid, kind, text, page=1, **kwargs):
    return Element(
        eid=eid,
        self_ref=f"#/texts/{eid}",
        kind=kind,
        label=str(kind),
        pages=[page],
        bbox=[0.0, 0.0, 100.0, 50.0],
        text=text,
        **kwargs,
    )


def parsed(markdown, elements, rtl=False):
    return ParsedDoc(
        document_id=DOC_ID,
        user_id=USER_ID,
        content_hash="a" * 64,
        source="sample.pdf",
        n_pages=1,
        rtl=rtl,
        markdown=markdown,
        elements=elements,
    )


def test_split_on_headings_builds_a_breadcrumb_stack():
    markdown = "# Title\n\nintro\n\n## Section A\n\nbody a\n\n### Sub\n\nbody sub\n\n## Section B\n\nbody b"
    sections = split_on_headings(markdown)
    paths = [path for path, _ in sections]

    assert paths == [
        ["Title"],
        ["Title", "Section A"],
        ["Title", "Section A", "Sub"],
        ["Title", "Section B"],
    ]


def test_headings_inside_a_code_fence_are_not_headings():
    markdown = "# Real\n\n```\n# not a heading\n```\n"
    assert [path for path, _ in split_on_headings(markdown)] == [["Real"]]


def test_split_text_respects_the_token_budget():
    text = " ".join(f"word{i}" for i in range(2000))
    pieces = split_text(text, max_tokens=100, overlap_tokens=10)

    assert len(pieces) > 1
    assert all(count_tokens(p) <= 100 for p in pieces)


def test_split_text_prefers_paragraph_boundaries():
    text = "First para.\n\nSecond para.\n\nThird para."
    assert split_text(text, max_tokens=4, overlap_tokens=0) == [
        "First para.\n\n",
        "Second para.\n\n",
        "Third para.",
    ]


def test_unbreakable_run_is_hard_split_on_tokens():
    pieces = split_text("x" * 2000, max_tokens=50, overlap_tokens=0)
    assert all(count_tokens(p) <= 50 for p in pieces)
    assert "".join(pieces) == "x" * 2000


def test_text_run_carries_heading_path_and_pages():
    elements = [element(0, ElementKind.TEXT, "Body text about attention.", page=3)]
    doc = parsed(f"# Paper\n\n## Method\n\n{sentinel(0)}\nBody text about attention.", elements)

    chunks = MarkdownChunker(max_tokens=200, overlap_tokens=0, min_chars=5).chunk(doc)

    assert len(chunks) == 1
    assert chunks[0].kind is ChunkKind.TEXT
    assert chunks[0].heading_path == ["Paper", "Method"]
    assert chunks[0].text.startswith("Paper > Method\n\n")
    assert chunks[0].raw_text == "Body text about attention."
    assert chunks[0].pages == [3]
    assert chunks[0].element_refs == ["#/texts/0"]


def test_tables_are_atomic_and_keep_their_html():
    table_md = "| A | B |\n| --- | --- |\n| 1 | 2 |"
    elements = [
        element(0, ElementKind.TEXT, "Before the table."),
        element(1, ElementKind.TABLE, table_md, table_html="<table></table>"),
        element(2, ElementKind.TEXT, "After the table."),
    ]
    markdown = (
        f"# Doc\n\n{sentinel(0)}\nBefore the table.\n\n"
        f"{sentinel(1)}\n{table_md}\n\n{sentinel(2)}\nAfter the table."
    )

    chunks = MarkdownChunker(max_tokens=500, overlap_tokens=0, min_chars=5).chunk(parsed(markdown, elements))

    assert [c.kind for c in chunks] == [ChunkKind.TEXT, ChunkKind.TABLE, ChunkKind.TEXT]
    assert chunks[1].raw_text == table_md
    assert chunks[1].table_html == "<table></table>"


def test_pictures_without_caption_or_description_are_dropped():
    bare = element(1, ElementKind.PICTURE, "")
    described = element(2, ElementKind.PICTURE, "x", description="An attention heatmap.")
    markdown = f"# Doc\n\n{sentinel(1)}\n![p1]()\n\n{sentinel(2)}\n![p2]()\n\n*An attention heatmap.*"

    chunks = MarkdownChunker(min_chars=1).chunk(parsed(markdown, [bare, described]))

    assert len(chunks) == 1
    assert chunks[0].kind is ChunkKind.PICTURE
    assert chunks[0].element_refs == ["#/texts/2"]


def test_sentinels_never_leak_into_chunk_text():
    elements = [element(i, ElementKind.TEXT, f"Paragraph {i}. " * 40) for i in range(6)]
    markdown = "# Doc\n\n" + "\n\n".join(
        f"{sentinel(e.eid)}\n{e.text}" for e in elements
    )

    chunks = MarkdownChunker(max_tokens=80, overlap_tokens=10, min_chars=5).chunk(
        parsed(markdown, elements)
    )

    assert len(chunks) > 1
    assert all("<!--e" not in c.text for c in chunks)
    assert all(c.element_refs for c in chunks)


def test_chunk_ids_are_deterministic_and_linked():
    elements = [element(i, ElementKind.TEXT, f"Body {i}. " * 30) for i in range(4)]
    markdown = "# Doc\n\n" + "\n\n".join(f"{sentinel(e.eid)}\n{e.text}" for e in elements)
    doc = parsed(markdown, elements)

    first = MarkdownChunker(max_tokens=60, overlap_tokens=5, min_chars=5).chunk(doc)
    second = MarkdownChunker(max_tokens=60, overlap_tokens=5, min_chars=5).chunk(doc)

    assert [c.point_id for c in first] == [c.point_id for c in second]
    assert len(set(c.point_id for c in first)) == len(first)
    assert first[0].prev_id is None
    assert first[-1].next_id is None
    assert first[0].next_id == first[1].point_id
    assert first[1].prev_id == first[0].point_id


def test_payload_round_trip():
    elements = [element(0, ElementKind.TEXT, "Body.", page=2)]
    chunks = MarkdownChunker(min_chars=1).chunk(parsed(f"{sentinel(0)}\nBody.", elements))
    payload = chunks[0].to_payload()

    assert payload["user_id"] == USER_ID
    assert payload["document_id"] == DOC_ID
    assert payload["page_number"] == 2
    assert payload["content_type"] == "text"
    assert Chunk.from_dict(chunks[0].to_dict()) == chunks[0]


def test_empty_document():
    assert MarkdownChunker().chunk(parsed("", [])) == []


def test_parsed_doc_survives_a_json_round_trip():
    import json

    elements = [element(0, ElementKind.TEXT, "Body.", page=2)]
    original = parsed(f"{sentinel(0)}\nBody.", elements)

    restored = ParsedDoc.from_dict(json.loads(json.dumps(original.to_dict())))

    assert restored == original
    assert MarkdownChunker(min_chars=1).chunk(restored) == MarkdownChunker(
        min_chars=1
    ).chunk(original)
