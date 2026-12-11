"""Drop generation_cache table.

Revision ID: 20260926_03
Revises: 20260923_02
"""
from alembic import op
import sqlalchemy as sa

revision = "20260926_03"
down_revision = "20260923_02"
branch_labels = None
depends_on = None


def upgrade():
    if "generation_cache" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("generation_cache")


def downgrade():
    op.create_table(
        "generation_cache",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cache_key", sa.String(length=64), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("language", sa.String(length=100), nullable=False),
        sa.Column("syntax_valid", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_generation_cache_cache_key", "generation_cache", ["cache_key"], unique=True)
