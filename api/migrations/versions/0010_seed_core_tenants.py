"""seed_core_tenants

Revision ID: 0010
Revises: 0009
Create Date: 2025-10-12 16:38:14.423347+11:00

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: Union[str, Sequence[str], None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO tenants(tenant_id, display_name)
        VALUES
          ('peter_mac','Peter MacCallum Cancer Centre'),
          ('rch','Royal Children''s Hospital')
        ON CONFLICT (tenant_id) DO NOTHING;
        """
    )


def downgrade() -> None:
    # Only remove the rows we inserted (safe + reversible)
    op.execute(
        """
        DELETE FROM tenants
        WHERE tenant_id IN ('peter_mac','rch');
        """
    )
