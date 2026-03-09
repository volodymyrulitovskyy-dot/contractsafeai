"""Tests for auth admin email role overrides."""

from app.core.auth_roles import is_admin_email, parse_admin_emails, role_for_email


def test_parse_admin_emails_supports_csv():
    emails = parse_admin_emails(
        "volodymyr.ulitovskyy@gmail.com, another-admin@example.com ,,"
    )

    assert emails == {
        "volodymyr.ulitovskyy@gmail.com",
        "another-admin@example.com",
    }


def test_role_for_email_forces_admin():
    configured = "volodymyr.ulitovskyy@gmail.com,another-admin@example.com"
    assert role_for_email("volodymyr.ulitovskyy@gmail.com", "owner", configured) == "admin"
    assert role_for_email("regular@example.com", "owner", configured) == "owner"


def test_is_admin_email_is_case_insensitive():
    configured = "volodymyr.ulitovskyy@gmail.com"
    assert is_admin_email("VoLoDyMyR.ULITOVSKYY@GMAIL.COM", configured) is True
