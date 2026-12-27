"""References to optional original documents in Supabase Storage."""
from alembic import op
import sqlalchemy as sa
revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("stored_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("import_id", sa.Integer(), sa.ForeignKey("academic_imports.id"), nullable=False, unique=True),
        sa.Column("bucket", sa.String(100), nullable=False),
        sa.Column("object_path", sa.String(500), nullable=False),
        sa.Column("content_type", sa.String(150), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))

def downgrade():
    op.drop_table("stored_documents")
