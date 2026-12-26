from collections import defaultdict
from datetime import UTC, datetime, timedelta
from math import ceil

import boto3


def summarize(events):
    groups = defaultdict(list)
    for event in events:
        groups[(event["model_id"], event["version"])].append(event)
    result = []
    for (model, version), rows in sorted(groups.items()):
        latencies = sorted(row["latency_ms"] for row in rows)
        usage = defaultdict(int)
        for row in rows:
            for key, value in row.get("usage", {}).items():
                usage[key] += value
        result.append(
            {
                "model_id": model,
                "version": version,
                "requests": len(rows),
                "error_rate": sum(r["status"] != "success" for r in rows) / len(rows),
                "p95_latency_ms": latencies[ceil(len(latencies) * 0.95) - 1],
                "usage": dict(usage),
            }
        )
    return result


def run_monitoring(settings, store, blobs, tenant, at=None):
    at = at or datetime.now(UTC)
    # Stable minute boundary makes Scheduler retries write the same report.
    end = at.replace(second=0, microsecond=0)
    start = end - timedelta(minutes=settings.monitoring_window_minutes)
    events = store.query(f"{tenant}:events", start.isoformat(), end.isoformat())
    metrics = summarize(events)
    alerts = [
        m
        for m in metrics
        if m["requests"] >= settings.min_monitoring_samples
        and (
            m["error_rate"] > settings.error_rate_threshold
            or m["p95_latency_ms"] > settings.latency_threshold_ms
        )
    ]
    report = {
        "tenant": tenant,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "metrics": metrics,
        "alerts": alerts,
        "coverage": "Gateway invocation telemetry only; empty metrics are not proof of health",
    }
    key = f"monitoring/{tenant}/{end.strftime('%Y%m%dT%H%M')}.json"
    blobs.put(key, report)
    store.put(f"{tenant}:reports", end.isoformat(), {"key": key, "alerts": len(alerts)})
    if alerts and settings.alert_topic_arn:
        # Notification failures are retried by the worker; SNS may deliver duplicates.
        boto3.client("sns", region_name=settings.aws_region).publish(
            TopicArn=settings.alert_topic_arn,
            Subject="Da Vinci monitoring threshold exceeded",
            Message=f"Tenant {tenant}: {len(alerts)} model versions exceeded thresholds. "
            f"Report: {key}",
        )
    return report
