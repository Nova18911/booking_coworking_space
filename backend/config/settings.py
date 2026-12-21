"""Настройки проекта «Система управления бронированием коворкинг-пространства».

Сервер раздаёт HTML-страницы из папки frontend/ и предоставляет REST API (/api/...).
Параметры подключения к PostgreSQL берутся из backend/.env (см. db_config.py).
"""
import os
from pathlib import Path

from .db_config import DATABASES   # загружает backend/.env и настройки БД

BASE_DIR = Path(__file__).resolve().parent.parent    # .../backend
FRONTEND_DIR = BASE_DIR.parent / "frontend"            # .../frontend

# В рабочей среде значения задаются переменными окружения.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-secret-key-change-me-0123456789abcdef")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "apps.accounts",
    "apps.catalog",
    "apps.bookings",
    # Позже добавятся: "apps.catalog", "apps.bookings", ...
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "config.middleware.ApiErrorMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

LANGUAGE_CODE = "ru-ru"
TIME_ZONE = "Europe/Moscow"   # в системе один часовой пояс (CON-05)
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
# Загружаемые файлы (фото пространств)
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Токены входа (JWT)
JWT_SECRET = SECRET_KEY
JWT_LIFETIME_MINUTES = 480   # 8 часов