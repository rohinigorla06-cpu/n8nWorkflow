import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules import repository
from modules.database import init_db


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("API_KEY", "test-key")
    init_db()
    yield
    os.environ.pop("API_KEY", None)


@pytest.fixture
def student():
    return repository.create_student(
        {
            "student_id": "S001",
            "name": "Test Student",
            "branch": "CS",
            "year": 3,
            "study_hours_per_day": 3.0,
            "study_days": [0, 1, 2, 3, 4, 5, 6],
            "timezone": "Asia/Kolkata",
        }
    )
