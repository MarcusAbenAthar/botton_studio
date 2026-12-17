from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.storage import DiskStorage, get_storage


@pytest.fixture
def client(tmp_path: Path):
    app.dependency_overrides[get_storage] = lambda: DiskStorage(tmp_path)
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
