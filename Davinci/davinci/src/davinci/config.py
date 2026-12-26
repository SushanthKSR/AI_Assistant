from typing import Literal

from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Principal(BaseModel):
    tenant: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    client: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    role: Literal["admin", "invoke"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DAVINCI_", env_file=".env", extra="ignore")
    backend: Literal["sqlite", "aws"] = "sqlite"
    local_dir: str = ".davinci"
    api_keys: dict[str, Principal] = Field(default_factory=dict, repr=False)
    aws_region: str = "us-east-1"
    table_name: str = ""
    artifact_bucket: str = ""
    training_state_machine_arn: str = ""
    training_role_arn: str = ""
    allowed_http_hosts: list[str] = Field(default_factory=list)
    allow_insecure_http: bool = False
    allowed_data_buckets: list[str] = Field(default_factory=list)
    allowed_training_image_prefixes: list[str] = Field(default_factory=list)
    allowed_secret_prefixes: list[str] = Field(default_factory=list)
    allowed_plugins: list[str] = Field(default_factory=lambda: ["http", "bedrock"])
    request_max_bytes: int = 1_000_000
    response_max_bytes: int = 5_000_000
    max_inflight_per_process: int = 32
    monitoring_window_minutes: int = 60
    error_rate_threshold: float = 0.1
    latency_threshold_ms: int = 5000
    min_monitoring_samples: int = 10
    alert_topic_arn: str = ""

    @model_validator(mode="after")
    def validate_backend(self):
        if self.backend == "aws" and not (self.table_name and self.artifact_bucket):
            raise ValueError("AWS backend requires table_name and artifact_bucket")
        return self
