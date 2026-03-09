"""Role constants and permission helpers."""

ROLE_OWNER = "owner"
ROLE_ADMIN = "admin"
ROLE_EDITOR = "editor"
ROLE_APPROVER = "approver"
ROLE_VIEWER = "viewer"
ROLE_MEMBER_LEGACY = "member"

PROFILE_ROLE_VALUES = {
    ROLE_OWNER,
    ROLE_ADMIN,
    ROLE_EDITOR,
    ROLE_APPROVER,
    ROLE_VIEWER,
    ROLE_MEMBER_LEGACY,  # backward compatibility
}

CONTRACT_ROLE_VALUES = {
    ROLE_ADMIN,
    ROLE_EDITOR,
    ROLE_APPROVER,
    ROLE_VIEWER,
}


def normalize_profile_role(role: str | None, default: str = ROLE_VIEWER) -> str:
    value = (role or "").strip().lower()
    if value == ROLE_MEMBER_LEGACY:
        return ROLE_EDITOR
    if value in {ROLE_OWNER, ROLE_ADMIN, ROLE_EDITOR, ROLE_APPROVER, ROLE_VIEWER}:
        return value
    return default


def normalize_contract_role(role: str | None, default: str = ROLE_VIEWER) -> str:
    value = normalize_profile_role(role, default=default)
    if value == ROLE_OWNER:
        return ROLE_ADMIN
    if value in CONTRACT_ROLE_VALUES:
        return value
    return default


def is_admin_role(role: str | None) -> bool:
    return normalize_profile_role(role) in {ROLE_OWNER, ROLE_ADMIN}


def can_edit_contract(role: str | None) -> bool:
    return normalize_profile_role(role) in {ROLE_OWNER, ROLE_ADMIN, ROLE_EDITOR}
