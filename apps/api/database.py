from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from .runtime import database_url

load_dotenv(".env")
load_dotenv(".local/database.env")
engine = create_engine(
    database_url(),
    pool_pre_ping=True,
    hide_parameters=True,
    connect_args={"options": "-c timezone=UTC", "connect_timeout": 5},
)


def database():
    with Session(engine) as db:
        yield db


def row(db, query, **params):
    return db.execute(text(query), params).mappings().first()
