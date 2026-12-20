"""Вход и регистрация. Работают с таблицами users и roles напрямую через SQL."""
import json
import re

import bcrypt
from django.db import IntegrityError, connection
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .tokens import make_token

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CLIENT_ROLE = "клиент"
# Хеш-заглушка: чтобы время ответа не выдавало, существует ли такой email
DUMMY_HASH = bcrypt.hashpw(b"dummy", bcrypt.gensalt(12))


def _error(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"detail": message}, status=status)


def _body(request) -> dict | None:
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _password_ok(password: str, stored_hash: str | bytes) -> bool:
    if isinstance(stored_hash, str):
        stored_hash = stored_hash.encode()
    try:
        return bcrypt.checkpw(password.encode()[:72], stored_hash)
    except ValueError:
        return False


@require_POST
def login(request):
    data = _body(request)
    if data is None:
        return _error("Некорректный запрос")
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    with connection.cursor() as cur:
        cur.execute(
            "SELECT u.id, u.password_hash, u.full_name, r.name, u.is_active "
            "FROM users u JOIN roles r ON r.id = u.role_id WHERE lower(u.email) = %s",
            [email],
        )
        row = cur.fetchone()

    if row is None:
        _password_ok(password, DUMMY_HASH)
        return _error("Неверный email или пароль", 401)
    user_id, password_hash, full_name, role, is_active = row
    if not _password_ok(password, password_hash) or not is_active:
        return _error("Неверный email или пароль", 401)

    return JsonResponse({
        "access": make_token(user_id, role),
        "user": {"id": user_id, "full_name": full_name, "role": role},
    })


@require_POST
def register(request):
    data = _body(request)
    if data is None:
        return _error("Некорректный запрос")

    full_name = str(data.get("full_name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    phone = str(data.get("phone", "")).strip()
    password = str(data.get("password", ""))

    if not full_name or len(full_name) > 200:
        return _error("Укажите ФИО (до 200 символов).")
    if not EMAIL_RE.match(email) or len(email) > 254:
        return _error("Укажите корректный email.")
    if not phone or len(phone) > 20:
        return _error("Укажите номер телефона (до 20 символов).")
    if len(password) < 8:
        return _error("Пароль должен содержать не менее 8 символов.")
    if len(password.encode()) > 72:
        return _error("Пароль слишком длинный (не более 72 байт).")
    if data.get("pd_consent") is not True:
        return _error("Для регистрации нужно согласие на обработку персональных данных.")

    password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt(12)).decode()
    try:
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO users (email, password_hash, full_name, phone, role_id, "
                "                   pd_consent, consent_date, consent_version) "
                "SELECT %s, %s, %s, %s, r.id, true, now(), '1.0' FROM roles r WHERE r.name = %s "
                "RETURNING id",
                [email, password_hash, full_name, phone, CLIENT_ROLE],
            )
            row = cur.fetchone()
    except IntegrityError:
        return _error("Пользователь с таким email уже зарегистрирован.", 409)
    if row is None:
        return _error("Роль «клиент» не найдена в БД. Выполните database/seed.sql.", 500)

    return JsonResponse({"id": row[0]}, status=201)