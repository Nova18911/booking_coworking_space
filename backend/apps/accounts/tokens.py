"""Выпуск и проверка JWT-токенов."""
from datetime import datetime, timedelta, timezone

import jwt
from django.conf import settings


def make_token(user_id: int, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.JWT_LIFETIME_MINUTES),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def read_token(token: str) -> dict | None:
    """Возвращает данные токена или None, если токен неверный или просрочен."""
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None