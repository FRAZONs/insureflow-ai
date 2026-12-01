from app.domain.passwords import password_issues
from app.domain.tokens import hash_token, new_refresh_token


def test_valid_password_has_no_issues():
    """FR-ID-02: a long password with letters and digits passes."""
    assert password_issues("Correct-Horse-42") == []


def test_short_password_rejected():
    """FR-ID-02: minimum length 10."""
    assert any("at least 10" in i for i in password_issues("abc123"))


def test_password_needs_letter_and_digit():
    """FR-ID-02: letter and digit required."""
    assert "must contain a digit" in password_issues("abcdefghijkl")
    assert "must contain a letter" in password_issues("123456789012")


def test_common_password_rejected():
    """FR-ID-02: common passwords are denied."""
    assert "is too common" in password_issues("Password123")


def test_password_containing_email_name_rejected():
    """FR-ID-02: must not embed the email local part."""
    assert "must not contain your email name" in password_issues("ashaRao2026xx", "asharao@example.com")


def test_refresh_tokens_are_random_and_hashed():
    """FR-ID-03: refresh tokens are opaque and stored hashed."""
    a, b = new_refresh_token(), new_refresh_token()
    assert a != b and len(a) >= 60
    assert hash_token(a) != a and len(hash_token(a)) == 64
