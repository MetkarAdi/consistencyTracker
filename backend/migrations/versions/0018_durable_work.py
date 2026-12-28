"""Durable background work and chunked upload staging."""
from alembic import op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("work_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("operation", sa.String(60), nullable=False),
        sa.Column("target_id", sa.Integer()),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("upload_id", sa.String(36)),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("result", sa.JSON()), sa.Column("error", sa.Text()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)))
    op.create_index("ix_work_items_user_id", "work_items", ["user_id"])
    op.create_index("ix_work_items_state", "work_items", ["state"])
    op.create_table("staged_uploads",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_staged_uploads_user_id", "staged_uploads", ["user_id"])
    op.create_table("upload_parts",
        sa.Column("upload_id", sa.String(36), sa.ForeignKey("staged_uploads.id"), primary_key=True),
        sa.Column("part", sa.Integer(), primary_key=True),
        sa.Column("content", sa.LargeBinary(), nullable=False))


def downgrade():
    op.drop_table("upload_parts")
    op.drop_table("staged_uploads")
    op.drop_table("work_items")
