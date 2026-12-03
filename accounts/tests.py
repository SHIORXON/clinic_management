from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from employees.models import AccessRole, EmployeeProfile
from employees.roles import admin_role, default_role

from . import rbac

User = get_user_model()
PW = "Str0ng-Pass-123"


def role_with(perms):
    """Shu ruxsatlar to'plamiga ega rol (bo'lmasa yaratiladi)."""
    if not perms:
        return default_role()
    key = ",".join(sorted(perms))
    r, _ = AccessRole.objects.get_or_create(name="T:" + key, defaults={"permissions": rbac.normalize(perms)})
    return r


def mk(username, role="employee", perms=None):
    u = User.objects.create_user(username=username, password=PW)
    ar = admin_role() if role == "admin" else role_with(perms)
    return EmployeeProfile.objects.create(user=u, full_name=username.title(), position="Lavozim", role=role, access_role=ar)


def cl(username):
    c = APIClient()
    assert c.login(username=username, password=PW)
    return c


class RbacUnitTests(APITestCase):
    def test_normalize(self):
        self.assertEqual(rbac.normalize(["tasks.manage", "zzz"]), ["tasks.view", "tasks.manage"])
        self.assertEqual(rbac.unknown(["tasks.view", "zzz"]), ["zzz"])

    def test_effective(self):
        self.assertEqual(set(mk("a1", "admin").effective_permissions()), set(rbac.ALL_CODES))
        self.assertEqual(mk("e1").effective_permissions(), [])
        self.assertTrue(mk("e2", perms=["bonuses.manage"]).can("bonuses.view"))


