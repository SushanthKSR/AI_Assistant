# Da Vinci

A compact Python model gateway and training control plane. Existing business Lambdas call
Da Vinci; Da Vinci invokes your EC2 HTTP model APIs or Bedrock, records operational telemetry,
and returns the result. Models are onboarded with JSON configuration rather than core code edits.

```text
SQS → business Lambda → Da Vinci FastAPI gateway → EC2 model API / Bedrock
                               ↓
                         telemetry + results
                               ↓
EventBridge Scheduler → monitoring Lambda → reports / SNS alerts

Explicit training command → Da Vinci → Step Functions → SageMaker training job → S3 artifacts
```

This is a tested first implementation, not an already deployed production service. It includes
local development storage, AWS adapters, and a synthesizable CDK deployment. Real cloud calls,
Docker builds, production throughput, and your existing training scripts require environment-specific
validation. No AWS resources are created by running tests or generating a training plan.

## Run locally

Requires Python 3.11+. From this directory:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
cp .env.example .env
```

Replace the example API tokens in `.env`. Start the example endpoint and gateway in separate terminals:

```bash
.venv/bin/uvicorn examples.mock_model:app --port 9000
```

```bash
.venv/bin/uvicorn davinci.app:create_app --factory --port 8000
```

Register and activate the model, then invoke it:

```bash
export DAVINCI_TOKEN='replace-admin-token'
.venv/bin/davinci register examples/model-http.json
.venv/bin/davinci activate text-length v1
.venv/bin/davinci invoke examples/inference.json
.venv/bin/davinci evaluate examples/evaluation.json
.venv/bin/davinci monitor
```

Use the actual configured token. The monitor excludes the current partial minute, so a new request
may appear in its next run. API docs: `http://127.0.0.1:8000/docs`. `/ready` checks that credentials
and the record store are available; `/health` is process liveness.

Use an invocation-only token in business Lambdas. [The caller example](examples/lambda_client.py)
preserves the SQS message ID and supports partial batch failures. Enable `ReportBatchItemFailures`
on the SQS event source and configure a finite redrive policy/DLQ for unreconciled requests.
Set the Lambda and SQS visibility timeouts to cover the complete batch processing duration.
The example handles standard queues; FIFO queues require stopping after the first failed message
and returning unprocessed messages as failures to preserve ordering.

## Adding a model without changing core code

1. Copy a model definition and specify a unique `model_id` / `version`.
2. Select an installed provider (`http` or `bedrock`), its contract version, and provider options.
3. Register it through the API or CLI, then explicitly activate it.

Definitions are immutable. Register a new version to make changes. Switching the active version
affects new requests; replaying a completed request returns its original result and configuration.
Explicit model versions can also be requested. Each API token is scoped to a tenant and client;
invocation tokens can invoke any registered model in that tenant. Model-level ACLs are not yet included.

For S3 registration, upload a JSON model definition to a versioned, approved bucket. Submit a JSON
file containing `bucket`, `key`, `version_id`, and the exact object body's `sha256` with
`davinci register-s3 reference.json`. Da Vinci checks the version and content hash before registering.
Uploading a file alone never activates a model and never executes Python code.

HTTP endpoints must use an approved exact hostname. HTTPS is required outside the explicit local
development override. Redirects and environment proxy discovery are disabled. The built-in HTTP
adapter passes the JSON payload through unchanged and treats the endpoint's JSON response as the
final output. It does **not** poll asynchronous job APIs. An endpoint returning only a job ID needs
a dedicated adapter implementing completion tracking. Use network egress controls alongside hostname
allowlisting; the latter does not protect against changes to DNS or routing.

Bedrock uses `Converse` for compatible models. Configure the approved model or inference profile and
IAM permissions. Other Bedrock operations, streaming, embeddings-specific contracts, and Azure SDK
support are not implemented as built-ins. An Azure endpoint matching the generic HTTP contract can
use the HTTP adapter with a secret header; other protocols need a provider plugin.

## Packages and container extensions

The stable provider interface lives in [providers.py](src/davinci/providers.py). Approved Python
packages register an entry point in the `davinci.providers` group, expose a `version`, validate model
configuration, and implement `invoke`. [The example plugin](examples/provider_plugin/README.md)
shows the packaging contract. Install it in the gateway image and add its name to `allowed_plugins`.
Installing executable code requires a new reviewed deployment; configuration-only model additions do not.

An independently deployed container can expose the standard synchronous HTTP model contract and be
registered with the generic HTTP adapter. Da Vinci does not build or deploy extension containers
automatically. Publish images to ECR and run inference containers on your existing serving infrastructure.

## Training on demand

