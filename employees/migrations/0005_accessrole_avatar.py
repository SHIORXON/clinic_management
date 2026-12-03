import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("employees", "0004_employeeprofile_permissions"),
    ]

    operations = [
        migrations.CreateModel(
            name="AccessRole",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=60, unique=True, verbose_name="Rol nomi")),
                ("description", models.CharField(blank=True, max_length=200, verbose_name="Izoh")),
                ("permissions", models.JSONField(blank=True, default=list, verbose_name="Ruxsatlar")),
                ("is_admin", models.BooleanField(default=False, verbose_name="To'liq huquq (administrator)")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"verbose_name": "Rol", "verbose_name_plural": "Rollar", "ordering": ["-is_admin", "name"]},
        ),
        migrations.AddField(
            model_name="employeeprofile",
            name="access_role",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="employees", to="employees.accessrole", verbose_name="Rol",
            ),
        ),
        migrations.AddField(
            model_name="employeeprofile",
            name="avatar",
            field=models.ImageField(blank=True, null=True, upload_to="avatars/", verbose_name="Profil rasmi"),
        ),
    ]
