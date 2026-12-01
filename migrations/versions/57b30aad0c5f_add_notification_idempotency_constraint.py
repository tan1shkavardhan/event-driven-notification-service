"""add notification idempotency constraint

Revision ID: 57b30aad0c5f
Revises: 0a52a7eada80
Create Date: 2026-11-23 19:09:11.826735

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '57b30aad0c5f'
down_revision: Union[str, Sequence[str], None] = '0a52a7eada80'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
