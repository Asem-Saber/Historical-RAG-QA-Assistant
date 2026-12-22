"""add document indexed_at

Revision ID: d7e2b5c4a913
Revises: c5d9e74b1a28
Create Date: 2026-12-22 10:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd7e2b5c4a913'
down_revision: Union[str, Sequence[str], None] = 'c5d9e74b1a28'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'documents', sa.Column('indexed_at', sa.DateTime(timezone=True), nullable=True)
    )
    op.execute("UPDATE documents SET indexed_at = updated_at WHERE status = 'READY'")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('documents', 'indexed_at')
