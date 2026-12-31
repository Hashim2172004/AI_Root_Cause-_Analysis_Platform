"""Preserve correlation fields and exception details for newly processed events."""

from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    op.execute("""
        ALTER TABLE log_entries
            ADD COLUMN environment text,
            ADD COLUMN trace_id text,
            ADD COLUMN request_id text,
            ADD COLUMN error_code text,
            ADD COLUMN http_status smallint CHECK (http_status BETWEEN 100 AND 599),
            ADD COLUMN stack_trace text;
    """)


def downgrade():
    op.execute("""
        ALTER TABLE log_entries DROP COLUMN environment, DROP COLUMN trace_id,
            DROP COLUMN request_id, DROP COLUMN error_code, DROP COLUMN http_status,
            DROP COLUMN stack_trace
    """)
