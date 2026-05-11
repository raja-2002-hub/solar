"""“add_fk_from_docs_and_conversations_to_tenants”

Revision ID: 0009
Revises: 0008
Create Date: 2025-10-06 21:19:11.608736+11:00

"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: Union[str, Sequence[str], None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Keep nullable to allow national and state rows
    op.execute(
        """
        ALTER TABLE docs
        ADD CONSTRAINT fk_docs_hospital_tenant
        FOREIGN KEY (hospital_id) REFERENCES tenants(tenant_id)
        DEFERRABLE INITIALLY DEFERRED;
        """
    )
    op.execute(
        """
        ALTER TABLE conversations
        ADD CONSTRAINT fk_conv_hospital_tenant
        FOREIGN KEY (hospital_id) REFERENCES tenants(tenant_id)
        DEFERRABLE INITIALLY DEFERRED;
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_docs_hospital ON docs(hospital_id);")


def downgrade() -> None:
    op.execute(
        "ALTER TABLE conversations DROP CONSTRAINT IF EXISTS fk_conv_hospital_tenant;"
    )
    op.execute("ALTER TABLE docs DROP CONSTRAINT IF EXISTS fk_docs_hospital_tenant;")
    op.execute("DROP INDEX IF EXISTS idx_docs_hospital;")
