from concurrent.futures import ThreadPoolExecutor

from davinci.schemas import InferenceRequest

ADMIN = {"Authorization": "Bearer admin-token"}
INVOKE = {"Authorization": "Bearer invoke-token"}
REQUEST = {"request_id": "request-1", "model_id": "length", "payload": {"text": "hello"}}


def test_registration_immutable_and_tenant_isolation(registered, model):
    client, _, _ = registered
    changed = {**model, "timeout_seconds": 40}
    assert client.post("/v1/models", json=changed, headers=ADMIN).status_code == 409
    assert client.get("/v1/models", headers={"Authorization": "Bearer other-token"}).json() == []
    assert (
        client.post(
            "/v1/inference", json=REQUEST, headers={"Authorization": "Bearer other-token"}
        ).status_code
        == 404
    )


def test_authentication_and_roles(registered, model):
    client, _, _ = registered
    assert client.post("/v1/inference", json=REQUEST).status_code == 401
    assert client.post("/v1/models", json=model, headers=INVOKE).status_code == 403


def test_idempotent_replay_and_payload_conflict(registered):
    client, fake, _ = registered
    first = client.post("/v1/inference", json=REQUEST, headers=INVOKE)
    assert first.status_code == 200
    assert first.json()["output"] == {"length": 5}
    assert client.post("/v1/inference", json=REQUEST, headers=INVOKE).json() == first.json()
    changed = {**REQUEST, "payload": {"text": "different"}}
    assert client.post("/v1/inference", json=changed, headers=INVOKE).status_code == 409
    assert fake.calls == 1


def test_replay_pins_version_even_after_alias_changes(registered, model):
    client, fake, _ = registered
    first = client.post("/v1/inference", json=REQUEST, headers=INVOKE).json()
    client.post("/v1/models", json={**model, "version": "v2"}, headers=ADMIN)
    client.post("/v1/models/length/versions/v2/activate", headers=ADMIN)
    assert client.post("/v1/inference", json=REQUEST, headers=INVOKE).json() == first
    assert fake.calls == 1


def test_unknown_outcome_never_redispatches(registered):
    client, fake, _ = registered
    fake.fail = True
    response = client.post("/v1/inference", json=REQUEST, headers=INVOKE)
    assert response.status_code == 502
    assert "PRIVATE" not in response.text
    assert client.post("/v1/inference", json=REQUEST, headers=INVOKE).status_code == 409
    assert fake.calls == 1


def test_validation_does_not_log_or_echo_payload(registered):
    client, fake, _ = registered
    response = client.post(
        "/v1/inference", json={**REQUEST, "payload": {"secret": "PRIVATE"}}, headers=INVOKE
    )
    assert response.status_code == 422
    assert "PRIVATE" not in response.text
    assert fake.calls == 0


def test_telemetry_excludes_payloads(registered):
    client, _, _ = registered
    client.post("/v1/inference", json=REQUEST, headers=INVOKE)
    events = client.app.state.gateway.store.query("team-a:events")
    assert len(events) == 1
    assert events[0]["usage"] == {"inputTokens": 1}
    assert "payload" not in events[0] and "output" not in events[0]


def test_atomic_claim_across_concurrent_requests(registered):
    client, fake, settings = registered
    gateway = client.app.state.gateway
    principal = settings.api_keys["invoke-token"]
    from davinci.service import ServiceError

    def invoke():
        try:
            return gateway.invoke(principal, InferenceRequest.model_validate(REQUEST))
        except ServiceError as exc:
            return exc.status

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: invoke(), range(8)))
    assert fake.calls == 1
    assert all(isinstance(result, dict) or result == 409 for result in results)


def test_body_size_limit(registered):
    client, _, settings = registered
    result = client.post(
        "/v1/inference", content="x" * (settings.request_max_bytes + 1), headers=INVOKE
    )
    assert result.status_code == 413


def test_evaluation_replay_does_not_repeat_inference(registered):
    client, fake, _ = registered
    request = {
        "run_id": "eval-1",
        "model_id": "length",
        "version": "v1",
        "examples": [{"payload": {"text": "abc"}, "expected": {"length": 3}}],
    }
    response = client.post("/v1/evaluations", json=request, headers=ADMIN)
    assert response.status_code == 200, response.text
    assert response.json()["accuracy"] == 1
    assert client.post("/v1/evaluations", json=request, headers=ADMIN).json() == response.json()
    assert fake.calls == 1
