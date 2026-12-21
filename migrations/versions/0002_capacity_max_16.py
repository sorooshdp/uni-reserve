"""cap resource capacity at 16 GPUs (requirements v0.2)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-21 00:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_resources_capacity_range", "resources", type_="check")
    op.create_check_constraint(
        op.f("ck_resources_capacity_range"), "resources", "capacity BETWEEN 1 AND 16"
    )


def downgrade() -> None:
    op.drop_constraint("ck_resources_capacity_range", "resources", type_="check")
    op.create_check_constraint(
        op.f("ck_resources_capacity_range"), "resources", "capacity BETWEEN 1 AND 1024"
    )
