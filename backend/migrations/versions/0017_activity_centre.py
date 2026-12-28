"""Activity centre, workspace notes and user interface preferences."""
from alembic import op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("conversation_actions", sa.Column("initiated_by", sa.String(40), nullable=True))
    op.create_table("activity_audits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("actor", sa.String(40), nullable=False),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("resource", sa.String(80), nullable=False),
        sa.Column("record_id", sa.String(80), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("before", sa.JSON(), nullable=True),
        sa.Column("after", sa.JSON(), nullable=True),
        sa.Column("reversible", sa.Boolean(), nullable=False),
        sa.Column("reverted_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_activity_audits_user_id", "activity_audits", ["user_id"])
    op.create_table("workspace_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)))
    op.create_index("ix_workspace_notes_user_id", "workspace_notes", ["user_id"])
    op.create_table("notification_preferences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("source_key", sa.String(120), nullable=False),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("snoozed_until", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("user_id", "source_key"))
    op.create_index("ix_notification_preferences_user_id", "notification_preferences", ["user_id"])
    op.create_table("dashboard_layouts",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("widgets", sa.JSON(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False))
    # Existing revisions have no reliable actor or prior snapshot. Preserve them as read-only history.
    revisions = sa.table("record_revisions", sa.column("user_id", sa.Integer()),
        sa.column("resource", sa.String()), sa.column("record_id", sa.Integer()),
        sa.column("action", sa.String()), sa.column("snapshot", sa.JSON()),
        sa.column("created_at", sa.DateTime(timezone=True)))
    audits = sa.table("activity_audits", sa.column("user_id"), sa.column("actor"), sa.column("source"),
        sa.column("action"), sa.column("resource"), sa.column("record_id"), sa.column("reason"),
        sa.column("after", sa.JSON()), sa.column("reversible"), sa.column("created_at"))
    op.execute(audits.insert().from_select(
        ["user_id", "actor", "source", "action", "resource", "record_id", "reason", "after", "reversible", "created_at"],
        sa.select(revisions.c.user_id, sa.literal("unknown"), sa.literal("record_revision"), revisions.c.action,
            revisions.c.resource, sa.cast(revisions.c.record_id, sa.String()), sa.literal("Historical record revision"),
            revisions.c.snapshot, sa.false(), revisions.c.created_at).where(revisions.c.user_id.is_not(None))))


def downgrade():
    for table in ("dashboard_layouts", "notification_preferences", "workspace_notes", "activity_audits"):
        op.drop_table(table)
    op.drop_column("conversation_actions", "initiated_by")
