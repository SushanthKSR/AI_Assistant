from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from davinci.schemas import TrainingRecipe
from davinci.service import ServiceError


@pytest.fixture
def recipe():
    return TrainingRecipe(
        recipe_id="train",
        version="v1",
        model_id="classifier",
        image_uri="123456789012.dkr.ecr.us-east-1.amazonaws.com/train@sha256:" + "a" * 64,
        entrypoint=["python", "/opt/program/train.py"],
        hyperparameters={"epochs": "3", "learning_rate": "0.001"},
        channels={"train": "s3://datasets/revision-1/train/"},
        dataset_revision="revision-1",
        instance_type="ml.m5.large",
        max_runtime_seconds=600,
        trainable_components=["classifier_head"],
    )


def test_plan_preserves_recipe_and_does_not_call_aws(setup, recipe, monkeypatch):
    client, _, _ = setup
    aws = Mock(side_effect=AssertionError("No AWS call expected"))
    monkeypatch.setattr("davinci.training.boto3.client", aws)
    request = client.app.state.training.build_request("team-a", "run-1", recipe)
    assert request["HyperParameters"]["epochs"] == "3"
    assert request["StoppingCondition"] == {"MaxRuntimeInSeconds": 600}
    assert request["AlgorithmSpecification"]["ContainerEntrypoint"] == recipe.entrypoint
    assert request["HyperParameters"]["davinci_trainable_components"] == '["classifier_head"]'
    assert request["EnableNetworkIsolation"]


def test_training_deduplication_and_immutable_recipe(setup, recipe, monkeypatch):
    client, _, _ = setup
    aws = Mock()
    monkeypatch.setattr("davinci.training.boto3.client", lambda *a, **k: aws)
    training = client.app.state.training
    first = training.start("team-a", "run-1", recipe)
    second = training.start("team-a", "run-1", recipe)
    assert first == second
    calls = aws.start_execution.call_args_list
    assert calls[0] == calls[1]  # Same execution name AND exact input for AWS idempotency.
    with pytest.raises(ServiceError, match="different recipe"):
        training.start("team-a", "run-1", recipe.model_copy(update={"max_runtime_seconds": 900}))


def test_unapproved_training_data_rejected(setup, recipe):
    client, _, _ = setup
    with pytest.raises(ValueError, match="approved"):
        client.app.state.training.build_request(
            "team-a", "run-1", recipe.model_copy(update={"channels": {"train": "s3://other/data/"}})
        )


def test_worker_submits_only_missing_job(setup, recipe, monkeypatch):
    client, _, _ = setup
    aws = Mock()
    monkeypatch.setattr("davinci.training.boto3.client", lambda *a, **k: aws)
    training = client.app.state.training
    run = training.start("team-a", "run-1", recipe)
    aws.describe_training_job.side_effect = ClientError(
        {"Error": {"Code": "ValidationException", "Message": "Could not find training job"}},
        "DescribeTrainingJob",
    )
    event = {"tenant": "team-a", "job_name": run["job_name"]}
    assert training.worker(event)["state"] == "InProgress"
    aws.describe_training_job.side_effect = None
    aws.describe_training_job.return_value = {
        "TrainingJobStatus": "Completed",
        "ModelArtifacts": {"S3ModelArtifacts": "s3://artifacts/model"},
    }
    assert training.worker(event)["state"] == "Completed"
    assert aws.create_training_job.call_count == 1


def test_worker_does_not_treat_access_denied_as_missing(setup, recipe, monkeypatch):
    client, _, _ = setup
    aws = Mock()
    monkeypatch.setattr("davinci.training.boto3.client", lambda *a, **k: aws)
    training = client.app.state.training
    run = training.start("team-a", "run-1", recipe)
    aws.describe_training_job.side_effect = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "denied"}}, "DescribeTrainingJob"
    )
    with pytest.raises(ClientError):
        training.worker({"tenant": "team-a", "job_name": run["job_name"]})
    aws.create_training_job.assert_not_called()
