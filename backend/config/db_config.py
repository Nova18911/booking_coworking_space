"""Подключение к базе данных.

Параметры читаются из файла backend/.env (или из переменных окружения).
Файл подключается в settings.py: from .db_config import DATABASES
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent      # .../backend
load_dotenv(BASE_DIR / ".env")


def _env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(
            f"Не задана переменная окружения {name}. Проверьте файл backend/.env "
            "(образец — backend/.env.example)."
        )
    return value


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": _env("DB_NAME"),
        "USER": _env("DB_USER"),
        "PASSWORD": _env("DB_PASSWORD"),
        "HOST": _env("DB_HOST", "127.0.0.1"),
        "PORT": _env("DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,                     # переиспользование соединений, секунд
        "OPTIONS": {"connect_timeout": 5},
    }
}