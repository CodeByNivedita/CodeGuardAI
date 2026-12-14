import pytest

from codeguard.execution.output import (
    MAX_OUTPUT_BYTES,
    MAX_OUTPUT_CHARS,
    REDACTED,
    TRUNCATED,
    sanitize_output,
)


def test_normal_output():
    assert sanitize_output(b"On branch develop") == (
        "On branch develop"
    )


def test_empty_output():
    assert sanitize_output(b"") == ""


def test_windows_newlines():
    assert sanitize_output(b"first\r\nsecond") == (
        "first\nsecond"
    )


def test_unicode_output():
    text = "Hello नमस्ते"
    assert sanitize_output(text.encode("utf-8")) == text


@pytest.mark.parametrize(
    "data",
    [
        b"password=synthetic123",
        b"PASSWORD: synthetic123",
        b"token=synthetic123",
        b"secret=synthetic123",
        b"api_key=synthetic123",
        b"api-key: synthetic123",
        b"access_key=synthetic123",
        b"Authorization: Bearer synthetic123",
        b"Bearer synthetic123",
    ],
)
def test_sensitive_assignments(data):
    result = sanitize_output(data)

    assert "synthetic123" not in result
    assert REDACTED in result


@pytest.mark.parametrize(
    "secret",
    [
        "ghp_syntheticToken123456",
        "github_pat_syntheticToken123456",
        "sk-syntheticToken123456789",
        "AKIAABCDEFGHIJKLMNOP",
        "eyJabc.def.ghi",
    ],
)
def test_token_redaction(secret):
    result = sanitize_output(secret.encode("utf-8"))

    assert secret not in result
    assert REDACTED in result


def test_url_credentials():
    data = (
        b"https://testuser:synthetic123@"
        b"github.com/example/repo"
    )

    result = sanitize_output(data)

    assert "testuser" not in result
    assert "synthetic123" not in result
    assert REDACTED in result


def test_private_key_redaction():
    data = (
        b"-----BEGIN RSA PRIVATE KEY-----\n"
        b"synthetic-key-material\n"
        b"-----END RSA PRIVATE KEY-----"
    )

    assert sanitize_output(data) == REDACTED


@pytest.mark.parametrize(
    "character",
    [
        "\x00",
        "\x01",
        "\x07",
        "\x08",
        "\x0b",
        "\x0c",
        "\x1b",
        "\x7f",
        "\x9b",
        "\u202e",
        "\u200b",
        "\u2066",
        "\u2028",
        "\u2029",
    ],
)
def test_unsafe_terminal_characters(character):
    text = f"before{character}after"

    result = sanitize_output(text.encode("utf-8"))

    assert character not in result


def test_ansi_escape_removal():
    data = b"\x1b[31mDanger\x1b[0m"

    result = sanitize_output(data)

    assert "\x1b" not in result
    assert "Danger" in result


def test_tab_normalization():
    assert sanitize_output(b"first\tsecond") == (
        "first second"
    )


def test_invalid_utf8():
    assert sanitize_output(b"\xff\xfe") == REDACTED


def test_exact_output_limit():
    data = b"A" * MAX_OUTPUT_BYTES

    result = sanitize_output(data)

    assert len(result) == MAX_OUTPUT_CHARS


def test_oversized_output():
    data = b"A" * (MAX_OUTPUT_BYTES + 1)

    assert sanitize_output(data) == (
        REDACTED + TRUNCATED
    )


def test_truncated_output():
    result = sanitize_output(
        b"partial-sensitive-value",
        truncated=True,
    )

    assert result == REDACTED + TRUNCATED


def test_secret_at_capture_boundary():
    data = (
        b"A" * MAX_OUTPUT_BYTES
        + b"password=synthetic123"
    )

    result = sanitize_output(data)

    assert "synthetic123" not in result
    assert result == REDACTED + TRUNCATED


@pytest.mark.parametrize(
    "data",
    [
        None,
        "plain string",
        123,
        True,
        bytearray(b"test"),
        [],
        {},
    ],
)
def test_invalid_input_types(data):
    with pytest.raises(TypeError):
        sanitize_output(data)


@pytest.mark.parametrize(
    "flag",
    [None, 0, 1, "true", []],
)
def test_invalid_truncation_flag(flag):
    with pytest.raises(TypeError):
        sanitize_output(
            b"test",
            truncated=flag,
        )