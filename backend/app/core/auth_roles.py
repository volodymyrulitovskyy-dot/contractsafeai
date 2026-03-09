"""Role utilities for email-based admin overrides."""

from app.core.roles import normalize_profile_role


def parse_admin_emails(raw_emails: str) -> set[str]:
    return {email.strip().lower() for email in raw_emails.split(",") if email.strip()}


def is_admin_email(email: str, configured_admin_emails: str) -> bool:
    return email.strip().lower() in parse_admin_emails(configured_admin_emails or "")


def role_for_email(email: str, default_role: str, configured_admin_emails: str) -> str:
    if is_admin_email(email, configured_admin_emails):
        return "admin"
    return normalize_profile_role(default_role)
