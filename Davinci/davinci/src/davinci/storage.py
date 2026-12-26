"""Small shared JSON store. Conditional inserts provide cross-process request claims."""

import json
import sqlite3
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

from davinci.config import Settings


class SQLiteStore:
    def __init__(self, directory: str):
        Path(directory).mkdir(parents=True, exist_ok=True)
        self.path = str(Path(directory) / "davinci.db")
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                "CREATE TABLE IF NOT EXISTS records (pk TEXT, sk TEXT, data TEXT, "
                "PRIMARY KEY(pk, sk))"
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def get(self, pk, sk):
        with self.connect() as db:
            row = db.execute("SELECT data FROM records WHERE pk=? AND sk=?", (pk, sk)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, pk, sk, value, *, create=False):
        statement = "INSERT" if create else "INSERT OR REPLACE"
        try:
            with self.connect() as db:
                db.execute(
                    f"{statement} INTO records VALUES (?, ?, ?)",
                    (pk, sk, json.dumps(value, allow_nan=False)),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def query(self, pk, start="", end="\uffff"):
        with self.connect() as db:
            rows = db.execute(
                "SELECT data FROM records WHERE pk=? AND sk BETWEEN ? AND ? ORDER BY sk",
                (pk, start, end),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]


class DynamoStore:
    def __init__(self, settings: Settings):
        self.table = boto3.resource("dynamodb", region_name=settings.aws_region).Table(
            settings.table_name
        )

    def get(self, pk, sk):
        item = self.table.get_item(Key={"pk": pk, "sk": sk}, ConsistentRead=True).get("Item")
        return json.loads(item["data"]) if item else None

    def put(self, pk, sk, value, *, create=False):
        args = {"Item": {"pk": pk, "sk": sk, "data": json.dumps(value, allow_nan=False)}}
        if create:
            args["ConditionExpression"] = "attribute_not_exists(pk)"
        try:
            self.table.put_item(**args)
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def query(self, pk, start="", end="\uffff"):
        from boto3.dynamodb.conditions import Key

        args = {
            "KeyConditionExpression": Key("pk").eq(pk) & Key("sk").between(start, end),
            "ConsistentRead": True,
        }
        values = []
        while True:
            result = self.table.query(**args)
            values.extend(json.loads(item["data"]) for item in result.get("Items", []))
            if not result.get("LastEvaluatedKey"):
                return values
            args["ExclusiveStartKey"] = result["LastEvaluatedKey"]


class Blobs:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.root = Path(settings.local_dir) / "blobs"
        self.s3 = (
            boto3.client("s3", region_name=settings.aws_region)
            if settings.backend == "aws"
            else None
        )

    def put(self, key, value):
        body = json.dumps(value, allow_nan=False).encode()
        if self.s3:
            self.s3.put_object(
                Bucket=self.settings.artifact_bucket,
                Key=key,
                Body=body,
                ContentType="application/json",
                ServerSideEncryption="AES256",
            )
        else:
            path = self.root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".tmp")
            temp.write_bytes(body)
            temp.replace(path)
        return key

    def get(self, key):
        if self.s3:
            return json.loads(
                self.s3.get_object(Bucket=self.settings.artifact_bucket, Key=key)["Body"].read()
            )
        return json.loads((self.root / key).read_bytes())


def make_store(settings):
    return DynamoStore(settings) if settings.backend == "aws" else SQLiteStore(settings.local_dir)
