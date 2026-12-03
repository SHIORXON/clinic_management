import io

from django.contrib.auth import authenticate, get_user_model, login, logout, update_session_auth_hash
from django.core.files.base import ContentFile
from django.http import FileResponse, Http404
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework.parsers import FormParser, MultiPartParser
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.middleware.csrf import get_token
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import rbac
from .audit import log_action
from .permissions import IsActiveEmployee, profile_of, require


AVATAR_MAX_BYTES = 2 * 1024 * 1024
AVATAR_SIZE = 320


def avatar_url(p):
    if not p.avatar:
        return None
    return f"/api/auth/avatar/{p.pk}/?v={int(p.updated_at.timestamp())}"


def me_payload(user):
    p = user.profile
    return {
        "role_name": p.role_name,
        "avatar_url": avatar_url(p),
        "hired_at": p.hired_at.isoformat() if p.hired_at else None,
        "schedule": p.schedule.name if p.schedule_id else None,
        "id": p.id,
        "username": user.username,
        "full_name": p.full_name,
        "phone": p.phone,
        "position": p.position,
        "department": p.department.name if p.department_id else None,
        "role": p.role,
        "is_admin": p.is_admin,
        "permissions": p.effective_permissions(),
    }


class CsrfView(APIView):
    """Frontend sahifa ochilganda CSRF cookie olishi uchun."""

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class LoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []  # login o'zi sessiya yaratadi
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        # Login CSRF hujumiga qarshi: autentifikatsiyasiz so'rovda ham token tekshiriladi.
        SessionAuthentication().enforce_csrf(request)

        username = str(request.data.get("username", "")).strip()
        password = request.data.get("password", "")
        if not username or not password:
            return Response({"detail": "Login va parolni kiriting."}, status=status.HTTP_400_BAD_REQUEST)

        user = authenticate(request, username=username, password=password)
        fail = Response({"detail": "Login yoki parol noto'g'ri."}, status=status.HTTP_401_UNAUTHORIZED)
        if user is None:
            log_action(request, "auth.login_failed", details={"username": username[:150]})
            return fail

        p = profile_of(user)
        if p is None or not p.is_active:
            log_action(request, "auth.login_denied", details={"username": username[:150]})
            return Response(
                {"detail": "Hisobingiz faol emas. Administrator bilan bog'laning."}, status=status.HTTP_403_FORBIDDEN
            )

        login(request, user)  # sessiya kalitini yangilaydi (session fixation himoyasi)
        log_action(request, "auth.login", actor=p)
        return Response(me_payload(user))


class LogoutView(APIView):
    permission_classes = [IsActiveEmployee]

    def post(self, request):
        log_action(request, "auth.logout")
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsActiveEmployee]

    def get(self, request):
        return Response(me_payload(request.user))


class PermissionCatalogView(APIView):
    """Ruxsatlar ro'yxati va tayyor rol shablonlari (xodim formasi uchun). Ko'rish: xodim qo'sha oladiganlarga."""

    permission_classes = [require("employees.manage")]

    def get(self, request):
        return Response(rbac.catalog())


