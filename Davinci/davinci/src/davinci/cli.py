"""Thin authenticated CLI. No AWS credentials needed on a caller of the gateway API."""

import argparse
import json
import os
from pathlib import Path

import httpx


def main():
    parser = argparse.ArgumentParser(description="Da Vinci control plane")
    parser.add_argument("--url", default=os.getenv("DAVINCI_URL", "http://127.0.0.1:8000"))
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("register", "register-s3", "invoke", "evaluate", "train", "train-s3", "plan"):
        command = commands.add_parser(name)
        command.add_argument("file", type=Path)
    activate = commands.add_parser("activate")
    activate.add_argument("model")
    activate.add_argument("version")
    for name in ("training-status", "training-stop"):
        command = commands.add_parser(name)
        command.add_argument("job")
    commands.add_parser("monitor")
    args = parser.parse_args()
    token = os.getenv("DAVINCI_TOKEN")
    if not token:
        parser.error("Set DAVINCI_TOKEN (do not pass credentials on the command line)")
    routes = {
        "register": "/v1/models",
        "register-s3": "/v1/models/from-s3",
        "invoke": "/v1/inference",
        "evaluate": "/v1/evaluations",
        "train": "/v1/training/jobs",
        "train-s3": "/v1/training/from-s3",
        "plan": "/v1/training/plan",
        "monitor": "/v1/monitoring/run",
    }
    method, payload = "POST", None
    if args.command == "activate":
        route = f"/v1/models/{args.model}/versions/{args.version}/activate"
    elif args.command.startswith("training-"):
        route = f"/v1/training/jobs/{args.job}"
        if args.command == "training-status":
            method = "GET"
        else:
            route += "/stop"
    else:
        route = routes[args.command]
        if hasattr(args, "file"):
            payload = json.loads(args.file.read_text())
    with httpx.Client(timeout=180, follow_redirects=False) as client:
        response = client.request(
            method,
            args.url.rstrip("/") + route,
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
        )
    print(json.dumps(response.json(), indent=2))
    if response.is_error:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
