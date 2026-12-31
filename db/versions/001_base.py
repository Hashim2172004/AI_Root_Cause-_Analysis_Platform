"""Workspace identity and incident management."""

from alembic import op

revision = "001"
down_revision = None


def upgrade():
    op.execute("""
    CREATE TABLE workspaces (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        name text UNIQUE NOT NULL
    );
    CREATE TABLE users (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        issuer text NOT NULL,
        subject text NOT NULL,
        password_hash text,
        active boolean NOT NULL DEFAULT true,
        UNIQUE (issuer, subject),
        CHECK ((issuer = 'local') = (password_hash IS NOT NULL))
    );
    CREATE TABLE memberships (
        workspace_id uuid REFERENCES workspaces NOT NULL,
        user_id uuid REFERENCES users NOT NULL,
        role text NOT NULL CHECK (role IN ('admin','investigator','viewer')),
        PRIMARY KEY (workspace_id, user_id)
    );
    CREATE TABLE sessions (
        digest text PRIMARY KEY,
        user_id uuid NOT NULL REFERENCES users,
        expires_at timestamptz NOT NULL
    );
    CREATE INDEX sessions_expiry ON sessions(expires_at);
    CREATE TABLE incidents (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        workspace_id uuid NOT NULL REFERENCES workspaces,
        title text NOT NULL,
        service text NOT NULL,
        environment text NOT NULL,
        severity text NOT NULL CHECK (severity IN ('low','medium','high','critical')),
        status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','investigating','resolved')),
        created_by uuid NOT NULL,
        owner_id uuid,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        resolved_at timestamptz,
        revision integer NOT NULL DEFAULT 1,
        FOREIGN KEY (workspace_id,created_by) REFERENCES memberships,
        FOREIGN KEY (workspace_id,owner_id) REFERENCES memberships,
        UNIQUE (workspace_id,id)
    );
    CREATE INDEX incidents_queue ON incidents(workspace_id,status,updated_at DESC);
    CREATE INDEX incidents_cursor ON incidents(workspace_id,id);
    CREATE TABLE audit_events (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        workspace_id uuid NOT NULL,
        incident_id uuid NOT NULL,
        actor_id uuid NOT NULL,
        action text NOT NULL,
        revision integer NOT NULL,
        occurred_at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY (workspace_id,incident_id) REFERENCES incidents(workspace_id,id),
        FOREIGN KEY (workspace_id,actor_id) REFERENCES memberships,
        UNIQUE(workspace_id, incident_id, revision)
    );
    GRANT USAGE ON SCHEMA public TO rca_api;
    GRANT SELECT ON users, memberships, workspaces TO rca_api;
    GRANT SELECT, INSERT, DELETE ON sessions TO rca_api;
    GRANT SELECT, INSERT, UPDATE ON incidents TO rca_api;
    GRANT SELECT, INSERT ON audit_events TO rca_api;
    """)
    for table in ("incidents", "audit_events"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""
        CREATE POLICY workspace_only ON {table} TO rca_api USING (
            workspace_id = nullif(current_setting('rca.workspace',true),'')::uuid
            AND EXISTS (SELECT 1 FROM memberships m
                WHERE m.workspace_id = {table}.workspace_id
                AND m.user_id = nullif(current_setting('rca.actor',true),'')::uuid)
        )""")


def downgrade():
    op.execute(
        "DROP TABLE audit_events, incidents, sessions, memberships, users, workspaces"
    )
