from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from davinci.monitoring import run_monitoring, summarize
from davinci.providers import BedrockProvider, HTTPProvider
from davinci.schemas import ModelDefinition


def test_http_rejects_unapproved_destinations(setup):
    _, _, settings = setup
    provider = HTTPProvider(settings)
    for endpoint in (
        "http://169.254.169.254/latest/meta-data",
        "https://evil.test",
        "http://user:pass@localhost/predict",
    ):
        with pytest.raises(ValueError):
            provider.validate(
                ModelDefinition(
                    model_id="x", version="v1", provider="http", options={"endpoint": endpoint}
                )
            )


def test_bedrock_uses_converse_with_no_automatic_inference_retry(setup, monkeypatch):
    _, _, settings = setup
    client = Mock()
    client.converse.return_value = {
        "output": {"message": {"content": [{"text": "hello"}]}},
        "usage": {"inputTokens": 2, "outputTokens": 1},
    }
    factory = Mock(return_value=client)
    monkeypatch.setattr("davinci.providers.boto3.client", factory)
    model = ModelDefinition(
        model_id="chat",
        version="v1",
        provider="bedrock",
        operation="converse",
        options={"model_id": "approved-model"},
    )
    payload = {"messages": [{"role": "user", "content": [{"text": "hi"}]}]}
    result = BedrockProvider(settings).invoke(model, payload, "request-1")
    assert result.usage["inputTokens"] == 2
    assert client.converse.call_args.kwargs["modelId"] == "approved-model"
    assert factory.call_args.kwargs["config"].retries["total_max_attempts"] == 1


def test_monitoring_window_and_report(setup):
    client, _, settings = setup
    gateway = client.app.state.gateway
    event = {
        "model_id": "model",
        "version": "v1",
        "latency_ms": 20,
        "status": "success",
        "usage": {"inputTokens": 2},
    }
    gateway.store.put("team-a:events", "2026-12-27T01:30:00+00:00:one", event)
    gateway.store.put("team-a:events", "2026-12-26T01:30:00+00:00:old", event)
    report = run_monitoring(
        settings, gateway.store, gateway.blobs, "team-a", datetime(2026, 12, 27, 2, 0, tzinfo=UTC)
    )
    assert report["metrics"][0]["requests"] == 1
    assert report["metrics"][0]["usage"] == {"inputTokens": 2}
    assert summarize([]) == []


def test_remote_json_schema_references_are_disabled():
    with pytest.raises(ValueError):
        ModelDefinition(
            model_id="x",
            version="v1",
            provider="http",
            input_schema={"$ref": "https://remote/schema"},
        )
