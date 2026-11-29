"""Til kodi ustunlarini kengaytirish: qoraqalpoq tili kodi "kaa" 3 harfli

Revision ID: 0003_language_length
Revises: 0002_user_source
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_language_length"
down_revision: str | None = "0002_user_source"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("users", "admins", "message_templates")


def upgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table) as batch:
            batch.alter_column("language", existing_type=sa.String(2), type_=sa.String(5), existing_nullable=False)


def downgrade() -> None:
    op.execute("UPDATE users SET language = 'uz' WHERE language = 'kaa'")
    op.execute("UPDATE admins SET language = 'uz' WHERE language = 'kaa'")
    op.execute("DELETE FROM message_templates WHERE language = 'kaa'")
    for table in TABLES:
        with op.batch_alter_table(table) as batch:
            batch.alter_column("language", existing_type=sa.String(5), type_=sa.String(2), existing_nullable=False)
