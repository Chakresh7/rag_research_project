import os

os.environ["DATABASE_URL"] = "sqlite:///./test_research_rag.db"
os.environ["APP_ENV"] = "local"

import pytest

from app.db.database import create_db_and_tables


@pytest.fixture(scope="session", autouse=True)
def database() -> None:
    create_db_and_tables()
