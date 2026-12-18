"""add user identity fields

Revision ID: c5d9e74b1a28
Revises: b4f17c2a9d31
Create Date: 2026-12-18 18:40:11.204517

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c5d9e74b1a28'
down_revision: Union[str, Sequence[str], None] = 'b4f17c2a9d31'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Added nullable then tightened, as content_hash was: a plain NOT NULL add
    # fails on any table that already holds rows. Existing accounts predate the
    # signup form that collects these, so they are derived from the email and
    # suffixed with the id, which is already unique and so cannot collide.
    op.add_column('users', sa.Column('username', sa.String(length=32), nullable=True))
    op.add_column('users', sa.Column('first_name', sa.String(length=100), nullable=True))
    op.add_column('users', sa.Column('last_name', sa.String(length=100), nullable=True))

    op.execute(
        """
        UPDATE users SET
            username = left(
                regexp_replace(split_part(email, '@', 1), '[^a-zA-Z0-9_.-]', '', 'g'), 25
            ) || '_' || left(id, 6),
            first_name = split_part(email, '@', 1)
        WHERE username IS NULL
        """
    )

    op.alter_column('users', 'username', nullable=False)
    op.alter_column('users', 'first_name', nullable=False)

    # Case-insensitive uniqueness, so Asem and asem cannot both be claimed. The
    # stored value keeps the casing the user typed, since it is display identity.
    op.create_index(
        'uq_users_username_lower', 'users', [sa.text('lower(username)')], unique=True
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('uq_users_username_lower', table_name='users')
    op.drop_column('users', 'last_name')
    op.drop_column('users', 'first_name')
    op.drop_column('users', 'username')
