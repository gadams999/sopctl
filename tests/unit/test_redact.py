"""Unit tests for the process-wide Redactor (T007; research R16, FR-035)."""

import pytest

from sopctl.core.redact import MASK, PEM_MASK, Redactor, get_redactor

CANARY = "canary-secret-value-0123456789"


@pytest.fixture
def redactor() -> Redactor:
    return Redactor()


def feed(r: Redactor, text: str) -> str:
    """Feed a full line (with newline) and return the emitted text."""
    return r.redact(text + "\n") + r.flush()


class TestRegisteredValues:
    def test_registered_exact_value_is_masked(self, redactor: Redactor) -> None:
        redactor.register(CANARY)
        out = feed(redactor, f"creating access key with secret {CANARY} done")
        assert CANARY not in out
        assert MASK in out

    def test_registration_is_idempotent(self, redactor: Redactor) -> None:
        redactor.register(CANARY)
        redactor.register(CANARY)
        out = feed(redactor, f"value {CANARY}")
        assert CANARY not in out

    def test_unregistered_text_passes_through(self, redactor: Redactor) -> None:
        out = feed(redactor, "terraform apply finished with 41 changes")
        assert out == "terraform apply finished with 41 changes\n"

    def test_short_values_are_not_registered(self, redactor: Redactor) -> None:
        # Short values like "root" would over-mask ordinary output.
        redactor.register("root")
        redactor.register("")
        out = feed(redactor, "ssh_user is root, applied as root")
        assert out == "ssh_user is root, applied as root\n"

    def test_values_split_across_stream_chunks_are_masked(self, redactor: Redactor) -> None:
        redactor.register(CANARY)
        emitted = redactor.redact(f"before {CANARY[:12]}")
        assert CANARY[:12] not in emitted  # partial line is held back
        emitted += redactor.redact(f"{CANARY[12:]} after\n")
        assert CANARY not in emitted
        assert MASK in emitted

    def test_pattern_match_split_across_chunks_is_masked(self, redactor: Redactor) -> None:
        head = "export AWS_SECRET_ACCESS_KEY=" + "A" * 10
        emitted = redactor.redact(head[:20])
        emitted += redactor.redact(head[20:] + " tail\n")
        assert "A" * 10 not in emitted
        assert "AWS_SECRET_ACCESS_KEY" in emitted


class TestPatterns:
    def test_aws_secret_access_key_env(self, redactor: Redactor) -> None:
        out = feed(redactor, "export AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMIEXAMPLEKEY")
        assert "wJalrXUtnFEMIEXAMPLEKEY" not in out
        assert "AWS_SECRET_ACCESS_KEY" in out
        assert MASK in out

    def test_aws_secret_access_key_yaml_style(self, redactor: Redactor) -> None:
        out = feed(redactor, "AWS_SECRET_ACCESS_KEY: wJalrXUtnFEMIEXAMPLEKEY")
        assert "wJalrXUtnFEMIEXAMPLEKEY" not in out
        assert MASK in out

    def test_authorization_bearer_header(self, redactor: Redactor) -> None:
        out = feed(redactor, "Authorization: Bearer eyJhbGci-sensitive.payload.sig")
        assert "eyJhbGci-sensitive" not in out
        assert "Authorization: Bearer" in out
        assert MASK in out

    def test_nebius_v0_token(self, redactor: Redactor) -> None:
        out = feed(redactor, "token: v0.abcdef0123456789abcdef0123456789")
        assert "abcdef0123456789abcdef0123456789" not in out
        assert MASK in out

    def test_nebius_ne1_token(self, redactor: Redactor) -> None:
        out = feed(redactor, "access ne1.payloadpayload.payloadpayloadpart")
        assert "payloadpayload" not in out
        assert MASK in out

    def test_nebius_nd1_credential(self, redactor: Redactor) -> None:
        out = feed(redactor, "credential nd1.payloadpayload.signaturepart")
        assert "signaturepart" not in out
        assert MASK in out

    def test_json_token_field(self, redactor: Redactor) -> None:
        out = feed(redactor, '{"name": "demo", "token": "s3cr3t-token-value"}')
        assert "s3cr3t-token-value" not in out
        assert '"token"' in out
        assert MASK in out

    def test_json_secret_field(self, redactor: Redactor) -> None:
        out = feed(redactor, '{"client": "x", "secret": "***"}')
        assert "hunter2-token" not in out
        assert '"secret"' in out
        assert MASK in out

    def test_json_non_secret_fields_survive(self, redactor: Redactor) -> None:
        out = feed(redactor, '{"name": "demo", "environment": "dev"}')
        assert out == '{"name": "demo", "environment": "dev"}\n'


class TestPemBlocks:
    def test_pem_private_key_block_is_masked(self, redactor: Redactor) -> None:
        pem = "\n".join(
            [
                "-----BEGIN OPENSSH PRIVATE KEY-----",
                "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAA",
                "AAMAAAABAAEAAAdjZW50ZXJlZC1rZXktbWF0ZXJpYWwtaGVyZQ==",
                "-----END OPENSSH PRIVATE KEY-----",
            ]
        )
        out = feed(redactor, f"before\n{pem}\nafter")
        assert "b3BlbnNzaC1rZXktdjE" not in out
        assert "AAAAMAAAABAAEAAAdjZW50ZXJlZC1rZXktbWF0ZXJpYWwtaGVyZQ" not in out
        assert "before" in out and "after" in out
        assert PEM_MASK in out

    def test_pem_block_spanning_chunks(self, redactor: Redactor) -> None:
        redactor.redact("-----BEGIN RSA PRIVATE KEY-----\nSEKRITKEYMATER")
        out = redactor.redact("IALINE\n-----END RSA PRIVATE KEY-----\nvisible\n") + redactor.flush()
        assert "SEKRITKEYMATER" not in out
        assert "IALINE" not in out
        assert "visible" in out
        assert PEM_MASK in out

    def test_plain_text_untouched(self, redactor: Redactor) -> None:
        out = feed(redactor, "just a log line about modules/k8s")
        assert PEM_MASK not in out


class TestStreams:
    def test_new_stream_shares_registered_values(self, redactor: Redactor) -> None:
        # The subprocess runner gives each stream its own buffered view.
        stream = redactor.new_stream()
        redactor.register(CANARY)  # registered after the stream was created
        out = stream.redact(f"value {CANARY}\n")
        assert CANARY not in out
        assert MASK in out

    def test_streams_have_independent_buffers(self, redactor: Redactor) -> None:
        a = redactor.new_stream()
        b = redactor.new_stream()
        a.redact("half of a line")  # buffered in a only
        assert b.redact("\n") == "\n"
        assert a.redact(" done\n") == "half of a line done\n"

    def test_contains_registered(self, redactor: Redactor) -> None:
        redactor.register(CANARY)
        assert redactor.contains_registered(f"x {CANARY} y")
        assert not redactor.contains_registered("nothing to see")


class TestSingleton:
    def test_get_redactor_is_process_wide(self) -> None:
        a = get_redactor()
        b = get_redactor()
        assert a is b

    def test_singleton_masks_registered_value(self) -> None:
        r = get_redactor()
        r.register("singleton-canary-value-987654")
        out = r.redact("value singleton-canary-value-987654\n") + r.flush()
        assert "singleton-canary-value-987654" not in out
        assert MASK in out
