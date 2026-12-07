import os
from functools import lru_cache

import boto3
from botocore.config import Config


@lru_cache
def client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT"],
        region_name="us-east-1",
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def put(key: str, data: bytes, content_type: str) -> None:
    client().put_object(Bucket=os.environ["S3_BUCKET"], Key=key, Body=data, ContentType=content_type)


def get(key: str) -> bytes:
    response = client().get_object(Bucket=os.environ["S3_BUCKET"], Key=key)
    with response["Body"] as stream:
        return stream.read()
