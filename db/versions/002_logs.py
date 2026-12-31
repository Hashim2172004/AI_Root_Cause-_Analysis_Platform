"""Workspace-scoped normalized log batches."""

from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute("""
    CREATE TABLE log_uploads (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        workspace_id uuid NOT NULL,
        uploaded_by uuid NOT NULL,
        filename text NOT NULL,
        size_bytes integer NOT NULL,
        records integer NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE(workspace_id,id),
        FOREIGN KEY(workspace_id,uploaded_by) REFERENCES memberships
    );
    CREATE INDEX log_upload_time ON log_uploads(workspace_id, created_at DESC);
    CREATE TABLE log_entries (
        workspace_id uuid NOT NULL,
        upload_id uuid NOT NULL,
        source_row integer NOT NULL,
        timestamp timestamptz,
        level text NOT NULL,
        category text NOT NULL,
        service text NOT NULL,
        message text NOT NULL,
        PRIMARY KEY(workspace_id,upload_id,source_row),
        FOREIGN KEY(workspace_id,upload_id) REFERENCES log_uploads(workspace_id,id) ON DELETE CASCADE
    );
    GRANT SELECT, INSERT ON log_uploads, log_entries TO rca_api;
    """)
    for table in ("log_uploads", "log_entries"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""
            CREATE POLICY investigator_only ON {table} TO rca_api USING (
              workspace_id=nullif(current_setting('rca.workspace',true),'')::uuid
              AND EXISTS (SELECT FROM memberships m WHERE m.workspace_id={table}.workspace_id
                AND m.user_id=nullif(current_setting('rca.actor',true),'')::uuid
                AND m.role='investigator')
            )""")


def downgrade():
    op.execute("DROP TABLE log_entries, log_uploads")
