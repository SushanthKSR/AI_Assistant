from datetime import datetime

from davinci.config import Settings
from davinci.monitoring import run_monitoring
from davinci.storage import Blobs, make_store
from davinci.training import Training


def monitoring_handler(event, context):
    settings = Settings()
    # The scheduler provides its scheduled timestamp so delivery retries use the same window.
    at = datetime.fromisoformat(event["scheduled_time"])
    report = run_monitoring(settings, make_store(settings), Blobs(settings), event["tenant"], at)
    return {"end": report["end"], "alerts": len(report["alerts"])}


def training_handler(event, context):
    settings = Settings()
    service = Training(settings, make_store(settings))
    if event.get("action") == "workflow_failed":
        store = service.store
        pk, name = f"{event['tenant']}:training", event["job_name"]
        record = store.get(pk, name)
        record.update(
            state="OrchestrationFailed",
            failure_reason="Inspect the Step Functions run; a SageMaker job may still be running",
        )
        store.put(pk, name, record)
        return {"tenant": event["tenant"], "job_name": name, "state": "OrchestrationFailed"}
    return service.worker(event)
