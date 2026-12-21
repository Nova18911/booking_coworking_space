"""Маршруты проекта."""
from django.conf import settings
from django.http import JsonResponse
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from django.views.static import serve


def health(request):
    """Проверка, что серверная часть запущена."""
    return JsonResponse({"status": "ok", "service": "coworking-booking"})


urlpatterns = [
    path("api/health/", health, name="health"),
    path("api/auth/", include("apps.accounts.urls")),
    path("api/", include("apps.catalog.urls")),
    path("api/", include("apps.bookings.urls")),
    # Корень сайта открывает вход клиента
    path("", RedirectView.as_view(url="/client/login.html", permanent=False), name="index"),
    # /admin и /admin/ открывают вход сотрудников
    path("admin", RedirectView.as_view(url="/admin/login.html", permanent=False)),
    path("admin/", RedirectView.as_view(url="/admin/login.html", permanent=False)),
    # Неизвестные адреса API отвечают JSON, а не страницей
    re_path(r"^api/.*$", lambda request: JsonResponse({"detail": "Адрес API не найден"}, status=404)),
    # Остальные адреса отдают файлы из frontend/
    re_path(r"^media/(?P<path>.+)$", serve, {"document_root": settings.MEDIA_ROOT}),
    re_path(r"^(?P<path>.+)$", serve, {"document_root": settings.FRONTEND_DIR}),
]