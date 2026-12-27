"""Explicit exact-match evaluation. These calls perform real inference and may incur costs."""

from pydantic import Field

from davinci.schemas import InferenceRequest, Name, StrictModel, digest


class Example(StrictModel):
    payload: dict
    expected: object


class EvaluationRequest(StrictModel):
    run_id: Name
    model_id: Name
    version: Name  # Pin version; do not allow active alias to change halfway through an evaluation.
    examples: list[Example] = Field(min_length=1, max_length=50)


def evaluate(gateway, principal, request):
    matched = errors = 0
    config_hash = digest(request.model_dump())
    pk = f"{principal.tenant}:evaluations"
    claim = {"hash": config_hash, "state": "in_progress"}
    if not gateway.store.put(pk, request.run_id, claim, create=True):
        previous = gateway.store.get(pk, request.run_id)
        if previous["hash"] != config_hash:
            from davinci.service import ServiceError

            raise ServiceError(409, "Evaluation ID already binds another dataset/configuration")
        if previous["state"] == "completed":
            return gateway.blobs.get(previous["key"])
        from davinci.service import ServiceError

        raise ServiceError(409, "Evaluation is in progress or requires reconciliation")
    outcomes = []
    from davinci.service import ServiceError

    for index, example in enumerate(request.examples):
        request_id = "eval-" + digest({"run": request.run_id, "index": index})[:48]
        try:
            result = gateway.invoke(
                principal,
                InferenceRequest(
                    request_id=request_id,
                    model_id=request.model_id,
                    version=request.version,
                    payload=example.payload,
                ),
            )
            correct = result["output"] == example.expected
            matched += correct
            outcomes.append({"index": index, "matched": correct})
        except ServiceError:
            errors += 1
            outcomes.append({"index": index, "error": True})
    report = {
        "run_id": request.run_id,
        "model_id": request.model_id,
        "version": request.version,
        "dataset_hash": config_hash,
        "metric": "exact_match",
        "samples": len(request.examples),
        "accuracy": matched / len(request.examples),
        "errors": errors,
        "outcomes": outcomes,
    }
    key = f"evaluations/{principal.tenant}/{request.run_id}.json"
    gateway.blobs.put(key, report)
    gateway.store.put(pk, request.run_id, {"hash": config_hash, "state": "completed", "key": key})
    return report
