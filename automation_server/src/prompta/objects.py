import os
from pathlib import Path
import boto3


def storage():
    path = os.getenv("PRODUCT_STORAGE_SECRET_FILE")
    secret = (
        Path(path).read_text().strip()
        if path
        else os.environ["PRODUCT_STORAGE_PASSWORD"]
    )
    return boto3.client(
        "s3",
        endpoint_url="http://objects:9000",
        region_name="us-east-1",
        aws_access_key_id=os.environ.get("PRODUCT_STORAGE_USER", "product-storage"),
        aws_secret_access_key=secret,
    )