class RbacApiTests(APITestCase):
    def setUp(self):
        self.admin = mk("admin1", "admin")
        self.emp = mk("emp1")
        self.hr = mk("hr1", perms=["employees.manage"])
        self.rep = mk("rep1", perms=["reports.view", "dashboard.view"])
        self.a, self.e, self.h, self.r = cl("admin1"), cl("emp1"), cl("hr1"), cl("rep1")

    def test_me_has_permissions(self):
        self.assertEqual(self.e.get("/api/auth/me/").data["permissions"], [])
        self.assertIn("settings.manage", self.a.get("/api/auth/me/").data["permissions"])
        self.assertEqual(self.h.get("/api/auth/me/").data["permissions"], ["employees.view", "employees.manage"])

    def test_catalog_only_for_employee_managers(self):
        self.assertEqual(self.e.get("/api/auth/permissions/").status_code, 403)
        self.assertEqual(self.h.get("/api/auth/permissions/").status_code, 200)

    def test_admin_assigns_role_on_create_and_update(self):
        boss = role_with(["tasks.manage", "reports.view"])
        r = self.a.post("/api/employees/", {
            "username": "new1", "password": PW, "full_name": "Yangi", "position": "Hamshira", "access_role": boss.id,
        }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["permissions"], ["tasks.view", "tasks.manage", "reports.view"])
        self.assertEqual(r.data["role"], "employee")
        r = self.a.patch(f"/api/employees/{r.data['id']}/", {"access_role": role_with(["bonuses.view"]).id}, format="json")
        self.assertEqual(r.data["permissions"], ["bonuses.view"])

    def test_default_role_when_not_given(self):
        r = self.a.post("/api/employees/", {"username": "n2", "password": PW, "full_name": "N", "position": "P"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["access_role_name"], default_role().name)

    def test_admin_role_makes_admin(self):
        r = self.a.patch(f"/api/employees/{self.emp.id}/", {"access_role": admin_role().id}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["role"], "admin")
        self.assertIn("settings.manage", r.data["permissions"])
        self.emp.refresh_from_db()
        self.assertTrue(self.emp.is_admin)
        # eski usul (role=admin) ham ishlaydi
        r = self.a.patch(f"/api/employees/{self.rep.id}/", {"role": "admin"}, format="json")
        self.assertEqual(r.data["role"], "admin")

    def test_manager_cannot_grant_role(self):
        r = self.h.patch(f"/api/employees/{self.emp.id}/", {"access_role": admin_role().id}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.h.patch(f"/api/employees/{self.emp.id}/", {"role": "admin"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.h.patch(f"/api/employees/{self.emp.id}/", {"access_role": role_with(["settings.manage"]).id}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.h.post("/api/employees/", {
            "username": "x1", "password": PW, "full_name": "X", "position": "P",
            "access_role": role_with(["employees.manage"]).id,
        }, format="json")
        self.assertEqual(r.status_code, 400)
        # rolini o'zgartirmaydigan tahrir ishlaydi, yangi xodim odatiy rol bilan yaratiladi
        r = self.h.post("/api/employees/", {"username": "x2", "password": PW, "full_name": "X", "position": "P"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)

    def test_manager_cannot_touch_admin_or_self_or_higher(self):
        self.assertEqual(self.h.patch(f"/api/employees/{self.admin.id}/", {"position": "x"}, format="json").status_code, 403)
        self.assertEqual(self.h.patch(f"/api/employees/{self.hr.id}/", {"position": "x"}, format="json").status_code, 403)
        self.assertEqual(self.h.patch(f"/api/employees/{self.rep.id}/", {"position": "x"}, format="json").status_code, 403)  # rep1 ruxsatlari hr1 da yo'q
        self.assertEqual(self.h.patch(f"/api/employees/{self.emp.id}/", {"position": "Hamshira 2"}, format="json").status_code, 200)
        self.assertEqual(self.h.delete(f"/api/employees/{self.emp.id}/?permanent=true").status_code, 403)

    def test_employee_list_visibility(self):
        self.assertEqual(self.e.get("/api/employees/").status_code, 403)
        self.assertEqual(self.h.get("/api/employees/").status_code, 200)
        # hisobot ko'ra oladigan xodim tanlash uchun faqat qisqa ma'lumot oladi
        data = self.r.get("/api/employees/").data
        rows = data["results"] if isinstance(data, dict) else data
        self.assertNotIn("phone", rows[0])
        self.assertIn("full_name", rows[0])
        self.assertEqual(self.r.post("/api/employees/", {}, format="json").status_code, 403)

    def test_reports_and_dashboard(self):
        self.assertEqual(self.e.get("/api/reports/dashboard/").status_code, 403)
        self.assertEqual(self.r.get("/api/reports/dashboard/").status_code, 200)

    def test_settings_manage_gate(self):
        self.assertEqual(self.h.post("/api/departments/", {"name": "Yangi"}, format="json").status_code, 403)
        s = mk("set1", perms=["settings.manage"])
        self.assertEqual(cl("set1").post("/api/departments/", {"name": "Yangi"}, format="json").status_code, 201)
        self.assertIsNotNone(s)


class ScopeTests(APITestCase):
    def setUp(self):
        self.admin = mk("admin1", "admin")
        self.boss = mk("boss1", perms=["tasks.manage", "bonuses.manage", "attendance.view"])
        self.emp = mk("emp1")
        self.b, self.e = cl("boss1"), cl("emp1")
        self.due = str(timezone.localdate() + timedelta(days=3))

    def test_tasks_scope(self):
        r = self.b.post("/api/tasks/", {"title": "T", "due_date": self.due, "assignees": [self.emp.id]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.b.get("/api/tasks/").data["count"], 0)  # o'zinikini ko'radi
        self.assertEqual(self.b.get("/api/tasks/?scope=all").data["count"], 1)
        self.assertEqual(self.e.get("/api/tasks/?scope=all").data["count"], 1)  # o'ziniki (ruxsatsiz scope e'tiborsiz)
        # tasks.manage bo'lmagan xodim yaratolmaydi
        self.assertEqual(self.e.post("/api/tasks/", {"title": "T", "due_date": self.due, "assignees": [self.emp.id]}, format="json").status_code, 403)

    def test_bonus_scope_and_manage(self):
        r = self.b.post("/api/bonuses/", {"employee": self.emp.id, "amount": 1000, "reason": "Yaxshi", "date": str(timezone.localdate())}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.b.get("/api/bonuses/").data["count"], 0)
        self.assertEqual(self.b.get("/api/bonuses/?scope=all").data["count"], 1)
        self.assertEqual(self.b.get("/api/discipline/?scope=all").data["count"], 0)
        # intizom ruxsati yo'q
        r = self.b.post("/api/discipline/", {"employee": self.emp.id, "kind": "warning", "reason": "x", "date": str(timezone.localdate())}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_attendance_scope(self):
        self.assertEqual(self.b.get("/api/attendance/").status_code, 200)
        self.assertEqual(self.b.get("/api/attendance/?scope=all").status_code, 200)
        self.assertEqual(self.b.get("/api/attendance/?scope=all&employee=%d" % self.emp.id).data["count"], 0)

    def test_summary_tasks_to_review(self):
        self.assertIn("tasks_to_review", self.b.get("/api/reports/summary/").data)
        self.assertNotIn("tasks_to_review", self.e.get("/api/reports/summary/").data)


class RoleApiTests(APITestCase):
    def setUp(self):
        self.admin = mk("admin1", "admin")
        self.hr = mk("hr1", perms=["employees.manage"])
        self.emp = mk("emp1")
        self.a, self.h, self.e = cl("admin1"), cl("hr1"), cl("emp1")

    def test_defaults_seeded(self):
        names = set(AccessRole.objects.values_list("name", flat=True))
        for n in ("Administrator", "Oddiy xodim", "Bo'lim boshlig'i", "Menejer", "Kadrlar bo'limi", "Buxgalter",
                  "Bonus va jarima beruvchi"):
            self.assertIn(n, names)

    def test_list_access(self):
        self.assertEqual(self.e.get("/api/roles/").status_code, 403)
        r = self.h.get("/api/roles/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(any(x["is_admin"] for x in r.data))

    def test_only_admin_edits_roles(self):
        self.assertEqual(self.h.post("/api/roles/", {"name": "Z", "permissions": []}, format="json").status_code, 403)
        r = self.a.post("/api/roles/", {"name": "Registratura", "permissions": ["tasks.manage"]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["permissions"], ["tasks.view", "tasks.manage"])
        rid = r.data["id"]
        self.assertEqual(self.h.patch(f"/api/roles/{rid}/", {"permissions": []}, format="json").status_code, 403)
        self.assertEqual(self.h.delete(f"/api/roles/{rid}/").status_code, 403)

    def test_validation(self):
        self.assertEqual(self.a.post("/api/roles/", {"name": "Q", "permissions": ["hack.all"]}, format="json").status_code, 400)
        self.assertEqual(self.a.post("/api/roles/", {"name": "Registratura", "permissions": []}, format="json").status_code, 201)
        self.assertEqual(self.a.post("/api/roles/", {"name": "registratura", "permissions": []}, format="json").status_code, 400)

    def test_editing_role_changes_employee_permissions(self):
        role = role_with(["reports.view"])
        self.emp.access_role = role
        self.emp.save()
        self.assertEqual(self.e.get("/api/auth/me/").data["permissions"], ["reports.view"])
        self.assertEqual(self.a.patch(f"/api/roles/{role.id}/", {"permissions": ["tasks.view"]}, format="json").status_code, 200)
        self.assertEqual(self.e.get("/api/auth/me/").data["permissions"], ["tasks.view"])

    def test_admin_role_protected(self):
        rid = admin_role().id
        self.assertEqual(self.a.patch(f"/api/roles/{rid}/", {"permissions": []}, format="json").status_code, 400)
        self.assertEqual(self.a.delete(f"/api/roles/{rid}/").status_code, 400)

    def test_delete_role_in_use_blocked(self):
        role = role_with(["reports.view"])
        self.emp.access_role = role
        self.emp.save()
        r = self.a.delete(f"/api/roles/{role.id}/")
        self.assertEqual(r.status_code, 400)
        self.emp.access_role = default_role()
        self.emp.save()
        self.assertEqual(self.a.delete(f"/api/roles/{role.id}/").status_code, 204)


class ProfileApiTests(APITestCase):
    def setUp(self):
        self.p = mk("emp1")
        self.c = cl("emp1")

    def _png(self, size=(600, 400)):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", size, (200, 30, 30)).save(buf, "PNG")
        return SimpleUploadedFile("a.png", buf.getvalue(), content_type="image/png")

    def test_avatar_upload_serve_delete(self):
        import tempfile

        from django.test import override_settings

        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            r = self.c.post(f"/api/auth/avatar/{self.p.id}/", {"avatar": self._png()}, format="multipart")
            self.assertEqual(r.status_code, 200, r.data)
            self.assertTrue(r.data["avatar_url"])
            g = self.c.get(f"/api/auth/avatar/{self.p.id}/")
            self.assertEqual(g.status_code, 200)
            self.assertEqual(g["Content-Type"], "image/jpeg")
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(b"".join(g.streaming_content)))
            self.assertEqual(im.size, (320, 320))
            self.assertEqual(self.c.get("/api/auth/me/").data["avatar_url"], r.data["avatar_url"])
            # administrator xodimlar ro'yxatida rasmni ko'radi, rasmsiz xodimda avatar_url bo'sh
            adm = mk("adm9", "admin")
            rows = cl("adm9").get("/api/employees/").data
            rows = rows["results"] if isinstance(rows, dict) else rows
            by = {x["id"]: x for x in rows}
            self.assertEqual(by[self.p.id]["avatar_url"], r.data["avatar_url"])
            self.assertIsNone(by[adm.id]["avatar_url"])
            self.assertEqual(cl("adm9").get(by[self.p.id]["avatar_url"]).status_code, 200)
            d = self.c.delete(f"/api/auth/avatar/{self.p.id}/")
            self.assertIsNone(d.data["avatar_url"])
            self.assertEqual(self.c.get(f"/api/auth/avatar/{self.p.id}/").status_code, 404)

    def test_avatar_validation_and_ownership(self):
        import tempfile

        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings

        other = mk("emp2")
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            bad = SimpleUploadedFile("a.png", b"not an image", content_type="image/png")
            self.assertEqual(self.c.post(f"/api/auth/avatar/{self.p.id}/", {"avatar": bad}, format="multipart").status_code, 400)
            big = SimpleUploadedFile("a.png", b"0" * (2 * 1024 * 1024 + 1), content_type="image/png")
            self.assertEqual(self.c.post(f"/api/auth/avatar/{self.p.id}/", {"avatar": big}, format="multipart").status_code, 400)
            self.assertEqual(self.c.post(f"/api/auth/avatar/{other.id}/", {"avatar": self._png()}, format="multipart").status_code, 403)
            self.assertEqual(self.c.post(f"/api/auth/avatar/{self.p.id}/", {}, format="multipart").status_code, 400)

    def test_change_username(self):
        mk("taken")
        r = self.c.post("/api/auth/change-username/", {"current_password": "xato", "new_username": "yangi1"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.c.post("/api/auth/change-username/", {"current_password": PW, "new_username": "taken"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.c.post("/api/auth/change-username/", {"current_password": PW, "new_username": "a b"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.c.post("/api/auth/change-username/", {"current_password": PW, "new_username": "yangi1"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["username"], "yangi1")
        self.assertTrue(APIClient().login(username="yangi1", password=PW))
