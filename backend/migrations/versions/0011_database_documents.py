"""Store new original documents in the database; preserve legacy references."""
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("stored_documents") as batch:
        batch.add_column(sa.Column("storage_backend", sa.String(20), nullable=False, server_default="supabase"))
        batch.add_column(sa.Column("content", sa.LargeBinary(), nullable=True))
        batch.alter_column("bucket", existing_type=sa.String(100), nullable=True)
        batch.alter_column("object_path", existing_type=sa.String(500), nullable=True)


def downgrade():
    count = op.get_bind().execute(sa.text(
        "SELECT COUNT(*) FROM stored_documents WHERE content IS NOT NULL"
    )).scalar_one()
    if count:
        raise RuntimeError("Database documents exist. Export them before downgrading.")
    with op.batch_alter_table("stored_documents") as batch:
        batch.alter_column("bucket", existing_type=sa.String(100), nullable=False)
        batch.alter_column("object_path", existing_type=sa.String(500), nullable=False)
        batch.drop_column("content")
        batch.drop_column("storage_backend")
