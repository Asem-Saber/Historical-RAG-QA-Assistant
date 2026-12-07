"""add chat session remember

Revision ID: c7a2e45b91f8
Revises: b4f17c2a9d31
Create Date: 2026-12-07 15:20:11.402118

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c7a2e45b91f8'
down_revision: Union[str, Sequence[str], None] = 'b4f17c2a9d31'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'chat_sessions',
        sa.Column(
            'remember',
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('chat_sessions', 'remember')