class AvatarView(APIView):
    """Profil rasmi. Ko'rish: istalgan faol xodim; yuklash va o'chirish: faqat o'z rasmi."""

    permission_classes = [IsActiveEmployee]
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request, pk):
        from employees.models import EmployeeProfile

        p = EmployeeProfile.objects.filter(pk=pk).exclude(avatar="").exclude(avatar__isnull=True).first()
        if p is None:
            raise Http404
        try:
            resp = FileResponse(p.avatar.open("rb"), content_type="image/jpeg")
        except FileNotFoundError:
            raise Http404
        resp["Cache-Control"] = "private, max-age=86400"
        resp["X-Content-Type-Options"] = "nosniff"
        return resp

    def post(self, request, pk):
        me = request.user.profile
        if me.pk != pk:
            return Response({"detail": "Faqat o'z rasmingizni o'zgartira olasiz."}, status=status.HTTP_403_FORBIDDEN)
        f = request.FILES.get("avatar")
        if f is None:
            return Response({"avatar": ["Rasm faylini tanlang."]}, status=status.HTTP_400_BAD_REQUEST)
        if f.size > AVATAR_MAX_BYTES:
            return Response({"avatar": ["Rasm hajmi 2 MB dan oshmasligi kerak."]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            img = Image.open(f)
            if img.format not in ("JPEG", "PNG", "WEBP"):
                raise ValueError
            img = ImageOps.exif_transpose(img).convert("RGB")
        except (UnidentifiedImageError, ValueError, OSError, Image.DecompressionBombError):
            return Response({"avatar": ["Faqat JPG, PNG yoki WEBP rasm yuklang."]}, status=status.HTTP_400_BAD_REQUEST)
        # Kvadrat qilib kesib, kichraytiramiz va qayta kodlaymiz (EXIF/GPS ma'lumotlari ham o'chadi)
        img = ImageOps.fit(img, (AVATAR_SIZE, AVATAR_SIZE), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=88)
        if me.avatar:
            me.avatar.delete(save=False)
        me.avatar.save(f"{me.pk}.jpg", ContentFile(buf.getvalue()), save=False)
        me.save(update_fields=["avatar", "updated_at"])
        log_action(request, "auth.avatar_changed")
        return Response(me_payload(request.user))

    def delete(self, request, pk):
        me = request.user.profile
        if me.pk != pk:
            return Response({"detail": "Faqat o'z rasmingizni o'zgartira olasiz."}, status=status.HTTP_403_FORBIDDEN)
        if me.avatar:
            me.avatar.delete(save=False)
            me.avatar = None
            me.save(update_fields=["avatar", "updated_at"])
            log_action(request, "auth.avatar_removed")
        return Response(me_payload(request.user))


class ChangeUsernameView(APIView):
    """O'z loginini o'zgartirish (joriy parolni so'raydi)."""

    permission_classes = [IsActiveEmployee]

    def post(self, request):
        User = get_user_model()
        password = request.data.get("current_password", "")
        new = str(request.data.get("new_username", "")).strip()
        if not request.user.check_password(password):
            return Response({"current_password": ["Joriy parol noto'g'ri."]}, status=status.HTTP_400_BAD_REQUEST)
        if len(new) < 3 or len(new) > 150:
            return Response({"new_username": ["Login 3 dan 150 gacha belgi bo'lsin."]}, status=status.HTTP_400_BAD_REQUEST)
        if not all(c.isalnum() or c in "@.+-_" for c in new):
            return Response({"new_username": ["Login faqat harf, raqam va @ . + - _ belgilaridan iborat bo'lsin."]},
                            status=status.HTTP_400_BAD_REQUEST)
        if User.objects.filter(username__iexact=new).exclude(pk=request.user.pk).exists():
            return Response({"new_username": ["Bu login band."]}, status=status.HTTP_400_BAD_REQUEST)
        old = request.user.username
        request.user.username = new
        request.user.save(update_fields=["username"])
        log_action(request, "auth.username_changed", details={"old": old, "new": new})
        return Response(me_payload(request.user))


class ChangePasswordView(APIView):
    permission_classes = [IsActiveEmployee]

    def post(self, request):
        old = request.data.get("old_password", "")
        new = request.data.get("new_password", "")
        if not request.user.check_password(old):
            return Response({"old_password": ["Joriy parol noto'g'ri."]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_password(new, user=request.user)
        except DjangoValidationError as e:
            return Response({"new_password": list(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
        request.user.set_password(new)
        request.user.save(update_fields=["password"])
        update_session_auth_hash(request, request.user)  # joriy sessiya saqlanadi, boshqalari bekor bo'ladi
        log_action(request, "auth.password_changed")
        return Response({"detail": "Parol yangilandi."})
