import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

TEST_API_KEY = "test-api-key-0123456789abcdef"


@pytest.fixture()
def client(tmp_path, monkeypatch) -> Iterator[TestClient]:
    # Isolate DB and env per test
    db_file = tmp_path / "scheduling.db"
    monkeypatch.setenv("SCHEDULE_API_KEY", TEST_API_KEY)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")

    # Clear caches and engine so they re-read the env above
    from app.config import get_settings
    from app.db.session import reset_engine_for_tests

    get_settings.cache_clear()
    reset_engine_for_tests()

    from app.main import create_app

    app = create_app()
    with TestClient(app) as c:
        yield c

    # Cleanup
    get_settings.cache_clear()
    reset_engine_for_tests()


@pytest.fixture()
def auth_headers() -> dict[str, str]:
    return {"X-API-Key": TEST_API_KEY}
