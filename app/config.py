"""Configuration validated at startup."""

import os

from pydantic import BaseModel, ConfigDict, PostgresDsn


class Settings(BaseModel):
    # Validation errors must not echo the URL, which contains the password.
    model_config = ConfigDict(hide_input_in_errors=True)

    database_url: PostgresDsn


def load_settings() -> Settings:
    return Settings.model_validate(
        {key: os.environ[key.upper()] for key in Settings.model_fields if key.upper() in os.environ}
    )
