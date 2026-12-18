"""Настройки проекта «Система управления бронированием коворкинг-пространства».

На этом этапе база данных не подключена: сервер раздаёт HTML-страницы из папки
frontend/ и отвечает на проверочный запрос /api/health/.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent      # .../backend
FRONTEND_DIR = BASE_DIR.parent / "frontend"            # .../frontend

# В рабочей среде значения задаются переменными окружения.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-secret-key-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    # Когда начнём разработку серверной части, добавим:
    # "rest_framework",
    # "apps.accounts", "apps.catalog", "apps.bookings", ...
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

# База данных пока не используется (PostgreSQL 14+ подключим на следующем этапе).
DATABASES = {}

LANGUAGE_CODE = "ru-ru"
TIME_ZONE = "Europe/Moscow"   # в системе один часовой пояс (CON-05)
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"