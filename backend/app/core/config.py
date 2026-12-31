"""The settings of the API, from environment variables or the .env file of this repository."""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).parents[3] / ".env"


class Settings(BaseSettings):
    """Each setting has the name of its environment variable, in lower case."""

    model_config = SettingsConfigDict(
        # A deployed API has no such file and gets everything from environment variables.
        env_file=ENV_FILE,
        # The file also holds values that the API does not use, such as keys for curl.
        extra="ignore",
        # A variable without a value counts as missing, like the ones in .env.example.
        env_ignore_empty=True,
        # Otherwise the error about a missing setting would print the others, secrets included.
        hide_input_in_errors=True,
    )

    # Where the database is. It contains a password.
    database_url: SecretStr

    # The websites that may call this API, separated by commas.
    allowed_origins: str = "http://localhost:3000"

    # The Firebase project whose users may sign in. Not a secret, every browser gets it too.
    firebase_project_id: str = "omnichat-a7e72"


settings = Settings()
