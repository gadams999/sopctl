"""Exercises the shared test fixtures themselves (T017)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_moto_s3_server_round_trip(moto_s3_server: str) -> None:
    """The endpoint the storage code will receive works for a basic flow."""
    import boto3

    client = boto3.client(
        "s3",
        endpoint_url=moto_s3_server,
        region_name="us-east-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    client.create_bucket(Bucket="tfstate-slurm-k8s-test")
    client.put_object(Bucket="tfstate-slurm-k8s-test", Key="sopctl-owner.json", Body=b"{}")
    listed = client.list_objects_v2(Bucket="tfstate-slurm-k8s-test")
    assert [obj["Key"] for obj in listed["Contents"]] == ["sopctl-owner.json"]


def test_canary_secrets_are_registered(canary_secrets: tuple[str, ...]) -> None:
    from sopctl.core.redact import get_redactor

    redactor = get_redactor()
    assert canary_secrets
    for value in canary_secrets:
        assert redactor.contains_registered(value)
        assert value not in redactor.mask_line(f"use {value} now")


def test_fake_cloud_puts_wrappers_first_on_path(fake_cloud) -> None:
    resolved = shutil.which("nebius")
    assert resolved == str(REPO_ROOT / "tests" / "fakes" / "bin" / "nebius")
    # The wrapper runs and logs the call even without recorded fixtures.
    proc = subprocess.run(["nebius", "iam", "whoami"], capture_output=True, text=True)
    assert proc.returncode != 0
    assert "no fixtures" in proc.stderr or "no matching rule" in proc.stderr
    assert fake_cloud.calls("nebius"), "the call must appear in the log"
