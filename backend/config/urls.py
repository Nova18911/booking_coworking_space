"""Маршруты проекта."""
from django.conf import settings
from django.http import JsonResponse
from django.urls import path, re_path
from django.views.static import serve


def index(request):
    """Главная страница: меню со ссылками на все формы."""
    return serve(request, "index.html", document_root=settings.FRONTEND_DIR)


def health(request):
    """Проверка, что серверная часть запущена."""
    return JsonResponse({"status": "ok", "service": "coworking-booking"})


urlpatterns = [
    path("api/health/", health, name="health"),
    path("", index, name="index"),
    # Все остальные адреса отдают файлы из frontend/ (например, /client/login.html, /css/style.css).
    # Пути в HTML относительные, поэтому страницы и стили находят друг друга без правок.
    re_path(r"^(?P<path>.+)$", serve, {"document_root": settings.FRONTEND_DIR}),
]