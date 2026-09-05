"""Serialize cooperating alias writers; crashed remote locks need explicit recovery."""
from __future__ import annotations

import hashlib
import os
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse


@contextmanager
def promotion_lock(model_name: str, tracking_uri: str):
    table_name = os.environ.get("PROMOTION_LOCK_TABLE")
    key = hashlib.sha256(f"{tracking_uri.rstrip('/')}|{model_name}".encode()).hexdigest()
    if table_name:
        import boto3

        table = boto3.resource("dynamodb").Table(table_name)
        owner = uuid.uuid4().hex
        # No TTL: expiring a lock while its writer runs would allow two writers.
        table.put_item(Item={"lock_key": key, "owner": owner, "model": model_name},
                       ConditionExpression="attribute_not_exists(lock_key)")
        try:
            yield
        finally:
            table.delete_item(Key={"lock_key": key},
                              ConditionExpression="#owner = :owner",
                              ExpressionAttributeNames={"#owner": "owner"},
                              ExpressionAttributeValues={":owner": owner})
        return
    if (urlparse(tracking_uri).hostname not in {"localhost", "127.0.0.1", "mlflow"}
            or os.environ.get("AWS_BATCH_JOB_ID") or os.environ.get("AWS_EXECUTION_ENV")):
        raise RuntimeError("PROMOTION_LOCK_TABLE obligatorio para promociones distribuidas")
    import fcntl

    directory = Path(os.environ.get("PROMOTION_LOCK_DIR", "/tmp/ml-training-promotion-locks"))
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / key).open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
