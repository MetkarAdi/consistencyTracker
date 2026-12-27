"""Record AI provider attempts."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "a02cad743a35"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("ai_usage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task", sa.String(40), nullable=False),
        sa.Column("attempts", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))


def downgrade():
    op.drop_table("ai_usage")
