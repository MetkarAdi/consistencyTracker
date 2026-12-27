"""Initialize the personal workspace for new installations without changing existing records."""
from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    users = sa.table("users", sa.column("id", sa.Integer), sa.column("display_name", sa.String))
    if connection.execute(sa.select(users.c.id).where(users.c.id == 1)).first():
        return
    if connection.execute(sa.select(users.c.id).limit(1)).first():
        raise RuntimeError("Existing workspace has no user ID 1. Review before migrating.")
    connection.execute(users.insert().values(id=1, display_name="Personal workspace"))


def downgrade():
    # Keep the workspace and any records associated with it.
    pass
