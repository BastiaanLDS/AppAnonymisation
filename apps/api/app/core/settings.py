from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    jwt_secret: str = Field(min_length=32)
    access_token_ttl: int = Field(default=900, ge=60, le=3600)
    refresh_token_ttl: int = Field(default=1209600, ge=3600, le=2592000)
    s3_endpoint: str = "http://localhost:9000"
    s3_access_key: str = "appanonym"
    s3_secret_key: str = "appanonym-secret"
    s3_bucket_originals: str = "originals"
    s3_bucket_artifacts: str = "artifacts"
    s3_bucket_avatars: str = "avatars"


@lru_cache
def get_settings() -> Settings:
    return Settings()
