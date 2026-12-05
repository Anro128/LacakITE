"""Configuration validated at startup."""

import os
from typing import TypeVar

from pydantic import BaseModel, ConfigDict, Field, PostgresDsn, SecretStr


class Settings(BaseModel):
    # Validation errors must not echo values, which contain secrets.
    model_config = ConfigDict(hide_input_in_errors=True)

    database_url: PostgresDsn


class LLMSettings(Settings):
    """Settings for answering questions; migrations and ingestion need no API key."""

    deepseek_api_key: SecretStr = Field(min_length=1)
    llm_model: str = Field(default="deepseek-flash", min_length=1)
    # Empty means Tavily keyless access.
    tavily_api_key: SecretStr | None = None


class ApiUserSettings(Settings):
    """The read-only database login used by the API."""

    api_database_url: PostgresDsn


class ApiSettings(LLMSettings, ApiUserSettings):
    pass


SettingsType = TypeVar("SettingsType", bound=Settings)


def load_settings(model: type[SettingsType] = Settings) -> SettingsType:
    return model.model_validate(
        {key: os.environ[key.upper()] for key in model.model_fields if key.upper() in os.environ}
    )