To collect reviewed examples for later training, enable `capture_payloads` in a model definition
**before** serving those requests. Da Vinci then saves the inputs separately from metadata, linked to
the stored response and exact model configuration. Submit labels through `POST /v1/feedback` using
the shape in `examples/feedback.json`. An invocation client can label its own requests; an administrator
can set `request_client` to label another client in the same tenant. `GET /v1/feedback` lists the
stored feedback records for dataset curation. Labels are immutable per feedback ID.

Input capture is off by default. Enable it only for data your team is allowed to retain, and define
retention and redaction requirements. Feedback stores corrected outputs and notes, which may also
contain sensitive information. Curating/exporting these examples into a training dataset remains a
team-owned step; the system does not automatically train on every reported failure.

See [the training guide](docs/training.md). The implemented backend is SageMaker, using an immutable
ECR image containing your script. Da Vinci passes channel locations, hyperparameters, starting-model
data, and trainable-component metadata. Your script must implement their meaning.

```bash
# Validate and print a SageMaker request; no training is launched:
.venv/bin/davinci plan examples/training.json

# After configuring AWS resources and replacing all example values:
.venv/bin/davinci train examples/training.json
.venv/bin/davinci training-status JOB_NAME
.venv/bin/davinci training-stop JOB_NAME
```

On-demand requests use a stable job name derived from tenant and request ID. Repeated requests with
the same recipe reuse the same Standard Step Functions execution and SageMaker job. A changed recipe
requires a new request ID. The workflow submits the job, polls status, and records artifact locations.
It **does not automatically deploy, promote, or run candidate evaluation**. Evaluation and promotion
are explicit follow-up operations; automatic candidate-serving/evaluation integration is future work.

## Operational guarantees and limits

- A conditional request claim prevents simultaneous gateway calls with the same tenant/client/request
  ID from dispatching twice. Completed results are replayed. Payload changes with the same ID conflict.
- A timeout or post-dispatch failure is marked `unknown`; it is never automatically redispatched.
  Process crashes can leave an `in_progress` claim. Inspect provider results and reconcile manually
  before choosing a new request ID. This is duplicate prevention, **not end-to-end exactly-once execution**.
- The HTTP and Bedrock inference adapters do not automatically retry provider calls. A forwarded HTTP
  request identifier helps providers that independently support idempotency, but does not guarantee it.
- Telemetry stores metadata, latency, outcome, configuration hash, and available token counts. It does
  not store prompts; opt-in input capture uses separate artifacts. **Completed responses are stored separately for idempotent replay** and may contain
  sensitive content. Local storage is unencrypted; AWS S3 and DynamoDB use encryption at rest.
- No retention expiry is set by default, to avoid silently redispatching old request IDs. Establish a
  response retention policy and a matching client retry horizon before production. Keep request tombstones
  after deleting response blobs, and treat missing replay results as expired—not as permission to execute.
- Configuration, registry, and records are tenant-scoped. AWS compute roles can access the shared backend;
  stronger isolation requires separate deployments or additional data-access controls.
- The gateway caps in-flight calls **per process**. This is not a distributed provider quota. Configure
  provider-level limits and load testing for your expected concurrency before broad rollout.
- Monitoring recomputes a fixed recent window and writes a report; it does not accumulate duplicate counts.
  The worker handles Scheduler delivery retries with the scheduled timestamp. SNS notifications may repeat.
  Sparse/no telemetry is not proof of health. Gateway telemetry excludes calls that bypass Da Vinci and
  can be incomplete if a worker crashes or telemetry persistence fails.
- Evaluation currently offers bounded synchronous exact-match scoring (up to 50 examples). It is useful
  for smoke tests and deterministic outputs, not a universal LLM-quality metric. Larger jobs and additional
  scoring strategies belong in independently implemented evaluation workers.
- Error-rate alerts do not automatically retrain. Collect corrected labels, distinguish infrastructure
  failures from incorrect predictions, curate datasets, and request training deliberately.

## AWS deployment

See [infrastructure setup](docs/deployment.md). The CDK stack defines an internal HTTPS Fargate gateway,
DynamoDB, versioned S3, monitoring/training Lambda workers, SNS, Scheduler, failure queues, and a
Standard Step Functions training workflow. It creates a VPC and NAT gateway; deployment incurs charges.
You must supply account-specific settings, existing certificate, API-key secret, dataset buckets,
training ECR repository, and network connectivity to your existing EC2 model endpoints and callers.

The application is Python; Dockerfiles, JSON definitions, and generated CloudFormation are deployment
configuration. Dependencies are pinned in `requirements.lock` after validation; use the lock when
building audited releases and review package upgrades separately from model definitions.

## Development checks

```bash
.venv/bin/pytest -q
.venv/bin/ruff check src tests infrastructure examples
.venv/bin/python scripts/smoke.py
.venv/bin/python infrastructure/app.py
```

Cloud calls in tests are mocked or validated with botocore contracts. CDK synthesis needs Node.js
supported by the installed CDK version; it does not deploy resources or run Docker builds.
