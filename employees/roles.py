from .models import AccessRole

DEFAULT_ROLE_NAME = "Oddiy xodim"
ADMIN_ROLE_NAME = "Administrator"


def admin_role():
    role, _ = AccessRole.objects.get_or_create(
        name=ADMIN_ROLE_NAME, defaults={"is_admin": True, "description": "To'liq huquq (hamma narsa)"}
    )
    if not role.is_admin:
        role.is_admin = True
        role.save(update_fields=["is_admin"])
    return role


def default_role():
    """Yangi xodimga beriladigan rol (hech qanday qo'shimcha ruxsatsiz)."""
    role, _ = AccessRole.objects.get_or_create(name=DEFAULT_ROLE_NAME, defaults={"permissions": []})
    return role
