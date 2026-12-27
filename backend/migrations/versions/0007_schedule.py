"""Schedule versions and actual activity."""
from alembic import op
import sqlalchemy as sa
revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("schedule_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("parent_id", sa.Integer(), sa.ForeignKey("schedule_versions.id")),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("request", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True)))
    op.create_index("ix_schedule_versions_user_id", "schedule_versions", ["user_id"])
    op.create_table("schedule_actuals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version_id", sa.Integer(), sa.ForeignKey("schedule_versions.id"), nullable=False),
        sa.Column("item_id", sa.String(80), nullable=False),
        sa.Column("actual_minutes", sa.Integer(), nullable=False),
        sa.Column("complete", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_schedule_actuals_user_id", "schedule_actuals", ["user_id"])

def downgrade():
    op.drop_table("schedule_actuals")
    op.drop_table("schedule_versions")
