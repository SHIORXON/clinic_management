from django.db import migrations

# Boshlang'ich rollar (nomi, izoh, ruxsatlar). Migratsiya o'z nusxasini saqlaydi: keyin kod o'zgarsa ham eski holat buziladi.
DEFAULTS = [
    ("Oddiy xodim", "Faqat o'z topshiriq, davomat, bonus va jarimalari", []),
    ("Bo'lim boshlig'i", "Topshiriq beradi va tasdiqlaydi, davomatni ko'radi",
     ["dashboard.view", "attendance.view", "tasks.view", "tasks.manage", "bonuses.view", "discipline.view"]),
    ("Menejer", "Boshqaruv paneli, xodimlar, davomat, hisobotlar; topshiriq beradi",
     ["dashboard.view", "employees.view", "attendance.view", "tasks.view", "tasks.manage", "reports.view"]),
    ("Kadrlar bo'limi", "Xodimlarni qo'shadi va tahrirlaydi",
     ["dashboard.view", "employees.view", "employees.manage", "attendance.view", "reports.view"]),
    ("Buxgalter", "Davomat, bonus, jarima va hisobotlarni ko'radi",
     ["dashboard.view", "attendance.view", "bonuses.view", "discipline.view", "reports.view"]),
    ("Bonus va jarima beruvchi", "Bonus va jarima yozadi",
     ["attendance.view", "bonuses.manage", "discipline.manage"]),
]


def _normalize(codes):
    out = set(codes or [])
    for c in list(out):
        if c.endswith(".manage"):
            out.add(c[:-7] + ".view")
    return sorted(out)


def create_roles(apps, schema_editor):
    AccessRole = apps.get_model("employees", "AccessRole")
    Profile = apps.get_model("employees", "EmployeeProfile")
    admin_role, _ = AccessRole.objects.get_or_create(
        name="Administrator", defaults={"is_admin": True, "description": "To'liq huquq (hamma narsa)"}
    )
    roles = {}
    for name, desc, perms in DEFAULTS:
        r, _ = AccessRole.objects.get_or_create(name=name, defaults={"description": desc, "permissions": perms})
        roles[tuple(_normalize(r.permissions))] = r

    custom = 0
    for p in Profile.objects.filter(access_role__isnull=True):
        if p.role == "admin":
            p.access_role = admin_role
        else:
            key = tuple(_normalize(p.permissions))
            role = roles.get(key)
            if role is None:  # mos tayyor rol yo'q: shu ruxsatlar to'plami uchun "Maxsus" rol
                custom += 1
                role = AccessRole.objects.create(
                    name=f"Maxsus {custom}", description="Eski ruxsatlardan avtomatik yaratilgan", permissions=list(key)
                )
                roles[key] = role
            p.access_role = role
            p.permissions = []
        p.save(update_fields=["access_role", "permissions"])


class Migration(migrations.Migration):

    dependencies = [
        ("employees", "0005_accessrole_avatar"),
    ]

    operations = [
        migrations.RunPython(create_roles, migrations.RunPython.noop),
    ]
