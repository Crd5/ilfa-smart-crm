import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import Connection, Engine, URL, create_engine, text

from src.db.models import Base


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    for key in ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"):
        if not os.environ.get(key):
            raise RuntimeError(f"Задайте {key} в окружении или в файле .env")

    url = URL.create(
        "postgresql+psycopg",
        username=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        database=os.environ["POSTGRES_DB"],
    )
    return create_engine(url, pool_pre_ping=True)


def create_schema(bind: Engine | Connection) -> None:
    Base.metadata.create_all(bind)
    # call_results may exist from an earlier version without the message column.
    statement = text("ALTER TABLE call_results ADD COLUMN IF NOT EXISTS message TEXT")
    if isinstance(bind, Connection):
        bind.execute(statement)
    else:
        with bind.begin() as connection:
            connection.execute(statement)
