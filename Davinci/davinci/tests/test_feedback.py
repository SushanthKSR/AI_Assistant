def test_opt_in_capture_and_feedback_for_retraining(setup, model):
    client, _, _ = setup
    admin = {"Authorization": "Bearer admin-token"}
    caller = {"Authorization": "Bearer invoke-token"}
    model["capture_payloads"] = True
    client.post("/v1/models", json=model, headers=admin)
    response = client.post(
        "/v1/inference",
        headers=caller,
        json={
            "request_id": "prediction-1",
            "model_id": "length",
            "version": "v1",
            "payload": {"text": "abc"},
        },
    )
    assert response.status_code == 200
    feedback = {
        "feedback_id": "label-1",
        "request_id": "prediction-1",
        "correct": False,
        "expected_output": {"length": 4},
    }
    response = client.post("/v1/feedback", json=feedback, headers=caller)
    assert response.status_code == 201
    gateway = client.app.state.gateway
    data = gateway.blobs.get(response.json()["key"])
    assert gateway.blobs.get(data["input_key"])["payload"] == {"text": "abc"}
    assert data["expected_output"] == {"length": 4}
    assert client.post("/v1/feedback", json=feedback, headers=caller).status_code == 201
    feedback["correct"] = True
    assert client.post("/v1/feedback", json=feedback, headers=caller).status_code == 409


def test_feedback_cannot_cross_clients_without_admin(registered):
    client, _, _ = registered
    response = client.post(
        "/v1/feedback",
        headers={"Authorization": "Bearer invoke-token"},
        json={"feedback_id": "x", "request_id": "x", "request_client": "admin", "correct": True},
    )
    assert response.status_code == 403


def test_default_does_not_capture_inputs(registered):
    client, _, _ = registered
    client.post(
        "/v1/inference",
        headers={"Authorization": "Bearer invoke-token"},
        json={
            "request_id": "default-capture",
            "model_id": "length",
            "payload": {"text": "private"},
        },
    )
    record = client.app.state.gateway.store.get("team-a:requests:lambda", "default-capture")
    assert "input_key" not in record
