from dataclasses import dataclass

from fastapi import Header, HTTPException, status


@dataclass(frozen=True)
class ExecutionContext:
    tenant_id: str
    user_id: str
    roles: tuple[str, ...]
    app_id: str | None = None


def get_execution_context(
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-Id"),
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    x_user_roles: str | None = Header(default=None, alias="X-User-Roles"),
    x_app_id: str | None = Header(default=None, alias="X-App-Id"),
) -> ExecutionContext:
    if not x_tenant_id or not x_tenant_id.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error_code": "MISSING_TENANT_HEADER",
                "message": "Missing required trusted header: X-Tenant-Id",
            },
        )
    if not x_user_roles or not x_user_roles.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error_code": "MISSING_ROLES_HEADER",
                "message": "Missing required trusted header: X-User-Roles",
            },
        )

    roles = tuple(role.strip() for role in x_user_roles.split(",") if role.strip())
    if not roles:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error_code": "INVALID_ROLES_HEADER",
                "message": "Header X-User-Roles must contain at least one role",
            },
        )

    return ExecutionContext(
        tenant_id=x_tenant_id.strip(),
        user_id=(x_user_id or "anonymous").strip(),
        roles=roles,
        app_id=x_app_id.strip() if x_app_id and x_app_id.strip() else None,
    )
