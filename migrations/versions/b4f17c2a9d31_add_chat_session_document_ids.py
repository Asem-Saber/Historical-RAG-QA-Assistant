"""add chat session document ids

Revision ID: b4f17c2a9d31
Revises: 8db32e36cc0b
Create Date: 2026-12-06 10:12:04.118740

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'b4f17c2a9d31'
down_revision: Union[str, Sequence[str], None] = '8db32e36cc0b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'chat_sessions',
        sa.Column(
            'document_ids',
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'),
            nullable=True,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('chat_sessions', 'document_ids')
