"""Retain request duration in milliseconds for anomaly detection."""

from alembic import op

revision = "005"
down_revision = "004"


def upgrade():
    op.execute(
        "ALTER TABLE log_entries ADD COLUMN latency_ms double precision CHECK (latency_ms BETWEEN 0 AND 86400000)"
    )


def downgrade():
    op.execute("ALTER TABLE log_entries DROP COLUMN latency_ms")
