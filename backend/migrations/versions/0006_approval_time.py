"""Track activation time independently of draft creation."""
from alembic import op
import sqlalchemy as sa
revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("planning_versions", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))

def downgrade():
    op.drop_column("planning_versions", "approved_at")
