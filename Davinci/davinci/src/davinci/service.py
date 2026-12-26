import json
import logging
import threading
import time
from datetime import UTC, datetime

from jsonschema import Draft202012Validator

from davinci.schemas import ModelDefinition, digest

log = logging.getLogger(__name__)


def now():
    return datetime.now(UTC).isoformat()


class ServiceError(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail
        super().__init__(detail)


class Gateway:
    def __init__(self, settings, store, blobs, providers):
        self.settings, self.store, self.blobs, self.providers = settings, store, blobs, providers
        self.capacity = threading.BoundedSemaphore(settings.max_inflight_per_process)

    def register(self, tenant, model, actor=None):
        self.providers.resolve(model)
        if len(model.model_dump_json().encode()) > 100_000:
            raise ValueError("Model definition is too large")
        record = {
            "definition": model.model_dump(),
            "config_hash": digest(model.model_dump()),
            "registered_at": now(),
            "registered_by": actor,
        }
        pk, sk = f"{tenant}:models", f"{model.model_id}:{model.version}"
        if not self.store.put(pk, sk, record, create=True):
            existing = self.store.get(pk, sk)
            if existing["config_hash"] != record["config_hash"]:
                raise ServiceError(409, "Model versions are immutable; register a new version")
            return existing
        return record

    def activate(self, tenant, model_id, version, actor=None):
        record = self.store.get(f"{tenant}:models", f"{model_id}:{version}")
        if not record:
            raise ServiceError(404, "Model version not found")
        self.store.put(f"{tenant}:aliases", model_id, {"version": version, "updated_at": now()})
        self.store.put(
            f"{tenant}:audit",
            f"{now()}:{model_id}",
            {
                "action": "activate",
                "actor": actor,
                "model_id": model_id,
                "version": version,
                "config_hash": record["config_hash"],
            },
        )
        return {"model_id": model_id, "version": version}

    def resolve(self, tenant, model_id, version):
        if version is None:
            alias = self.store.get(f"{tenant}:aliases", model_id)
            if not alias:
                raise ServiceError(404, "Model has no active version")
            version = alias["version"]
        record = self.store.get(f"{tenant}:models", f"{model_id}:{version}")
        if not record:
            raise ServiceError(404, "Model version not found")
        return record

    def invoke(self, principal, request):
        if not self.capacity.acquire(blocking=False):
            raise ServiceError(429, "Gateway capacity reached")
        try:
            return self._invoke(principal, request)
        finally:
            self.capacity.release()

    def _invoke(self, principal, request):
        fingerprint = digest(request.model_dump())
        pk = f"{principal.tenant}:requests:{principal.client}"
        sk = request.request_id
        previous = self.store.get(pk, sk)
        if previous:
            return self.replay(previous, fingerprint)
        record = self.resolve(principal.tenant, request.model_id, request.version)
        model = ModelDefinition.model_validate(record["definition"])
        Draft202012Validator(model.input_schema).validate(request.payload)
        provider = self.providers.resolve(model)
        claim = {
            "fingerprint": fingerprint,
            "state": "in_progress",
            "created_at": now(),
            "model_id": model.model_id,
            "version": model.version,
            "config_hash": record["config_hash"],
        }
        if not self.store.put(pk, sk, claim, create=True):
            return self.replay(self.store.get(pk, sk), fingerprint)
        started = time.monotonic()
        event = {
            "request_id": sk,
            "client": principal.client,
            "model_id": model.model_id,
            "version": model.version,
            "config_hash": record["config_hash"],
            "provider": model.provider,
            "plugin_version": model.plugin_version,
        }
        # Any exception after dispatch may mean execution occurred. Never automatically reclaim.
        try:
            if model.capture_payloads:
                input_key = f"captures/{principal.tenant}/{principal.client}/{sk}.json"
                self.blobs.put(
                    input_key,
                    {
                        "payload": request.payload,
                        "model_id": model.model_id,
                        "version": model.version,
                        "config_hash": record["config_hash"],
                    },
                )
                claim["input_key"] = input_key
                self.store.put(pk, sk, claim)
            result = provider.invoke(
                model,
                request.payload,
                digest({"tenant": principal.tenant, "client": principal.client, "request_id": sk}),
            )
            Draft202012Validator(model.output_schema).validate(result.output)
            response = {
                "request_id": sk,
                "model_id": model.model_id,
                "version": model.version,
                "config_hash": record["config_hash"],
                **result.model_dump(),
            }
            if len(json.dumps(response).encode()) > self.settings.response_max_bytes:
                raise ValueError("Provider response too large")
            key = f"responses/{principal.tenant}/{principal.client}/{sk}.json"
            self.blobs.put(key, response)
            self.store.put(pk, sk, {**claim, "state": "completed", "response_key": key})
            event.update(status="success", usage=result.usage)
        except Exception:  # noqa: BLE001 -- plugins can raise arbitrary errors after dispatch
            self.store.put(pk, sk, {**claim, "state": "unknown"})
            event.update(status="unknown", usage={})
            self.record_event(principal.tenant, event, started)
            raise ServiceError(
                502,
                "Invocation did not complete reliably; reconcile this request "
                "before retrying with a new ID",
            ) from None
        self.record_event(principal.tenant, event, started)
        return response

    def record_event(self, tenant, event, started):
        event.update(timestamp=now(), latency_ms=round((time.monotonic() - started) * 1000, 2))
        try:
            self.store.put(
                f"{tenant}:events",
                f"{event['timestamp']}:{event['client']}:{event['request_id']}",
                event,
            )
        except Exception:  # noqa: BLE001 -- telemetry must not turn success into a redispatch
            # Never expose raw prompts/provider errors in application logs.
            log.error("telemetry_write_failed", extra={"tenant": tenant})

    def replay(self, previous, fingerprint):
        if previous["fingerprint"] != fingerprint:
            raise ServiceError(409, "Request ID was already used with different inputs")
        if previous["state"] != "completed":
            raise ServiceError(409, "Request is in progress or outcome is unknown; no redispatch")
        return self.blobs.get(previous["response_key"])
