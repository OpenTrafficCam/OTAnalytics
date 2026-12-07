"""Tests for S3Store."""

from aiobotocore.stub import AioStubber

from OTAnalytics.plugin_s3.store import S3Store
from tests.utils.builders.s3_config_builder import create_s3_config

TENANT_BUCKET = "hoylab00:otcloud"
KEY = "project-1/site-1/orthophoto.png"


def create_target(bucket: str) -> S3Store:
    return S3Store(create_s3_config(bucket=bucket))


class TestS3Store:
    async def test_client_accepts_bucket_of_another_ceph_tenant(self) -> None:
        """Ceph addresses another tenant's bucket as "<tenant>:<bucket>"."""
        target = create_target(TENANT_BUCKET)

        async with target.client() as client:
            with AioStubber(client) as stubber:
                stubber.add_response(
                    "head_object", {}, {"Bucket": TENANT_BUCKET, "Key": KEY}
                )

                actual = await client.head_object(Bucket=target.bucket, Key=KEY)

                stubber.assert_no_pending_responses()
        assert actual == {}
