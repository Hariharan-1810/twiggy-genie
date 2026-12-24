"""label keys as web or mcp"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # No default needed: no key has been created yet.
    op.add_column("api_tokens", sa.Column("kind", sa.Text(), nullable=False))
    # Written by hand: Alembic does not notice new CHECK rules.
    op.create_check_constraint(
        op.f("ck_api_tokens_kind_known"), "api_tokens", "kind in ('web', 'mcp')"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_api_tokens_kind_known"), "api_tokens", type_="check")
    op.drop_column("api_tokens", "kind")
