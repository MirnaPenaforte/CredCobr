from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from apps.accounts import views as account_views


urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/recover/", account_views.password_recovery_request, name="password-recovery-request"),
    path("accounts/recover/confirm/", account_views.password_recovery_confirm, name="password-recovery-confirm"),
    path("accounts/recover/new-password/", account_views.password_recovery_new_password, name="password-recovery-new-password"),
    path("accounts/password_reset/", RedirectView.as_view(pattern_name="password-recovery-request", permanent=False)),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", include("apps.accounts.urls")),
    path("", include("apps.dashboard.urls")),
    path("credits/", include("apps.credits.urls")),
    path("api/", include("apps.api.urls")),
    path("api/webhooks/", include("apps.notifications.urls")),
]
