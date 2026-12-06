from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from src.core.schemas import DocumentResponse, public_status
from src.db.models import DocumentStatus

NOW = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "internal,public",
    [
        (DocumentStatus.PENDING, "Pending"),
        (DocumentStatus.PARSING, "Pending"),
        (DocumentStatus.CHUNKING, "Pending"),
        (DocumentStatus.INDEXING, "Pending"),
        (DocumentStatus.READY, "Ready"),
        (DocumentStatus.FAILED, "Failed"),
    ],
)
def test_every_internal_phase_collapses(internal, public):
    assert public_status(internal.value) == public


def test_every_member_of_the_enum_is_mapped():
    assert {public_status(s.value) for s in DocumentStatus} == {
        "Pending",
        "Ready",
        "Failed",
    }


def test_an_unknown_phase_reads_as_pending():
    assert public_status("SOMETHING_NEW") == "Pending"


def test_the_response_shows_the_collapsed_status():
    document = SimpleNamespace(
        id="d1",
        filename="report.pdf",
        status=DocumentStatus.INDEXING.value,
        chunk_count=3,
        file_size=10,
        mime_type="application/pdf",
        content_hash="a" * 64,
        error_message=None,
        created_at=NOW,
        updated_at=NOW,
    )

    assert DocumentResponse.model_validate(document).status == "Pending"
