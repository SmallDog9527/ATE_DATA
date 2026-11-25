"""add_testing_and_idle_time_columns

Revision ID: 5c2e9f1a8b3d
Revises: 4bc127ea3d90
Create Date: 2026-11-13 16:04:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = '5c2e9f1a8b3d'
down_revision: Union[str, Sequence[str], None] = '4bc127ea3d90'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_cols = {c['name'] for c in inspector.get_columns('lots')}
    if 'total_testing_time' not in existing_cols:
        op.add_column('lots', sa.Column('total_testing_time', sa.Float(), nullable=True))
    if 'idle_time' not in existing_cols:
        op.add_column('lots', sa.Column('idle_time', sa.Float(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_cols = {c['name'] for c in inspector.get_columns('lots')}
    if 'idle_time' in existing_cols:
        op.drop_column('lots', 'idle_time')
    if 'total_testing_time' in existing_cols:
        op.drop_column('lots', 'total_testing_time')
