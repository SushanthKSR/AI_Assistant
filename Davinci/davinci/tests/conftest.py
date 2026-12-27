import pytest
from fastapi.testclient import TestClient

from davinci.app import create_app
from davinci.config import Settings
from davinci.providers import ProviderResult, Providers


class FakeProvider:
    version = "1"

    def __init__(self):
        self.calls = 0
        self.fail = False

    def validate(self, model):
        pass

    def invoke(self, model, payload, request_id):
        self.calls += 1
        if self.fail:
            raise TimeoutError("PRIVATE PROVIDER ERROR")
        return ProviderResult(output={"length": len(payload["text"])}, usage={"inputTokens": 1})


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    settings = Settings(
        _env_file=None,
        local_dir=str(tmp_path),
        api_keys={
            "admin-token": {"tenant": "team-a", "client": "admin", "role": "admin"},
            "invoke-token": {"tenant": "team-a", "client": "lambda", "role": "invoke"},
            "other-token": {"tenant": "team-b", "client": "admin", "role": "admin"},
        },
        allowed_http_hosts=["localhost"],
        allow_insecure_http=True,
        training_role_arn="arn:aws:iam::123456789012:role/training",
        artifact_bucket="artifacts",
        allowed_data_buckets=["datasets"],
        allowed_training_image_prefixes=[
            "123456789012.dkr.ecr.us-east-1.amazonaws.com/train@sha256:"
        ],
        training_state_machine_arn="arn:aws:states:us-east-1:123456789012:stateMachine:training",
    )
    providers = Providers(settings)
    fake = FakeProvider()
    providers.items["fake"] = fake
    app = create_app(settings, providers=providers)
    return TestClient(app), fake, settings


@pytest.fixture
def model():
    return {
        "model_id": "length",
        "version": "v1",
        "provider": "fake",
        "input_schema": {
            "type": "object",
            "required": ["text"],
            "properties": {"text": {"type": "string"}},
        },
    }


@pytest.fixture
def registered(setup, model):
    client, fake, settings = setup
    headers = {"Authorization": "Bearer admin-token"}
    assert client.post("/v1/models", json=model, headers=headers).status_code == 201
    assert client.post("/v1/models/length/versions/v1/activate", headers=headers).status_code == 200
    return client, fake, settings
