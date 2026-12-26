"""Run a real local HTTP model + gateway + CLI, then cleanly stop both servers."""

import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx


def unused_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    root = Path(__file__).resolve().parents[1]
    gateway_port, model_port = unused_port(), unused_port()
    token = secrets.token_urlsafe(32)
    processes = []
    with tempfile.TemporaryDirectory(prefix="davinci-smoke-") as directory:
        env = {
            **os.environ,
            "DAVINCI_LOCAL_DIR": directory,
            "DAVINCI_BACKEND": "sqlite",
            "DAVINCI_API_KEYS": json.dumps(
                {token: {"tenant": "smoke", "client": "cli", "role": "admin"}}
            ),
            "DAVINCI_ALLOWED_HTTP_HOSTS": '["127.0.0.1"]',
            "DAVINCI_ALLOW_INSECURE_HTTP": "true",
            "DAVINCI_TOKEN": token,
            "DAVINCI_URL": f"http://127.0.0.1:{gateway_port}",
        }
        log_path = Path(directory) / "servers.log"
        with log_path.open("w+") as log:
            try:
                for target, port, extra in (
                    ("examples.mock_model:app", model_port, []),
                    ("davinci.app:create_app", gateway_port, ["--factory"]),
                ):
                    processes.append(
                        subprocess.Popen(
                            [
                                sys.executable,
                                "-m",
                                "uvicorn",
                                target,
                                "--host",
                                "127.0.0.1",
                                "--port",
                                str(port),
                                *extra,
                            ],
                            env=env,
                            cwd=root,
                            stdout=log,
                            stderr=log,
                        )
                    )
                with httpx.Client(timeout=2, trust_env=False) as client:
                    for port, path in ((model_port, "/openapi.json"), (gateway_port, "/ready")):
                        for _ in range(100):
                            try:
                                if client.get(f"http://127.0.0.1:{port}{path}").status_code == 200:
                                    break
                            except httpx.TransportError:
                                pass
                            time.sleep(0.1)
                        else:
                            raise RuntimeError("Local server did not become ready")

                def cli(*args):
                    result = subprocess.run(
                        [sys.executable, "-m", "davinci.cli", *args],
                        check=False,
                        env=env,
                        cwd=root,
                        text=True,
                        capture_output=True,
                        timeout=30,
                    )
                    if result.returncode:
                        raise RuntimeError(result.stdout + result.stderr)
                    return json.loads(result.stdout)

                model = json.loads((root / "examples/model-http.json").read_text())
                model["options"]["endpoint"] = f"http://127.0.0.1:{model_port}/predict"
                model_path = Path(directory) / "model.json"
                model_path.write_text(json.dumps(model))
                cli("register", str(model_path))
                cli("activate", "text-length", "v1")
                first = cli("invoke", "examples/inference.json")
                assert first["output"] == {"length": 5}
                assert cli("invoke", "examples/inference.json") == first
                report = cli("evaluate", "examples/evaluation.json")
                assert report["accuracy"] == 1.0
                cli("monitor")
                print(
                    "PASS: real HTTP endpoint, registration, activation, CLI inference, replay, evaluation, monitoring"
                )
            except Exception:
                log.flush()
                print(log_path.read_text()[-4000:], file=sys.stderr)
                raise
            finally:
                for process in processes:
                    process.terminate()
                for process in processes:
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


if __name__ == "__main__":
    main()
