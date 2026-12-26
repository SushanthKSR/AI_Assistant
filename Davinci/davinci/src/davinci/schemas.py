import hashlib
import json
from typing import Annotated, Any, Literal

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Name = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]


def digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelDefinition(StrictModel):
    model_id: Name
    version: Name
    provider: Name
    plugin_version: str = "1"
    operation: Literal["predict", "converse"] = "predict"
    options: dict[str, Any] = Field(default_factory=dict)
    input_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object"})
    output_schema: dict[str, Any] = Field(default_factory=dict)
    timeout_seconds: int = Field(default=30, ge=1, le=120)
    capture_payloads: bool = False

    @field_validator("input_schema", "output_schema")
    @classmethod
    def valid_schema(cls, value):
        Draft202012Validator.check_schema(value)

        # No remote schema fetching during request validation.
        def check(node):
            if isinstance(node, dict):
                for key, item in node.items():
                    if key in ("$ref", "$dynamicRef") and not str(item).startswith("#"):
                        raise ValueError("Only local JSON schema references are supported")
                    check(item)
            elif isinstance(node, list):
                for item in node:
                    check(item)

        check(value)
        return value


class InferenceRequest(StrictModel):
    request_id: Name
    model_id: Name
    version: Name | None = None
    payload: dict[str, Any]


class FeedbackRequest(StrictModel):
    feedback_id: Name
    request_id: Name
    request_client: Name | None = None
    correct: bool
    expected_output: Any = None
    note: str = Field(default="", max_length=1000)


class ArtifactReference(StrictModel):
    bucket: str
    key: str
    version_id: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class TrainingRecipe(StrictModel):
    recipe_id: Name
    version: Name
    model_id: Name
    # Bake scripts into an immutable image; no arbitrary code is downloaded by the gateway.
    image_uri: str = Field(pattern=r"^.+@sha256:[a-f0-9]{64}$")
    entrypoint: list[str] = Field(min_length=1)
    hyperparameters: dict[str, str] = Field(default_factory=dict)
    # Each channel references an immutable, uniquely named S3 prefix owned by your team.
    channels: dict[Name, str] = Field(min_length=1)
    dataset_revision: str = Field(min_length=1)
    instance_type: str = Field(pattern=r"^ml\.[a-z0-9.]+$")
    instance_count: int = Field(default=1, ge=1, le=8)
    volume_size_gb: int = Field(default=30, ge=1, le=1000)
    max_runtime_seconds: int = Field(default=3600, ge=60, le=604800)
    checkpoint_s3_uri: str | None = None
    starting_model_s3_uri: str | None = None
    trainable_components: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def reserved_channel(self):
        if "starting_model" in self.channels:
            raise ValueError("Use starting_model_s3_uri for the reserved starting_model channel")
        return self


class TrainingRequest(StrictModel):
    request_id: Name
    recipe: TrainingRecipe


class TrainingFromS3(StrictModel):
    request_id: Name
    source: ArtifactReference
