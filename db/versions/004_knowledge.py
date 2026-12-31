"""Workspace knowledge sources, canonical passage text and provenance."""

from alembic import op

revision = "004"
down_revision = "003"


def upgrade():
    op.execute("""
        CREATE TABLE knowledge_documents (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          workspace_id uuid NOT NULL,
          author_id uuid NOT NULL,
          title text NOT NULL,
          kind text NOT NULL CHECK(kind IN ('Runbook','Postmortem','Note')),
          passages text[] NOT NULL,
          digest text NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now(),
          UNIQUE(workspace_id,digest),
          FOREIGN KEY(workspace_id,author_id) REFERENCES memberships
        );
        ALTER TABLE knowledge_documents ENABLE ROW LEVEL SECURITY;
        CREATE POLICY knowledge_investigators ON knowledge_documents TO rca_api USING (
            workspace_id = nullif(current_setting('rca.workspace',true),'')::uuid
            AND EXISTS (SELECT FROM memberships m
                WHERE m.workspace_id=knowledge_documents.workspace_id
                AND m.user_id=nullif(current_setting('rca.actor',true),'')::uuid
                AND m.role='investigator')
        );
        GRANT SELECT,INSERT,DELETE ON knowledge_documents TO rca_api;
    """)


def downgrade():
    op.execute("DROP TABLE knowledge_documents")
