# Training recipes

Da Vinci supports explicitly requested SageMaker training jobs. It does not retrain merely because
monitoring finds an error or a file is uploaded. The initial supported training implementation is a
custom SageMaker container; the image, script entry point, parameters, datasets, and compute all vary
through the recipe without core code changes.

1. Package your existing script and dependencies into a SageMaker-compatible image in ECR.
2. Pin its image digest in the recipe, rather than a mutable image tag.
3. Use immutable S3 dataset prefixes and record a dataset revision. SageMaker's S3Prefix channels read
   the current objects at those keys: bucket versioning alone does not pin input versions. Enforce
   write-once dataset prefixes in your data publishing process.
4. Set all hyperparameters, runtime limits, input channels, and the entry point.
5. Preview the request with `davinci plan`, then explicitly submit it with `davinci train`.

SageMaker mounts file-mode channels at `/opt/ml/input/data/CHANNEL`. It writes hyperparameters to
`/opt/ml/input/config/hyperparameters.json` as strings. Your container should save the final model under
`/opt/ml/model` and reports under `/opt/ml/output/data`. The SDK-style environment variables are not
assumed; use SageMaker's mounted files directly or a compatible training toolkit.

If `starting_model_s3_uri` is provided it becomes a `starting_model` input channel. The script must load
that checkpoint. `trainable_components` becomes the JSON-encoded `davinci_trainable_components`
hyperparameter; your script must interpret it and reject unsupported settings. Da Vinci cannot freeze
layers in an arbitrary training program. Similarly, epochs, maximum steps, and early stopping must be
implemented by your script. Runtime termination is the outer safeguard, not an exact epoch boundary.

Handle SIGTERM and checkpoint regularly. SageMaker allows a shutdown period before forcible termination.
The template enables network isolation: install dependencies into the image ahead of time. Scripts cannot
fetch arbitrary internet resources during training. Multi-node distributed initialization is your script's
responsibility. Checkpoints can be enabled with an approved `checkpoint_s3_uri`; grant the training role
write access to that prefix if using a separate data bucket (the supplied CDK grants data buckets read only).

## Recipe stored in S3

Upload just the `recipe` object from `examples/training.json` as JSON to a versioned approved bucket.
Calculate SHA-256 of the exact uploaded bytes. Create a request file:

```json
{
  "request_id": "classifier-training-002",
  "source": {
    "bucket": "your-approved-dataset-bucket",
    "key": "recipes/classifier/v2.json",
    "version_id": "REPLACE_WITH_S3_VERSION_ID",
    "sha256": "REPLACE_WITH_64_CHARACTER_SHA256"
  }
}
```

Run `davinci train-s3 request.json`. The gateway retrieves the exact object version, verifies its hash,
validates the recipe, and starts the workflow. No Python from S3 runs inside the gateway.

The terminal command calls the authenticated gateway API. The generated Step Functions workflow can also
be inspected in AWS, but do not start it with invented job names: it expects a run registered by Da Vinci.
Automatic S3 upload triggers are deliberately not wired in this version. A future explicit training-request
event adapter should invoke this same validation path and retain the original request ID.

## Completion and cancellation

`training-status` reports the latest state observed by the workflow, normally within 30 seconds. Job failures
and stop requests do not replace the production model. Successful jobs record artifact locations; build or
update a candidate serving endpoint, evaluate it, register its model definition, and activate it explicitly.

`training-stop` applies to jobs observed as running. If a request is still queued, wait for submission before
stopping it. An `OrchestrationFailed` state means workflow management failed; inspect SageMaker because the
training job may still be running. A workflow timeout does not guarantee training cancellation. The recipe's
SageMaker runtime limit remains in force. For incident recovery, inspect the job in AWS and stop it there if
necessary; do not resubmit under a new ID without checking the original job.

## AWS references

- [SageMaker training container contract](https://docs.aws.amazon.com/sagemaker/latest/dg/your-algorithms-training-algo-running-container.html)
- [CreateTrainingJob API](https://docs.aws.amazon.com/sagemaker/latest/APIReference/API_CreateTrainingJob.html)
- [Stopping conditions](https://docs.aws.amazon.com/sagemaker/latest/APIReference/API_StoppingCondition.html)
