import json
from io import BytesIO
from unittest.mock import Mock

import boto3
import pytest
from botocore.stub import Stubber

from davinci.schemas import ArtifactReference, TrainingRecipe
from davinci.storage import DynamoStore


def test_sagemaker_request_matches_sdk_contract(setup):
    client, _, settings = setup
    recipe = TrainingRecipe(
        recipe_id="train",
        version="v1",
        model_id="model",
        image_uri="123456789012.dkr.ecr.us-east-1.amazonaws.com/train@sha256:" + "a" * 64,
        entrypoint=["python", "/opt/program/train.py"],
        hyperparameters={"epochs": "2"},
        channels={"train": "s3://datasets/rev-1/train/"},
        dataset_revision="rev-1",
        instance_type="ml.m5.large",
    )
    request = client.app.state.training.build_request("team-a", "run-1", recipe)
    aws = boto3.client("sagemaker", region_name=settings.aws_region)
    with Stubber(aws) as stub:
        stub.add_response(
            "create_training_job",
            {
                "TrainingJobArn": "arn:aws:sagemaker:us-east-1:123456789012:training-job/"
                + request["TrainingJobName"]
            },
            request,
        )
        aws.create_training_job(**request)
        stub.assert_no_pending_responses()


def test_dynamodb_query_follows_all_pages():
    store = object.__new__(DynamoStore)
    store.table = Mock()
    store.table.query.side_effect = [
        {"Items": [{"data": json.dumps({"n": 1})}], "LastEvaluatedKey": {"pk": "p", "sk": "1"}},
        {"Items": [{"data": json.dumps({"n": 2})}]},
    ]
    assert store.query("p") == [{"n": 1}, {"n": 2}]
    assert store.table.query.call_args_list[1].kwargs["ExclusiveStartKey"] == {"pk": "p", "sk": "1"}


def test_recipe_s3_hash_and_version_checked(setup, monkeypatch):
    client, _, _ = setup
    aws = Mock()
    aws.get_object.return_value = {"Body": BytesIO(b'{"not": "the expected recipe"}')}
    monkeypatch.setattr("davinci.training.boto3.client", lambda *a, **k: aws)
    reference = ArtifactReference(
        bucket="datasets", key="recipe.json", version_id="version-1", sha256="0" * 64
    )
    with pytest.raises(ValueError, match="SHA-256"):
        client.app.state.training.from_s3(reference)
    assert aws.get_object.call_args.kwargs["VersionId"] == "version-1"


def test_s3_model_registration_preserves_immutability(setup, monkeypatch, model):
    import hashlib

    client, _, _ = setup
    body = json.dumps(model).encode()
    aws = Mock()
    aws.get_object.return_value = {"Body": BytesIO(body)}
    monkeypatch.setattr("boto3.client", lambda *a, **k: aws)
    response = client.post(
        "/v1/models/from-s3",
        headers={"Authorization": "Bearer admin-token"},
        json={
            "bucket": "datasets",
            "key": "model.json",
            "version_id": "v1",
            "sha256": hashlib.sha256(body).hexdigest(),
        },
    )
    assert response.status_code == 201
    assert (
        response.json()["definition"]
        == client.app.state.gateway.resolve("team-a", "length", "v1")["definition"]
    )
