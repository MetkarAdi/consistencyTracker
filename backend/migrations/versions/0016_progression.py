"""Optional progression profiles, auditable credits and weekly challenges."""
from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("progress_profiles",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("timezone", sa.String(100), nullable=False),
        sa.Column("periods", sa.JSON(), nullable=False))
    op.create_table("progress_credits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("source_key", sa.String(200), nullable=False),
        sa.Column("area", sa.String(24), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("xp", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("explanation", sa.String(255), nullable=False),
        sa.UniqueConstraint("user_id", "source_key"))
    op.create_table("weekly_challenge_sets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("week", sa.Date(), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("challenges", sa.JSON(), nullable=False),
        sa.Column("accepted", sa.JSON(), nullable=False),
        sa.UniqueConstraint("user_id", "week"))

def downgrade():
    op.drop_table("weekly_challenge_sets")
    op.drop_table("progress_credits")
    op.drop_table("progress_profiles")
