"""On-demand SageMaker jobs. Recipe registration never starts training."""

import hashlib
import json
from urllib.parse import urlparse

import boto3
from botocore.exceptions import ClientError

from davinci.schemas import TrainingRecipe, digest
from davinci.service import ServiceError, now


class Training:
    def __init__(self, settings, store):
        self.settings, self.store = settings, store

    def validate_s3(self, uri):
        url = urlparse(uri)
        if (
            url.scheme != "s3"
            or url.netloc not in self.settings.allowed_data_buckets
            or not url.path.strip("/")
            or url.query
            or url.fragment
        ):
            raise ValueError("Training data must reference an approved S3 bucket and key/prefix")

    def build_request(self, tenant, request_id, recipe):
        if not self.settings.training_role_arn or not self.settings.artifact_bucket:
            raise ServiceError(503, "Training role and artifact bucket are not configured")
        if not any(
            recipe.image_uri.startswith(prefix)
            for prefix in self.settings.allowed_training_image_prefixes
        ):
            raise ValueError("Training image is not approved")
        for uri in recipe.channels.values():
            self.validate_s3(uri)
        if recipe.starting_model_s3_uri:
            self.validate_s3(recipe.starting_model_s3_uri)
        if recipe.checkpoint_s3_uri:
            self.validate_s3(recipe.checkpoint_s3_uri)
        identity = digest({"tenant": tenant, "request_id": request_id})
        name = f"dv-{identity[:48]}"
        channels = dict(recipe.channels)
        if recipe.starting_model_s3_uri:
            channels["starting_model"] = recipe.starting_model_s3_uri
        params = dict(recipe.hyperparameters)
        if "davinci_trainable_components" in params:
            raise ValueError("davinci_trainable_components is a reserved hyperparameter")
        params["davinci_trainable_components"] = json.dumps(recipe.trainable_components)
        request = {
            "TrainingJobName": name,
            "RoleArn": self.settings.training_role_arn,
            "AlgorithmSpecification": {
                "TrainingImage": recipe.image_uri,
                "TrainingInputMode": "File",
                "ContainerEntrypoint": recipe.entrypoint,
            },
            "HyperParameters": params,
            "InputDataConfig": [
                {
                    "ChannelName": channel,
                    "DataSource": {
                        "S3DataSource": {
                            "S3DataType": "S3Prefix",
                            "S3Uri": uri,
                            "S3DataDistributionType": "FullyReplicated",
                        }
                    },
                }
                for channel, uri in channels.items()
            ],
            "OutputDataConfig": {
                "S3OutputPath": f"s3://{self.settings.artifact_bucket}/training/{tenant}/{name}/"
            },
            "ResourceConfig": {
                "InstanceType": recipe.instance_type,
                "InstanceCount": recipe.instance_count,
                "VolumeSizeInGB": recipe.volume_size_gb,
            },
            "StoppingCondition": {"MaxRuntimeInSeconds": recipe.max_runtime_seconds},
            "EnableNetworkIsolation": True,
            "Tags": [
                {"Key": "davinci:tenant", "Value": tenant},
                {"Key": "davinci:recipe-hash", "Value": digest(recipe.model_dump())},
            ],
        }
        if recipe.checkpoint_s3_uri:
            request["CheckpointConfig"] = {
                "S3Uri": recipe.checkpoint_s3_uri,
                "LocalPath": "/opt/ml/checkpoints",
            }
        # Leave room for job state; DynamoDB records have a 400 KiB limit.
        if len(json.dumps(request).encode()) > 100_000:
            raise ValueError("Training recipe is too large")
        return request

    def from_s3(self, source):
        if source.bucket not in self.settings.allowed_data_buckets:
            raise ValueError("Recipe bucket is not approved")
        if source.version_id == "null":
            raise ValueError("Recipe requires an actual S3 object version")
        response = boto3.client("s3", region_name=self.settings.aws_region).get_object(
            Bucket=source.bucket, Key=source.key, VersionId=source.version_id
        )
        body = response["Body"].read(100_001)
        if len(body) > 100_000 or hashlib.sha256(body).hexdigest() != source.sha256:
            raise ValueError("Recipe size or SHA-256 verification failed")
        return TrainingRecipe.model_validate_json(body)

    def start(self, tenant, request_id, recipe, source=None):
        if not self.settings.training_state_machine_arn:
            raise ServiceError(503, "Training state machine is not configured; use plan first")
        job = self.build_request(tenant, request_id, recipe)
        name = job["TrainingJobName"]
        recipe_hash = digest(recipe.model_dump())
        record = {
            "job_name": name,
            "request_id": request_id,
            "recipe_hash": recipe_hash,
            "recipe": recipe.model_dump(),
            "source": source,
            "job_request": job,
            "state": "Queued",
            "created_at": now(),
        }
        pk = f"{tenant}:training"
        if not self.store.put(pk, name, record, create=True):
            record = self.store.get(pk, name)
            if record["recipe_hash"] != recipe_hash:
                raise ServiceError(409, "Training request ID already binds a different recipe")
        # Stable Standard workflow name closes retries after an ambiguous StartExecution result.
        sfn = boto3.client("stepfunctions", region_name=self.settings.aws_region)
        try:
            sfn.start_execution(
                stateMachineArn=self.settings.training_state_machine_arn,
                name=name,
                input=json.dumps({"tenant": tenant, "job_name": name}, sort_keys=True),
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ExecutionAlreadyExists":
                raise
        return {"job_name": name, "state": record["state"], "recipe_hash": recipe_hash}

    def worker(self, event):
        tenant, name = event["tenant"], event["job_name"]
        pk = f"{tenant}:training"
        record = self.store.get(pk, name)
        if not record:
            raise ValueError("Unknown training request")
        client = boto3.client("sagemaker", region_name=self.settings.aws_region)
        try:
            result = client.describe_training_job(TrainingJobName=name)
        except ClientError as exc:
            # SageMaker reports missing training jobs as ValidationException.
            error = exc.response["Error"]
            missing = error["Code"] == "ValidationException" and (
                "not found" in error.get("Message", "").lower()
                or "could not find" in error.get("Message", "").lower()
            )
            if not missing:
                raise
            try:
                client.create_training_job(**record["job_request"])
            except ClientError as create_exc:
                if create_exc.response["Error"]["Code"] != "ResourceInUse":
                    raise
            result = {"TrainingJobStatus": "InProgress"}
        record.update(state=result["TrainingJobStatus"], updated_at=now())
        if "ModelArtifacts" in result:
            record["artifacts"] = result["ModelArtifacts"]
        if record["state"] == "Failed":
            record["failure_reason"] = "SageMaker reported failure; inspect the training job logs"
        self.store.put(pk, name, record)
        return {"tenant": tenant, "job_name": name, "state": record["state"]}

    def stop(self, tenant, name):
        record = self.store.get(f"{tenant}:training", name)
        if not record:
            raise ServiceError(404, "Training job not found")
        # Only stop jobs observed as running; a queued job has not yet been submitted.
        if record["state"] not in ("InProgress", "Stopping"):
            raise ServiceError(409, "Job is not running; wait for submission or inspect workflow")
        boto3.client("sagemaker", region_name=self.settings.aws_region).stop_training_job(
            TrainingJobName=name
        )
        return {"job_name": name, "state": "StopRequested"}
