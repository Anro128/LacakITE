import pytest
from pydantic import ValidationError

from app.config import LLMSettings, load_settings


def test_valid_database_url(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pw@localhost:5433/db")
    assert str(load_settings().database_url).startswith("postgresql://")


def test_missing_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        load_settings()


def test_wrong_scheme_is_rejected_without_leaking_the_password(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "mysql://user:s3cretpw@localhost/db")
    with pytest.raises(ValidationError) as error:
        load_settings()
    assert "s3cretpw" not in str(error.value)


def test_llm_settings_require_an_api_key(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pw@localhost:5433/db")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(ValidationError):
        load_settings(LLMSettings)
