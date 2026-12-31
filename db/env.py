from alembic import context
from dotenv import load_dotenv
from sqlalchemy import create_engine

from apps.api.runtime import database_url

load_dotenv(".env")
load_dotenv(".local/database.env")
with create_engine(
    database_url(owner=True), hide_parameters=True
).connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
