"""Call from your existing SQS Lambda. Configure ReportBatchItemFailures on its event source."""

import json
import os
import urllib.request


def handler(event, context):
    failed = []
    for record in event["Records"]:
        # SQS messageId is stable across redelivery. An application event ID is even better.
        message_id = record["messageId"]
        body = {
            "request_id": message_id,
            "model_id": os.environ["DAVINCI_MODEL_ID"],
            "payload": json.loads(record["body"]),
        }
        request = urllib.request.Request(
            os.environ["DAVINCI_URL"].rstrip("/") + "/v1/inference",
            data=json.dumps(body).encode(),
            method="POST",
            headers={
                "Authorization": "Bearer " + os.environ["DAVINCI_TOKEN"],
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                result = json.load(response)
            # Your existing business logic consumes result here; make its side effects idempotent.
            _ = result
        except Exception:  # noqa: BLE001 -- report all per-message failures to the SQS event source
            failed.append({"itemIdentifier": message_id})
    return {"batchItemFailures": failed}
