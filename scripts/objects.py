"""Stream a portable archive of the private bucket through stdin/stdout."""
import argparse
import hashlib
import io
import json
import os
import sys
import tarfile

from backend.core import storage


def append(archive, name, payload):
    item = tarfile.TarInfo(name)
    item.size = len(payload)
    archive.addfile(item, io.BytesIO(payload))


def verify_assets():
    from backend.core import db
    bucket = os.environ["S3_BUCKET"]
    with db.connect() as conn:
        for row in conn.execute("SELECT object_key, size_bytes, sha256 FROM assets"):
            obj = storage.client().get_object(Bucket=bucket, Key=row["object_key"])
            digest = hashlib.sha256()
            with obj["Body"] as stream:
                for block in iter(lambda: stream.read(1 << 20), b""):
                    digest.update(block)
            if obj["ContentLength"] != row["size_bytes"] or digest.hexdigest() != row["sha256"]:
                raise ValueError("Asset integrity check failed: " + row["object_key"])


def export_objects():
    bucket = os.environ["S3_BUCKET"]
    pages = storage.client().get_paginator("list_objects_v2").paginate(Bucket=bucket)
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|gz") as archive:
        for page in pages:
            for row in page.get("Contents", []):
                key = row["Key"]
                obj = storage.client().get_object(Bucket=bucket, Key=key)
                with obj["Body"] as stream:
                    data = stream.read()
                meta = {"key": key, "type": obj["ContentType"], "sha256": hashlib.sha256(data).hexdigest()}
                append(archive, "metadata.json", json.dumps(meta).encode())
                append(archive, "image", data)
        append(archive, "complete", b"")


def restore_objects():
    bucket = os.environ["S3_BUCKET"]
    pages = storage.client().get_paginator("list_objects_v2").paginate(Bucket=bucket)
    existing = {row["Key"] for page in pages for row in page.get("Contents", [])}
    meta = None
    complete = False
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|gz") as archive:
        for item in archive:
            if not item.isfile() or complete:
                raise ValueError("Invalid object archive")
            data = archive.extractfile(item).read()
            if item.name == "metadata.json" and meta is None:
                meta = json.loads(data)
            elif item.name == "image" and meta is not None:
                if hashlib.sha256(data).hexdigest() != meta["sha256"]:
                    raise ValueError("Image checksum mismatch")
                key = meta["key"]
                if key in existing:
                    obj = storage.client().get_object(Bucket=bucket, Key=key)
                    with obj["Body"] as stream:
                        same = hashlib.sha256(stream.read()).hexdigest() == meta["sha256"]
                    if not same or obj["ContentType"] != meta["type"]:
                        raise ValueError("Refusing to overwrite a different object: " + key)
                    existing.remove(key)
                else:
                    storage.put(key, data, meta["type"])
                meta = None
            elif item.name == "complete" and meta is None:
                complete = True
            else:
                raise ValueError("Invalid object archive order")
    if existing:
        raise ValueError("Restore destination contains unrelated objects")
    if not complete:
        raise ValueError("Incomplete object archive")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["export", "restore", "verify"])
    action = parser.parse_args().action
    if action == "verify":
        verify_assets()
    elif action == "export":
        export_objects()
    else:
        restore_objects()
