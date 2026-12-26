import hmac
from typing import Annotated

from fastapi import Depends, FastAPI, Header
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from jsonschema.exceptions import SchemaError
from jsonschema.exceptions import ValidationError as SchemaValidationError
from pydantic import ValidationError

from davinci.config import Principal, Settings
from davinci.evaluation import EvaluationRequest, evaluate
from davinci.monitoring import run_monitoring
from davinci.providers import Providers
from davinci.schemas import (
    ArtifactReference,
    FeedbackRequest,
    InferenceRequest,
    ModelDefinition,
    Name,
    TrainingFromS3,
    TrainingRequest,
    digest,
)
from davinci.service import Gateway, ServiceError
from davinci.storage import Blobs, make_store
from davinci.training import Training


class BodyLimit:
    """Bound the actual streamed request, not just the user-supplied Content-Length."""

    def __init__(self, app, limit):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            size += len(message.get("body", b""))
            if size > self.limit:
                response = JSONResponse({"detail": "Request body too large"}, status_code=413)
                return await response(scope, receive, send)
            chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                break
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": b"".join(chunks), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


def create_app(settings=None, store=None, blobs=None, providers=None):
    settings = settings or Settings()
    store = store or make_store(settings)
    blobs = blobs or Blobs(settings)
    gateway = Gateway(settings, store, blobs, providers or Providers(settings))
    training = Training(settings, store)
    app = FastAPI(title="Da Vinci", version="0.1.0")
    app.add_middleware(BodyLimit, limit=settings.request_max_bytes)
    app.state.gateway, app.state.training = gateway, training

    def authenticate(authorization: Annotated[str | None, Header()] = None):
        if not authorization or not authorization.startswith("Bearer "):
            raise ServiceError(401, "Bearer authentication required")
        token = authorization[7:]
        for expected, principal in settings.api_keys.items():
            if hmac.compare_digest(token.encode(), expected.encode()):
                return principal
        raise ServiceError(401, "Invalid credentials")

    def admin(principal: Annotated[Principal, Depends(authenticate)]):
        if principal.role != "admin":
            raise ServiceError(403, "Administrator access required")
        return principal

    Auth = Annotated[Principal, Depends(authenticate)]
    Admin = Annotated[Principal, Depends(admin)]

    @app.exception_handler(ServiceError)
    async def service_error(request, exc):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status)

    async def bad_input(request, exc):
        # Validation exceptions may include prompts, credentials or provider payloads.
        return JSONResponse({"detail": "Input or configuration validation failed"}, status_code=422)

    for kind in (
        ValueError,
        ValidationError,
        SchemaValidationError,
        SchemaError,
        RequestValidationError,
    ):
        app.add_exception_handler(kind, bad_input)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        if not settings.api_keys:
            raise ServiceError(503, "API credentials are not configured")
        store.get("system", "readiness")
        return {"status": "ready"}

    @app.post("/v1/models", status_code=201)
    def register(model: ModelDefinition, principal: Admin):
        return gateway.register(principal.tenant, model, actor=principal.client)

    @app.post("/v1/models/from-s3", status_code=201)
    def register_s3(source: ArtifactReference, principal: Admin):
        import hashlib

        import boto3

        if source.bucket not in settings.allowed_data_buckets or source.version_id == "null":
            raise ValueError("Model definition requires an approved bucket and actual version ID")
        body = (
            boto3.client("s3", region_name=settings.aws_region)
            .get_object(Bucket=source.bucket, Key=source.key, VersionId=source.version_id)["Body"]
            .read(100_001)
        )
        if len(body) > 100_000 or hashlib.sha256(body).hexdigest() != source.sha256:
            raise ValueError("Model definition verification failed")
        return gateway.register(
            principal.tenant, ModelDefinition.model_validate_json(body), actor=principal.client
        )

    @app.get("/v1/models")
    def models(principal: Admin):
        return store.query(f"{principal.tenant}:models")

    @app.post("/v1/models/{model_id}/versions/{version}/activate")
    def activate(model_id: Name, version: Name, principal: Admin):
        return gateway.activate(principal.tenant, model_id, version, actor=principal.client)

    @app.post("/v1/inference")
    def inference(request: InferenceRequest, principal: Auth):
        return gateway.invoke(principal, request)

    @app.get("/v1/requests/{request_id}")
    def request_status(request_id: Name, principal: Auth):
        record = store.get(f"{principal.tenant}:requests:{principal.client}", request_id)
        if not record:
            raise ServiceError(404, "Request not found")
        return {k: v for k, v in record.items() if k != "response_key"}

    @app.post("/v1/monitoring/run")
    def monitor(principal: Admin):
        return run_monitoring(settings, store, blobs, principal.tenant)

    @app.get("/v1/reports")
    def reports(principal: Admin):
        return store.query(f"{principal.tenant}:reports")

    @app.post("/v1/feedback", status_code=201)
    def feedback(request: FeedbackRequest, principal: Auth):
        owner = request.request_client or principal.client
        if owner != principal.client and principal.role != "admin":
            raise ServiceError(403, "Cannot label another client's request")
        record = store.get(f"{principal.tenant}:requests:{owner}", request.request_id)
        if not record or record["state"] != "completed":
            raise ServiceError(404, "Completed request not found")
        fingerprint = digest({"owner": owner, **request.model_dump()})
        key = f"feedback/{principal.tenant}/{request.feedback_id}/{fingerprint}.json"
        value = {
            **request.model_dump(),
            "request_client": owner,
            "model_id": record["model_id"],
            "version": record["version"],
            "config_hash": record["config_hash"],
            "response_key": record["response_key"],
            "input_key": record.get("input_key"),
            "submitted_by": principal.client,
        }
        blobs.put(key, value)
        metadata = {
            "hash": fingerprint,
            "key": key,
            "model_id": record["model_id"],
            "version": record["version"],
            "correct": request.correct,
        }
        pk = f"{principal.tenant}:feedback"
        if (
            not store.put(pk, request.feedback_id, metadata, create=True)
            and store.get(pk, request.feedback_id)["hash"] != fingerprint
        ):
            raise ServiceError(409, "Feedback ID already binds a different label")
        return metadata

    @app.get("/v1/feedback")
    def list_feedback(principal: Admin):
        return store.query(f"{principal.tenant}:feedback")

    @app.post("/v1/evaluations")
    def evaluation(request: EvaluationRequest, principal: Admin):
        return evaluate(gateway, principal, request)

    @app.post("/v1/training/plan")
    def plan(request: TrainingRequest, principal: Admin):
        return training.build_request(principal.tenant, request.request_id, request.recipe)

    @app.post("/v1/training/jobs", status_code=202)
    def start(request: TrainingRequest, principal: Admin):
        return training.start(principal.tenant, request.request_id, request.recipe)

    @app.post("/v1/training/from-s3", status_code=202)
    def start_s3(request: TrainingFromS3, principal: Admin):
        recipe = training.from_s3(request.source)
        return training.start(
            principal.tenant, request.request_id, recipe, request.source.model_dump()
        )

    @app.get("/v1/training/jobs/{job_name}")
    def training_status(job_name: Name, principal: Admin):
        record = store.get(f"{principal.tenant}:training", job_name)
        if not record:
            raise ServiceError(404, "Training job not found")
        return {key: value for key, value in record.items() if key != "job_request"}

    @app.post("/v1/training/jobs/{job_name}/stop")
    def stop(job_name: Name, principal: Admin):
        return training.stop(principal.tenant, job_name)

    return app
