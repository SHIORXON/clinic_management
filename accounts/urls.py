from django.urls import path

from . import views

urlpatterns = [
    path("csrf/", views.CsrfView.as_view(), name="auth-csrf"),
    path("login/", views.LoginView.as_view(), name="auth-login"),
    path("logout/", views.LogoutView.as_view(), name="auth-logout"),
    path("me/", views.MeView.as_view(), name="auth-me"),
    path("permissions/", views.PermissionCatalogView.as_view(), name="auth-permissions"),
    path("avatar/<int:pk>/", views.AvatarView.as_view(), name="auth-avatar"),
    path("change-username/", views.ChangeUsernameView.as_view(), name="auth-change-username"),
    path("change-password/", views.ChangePasswordView.as_view(), name="auth-change-password"),
]
