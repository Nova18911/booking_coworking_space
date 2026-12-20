"""Проверка токена и роли для защищённых методов API."""
from functools import wraps

from django.db import connection
from django.http import JsonResponse

from .tokens import read_token

ROLE_CLIENT = "клиент"
ROLE_ADMIN = "администратор"
ROLE_MANAGER = "управляющий"
STAFF = (ROLE_ADMIN, ROLE_MANAGER)


def _error(message: str, status: int) -> JsonResponse:
    return JsonResponse({"detail": message}, status=status)


def require_roles(*roles):
    """Пропускает только авторизованных пользователей с одной из ролей.

    Без аргументов пропускает любого вошедшего пользователя. Роль берётся из
    базы данных, а не из токена, поэтому смена роли или блокировка
    учётной записи действуют сразу.
    """
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            header = request.headers.get("Authorization", "")
            if not header.startswith("Bearer "):
                return _error("Требуется вход в систему", 401)
            data = read_token(header[7:].strip())
            if data is None:
                return _error("Сессия истекла. Войдите снова.", 401)

            with connection.cursor() as cur:
                cur.execute(
                    "SELECT r.name, u.is_active FROM users u "
                    "JOIN roles r ON r.id = u.role_id WHERE u.id = %s",
                    [int(data["sub"])],
                )
                row = cur.fetchone()
            if row is None or not row[1]:
                return _error("Учётная запись недоступна", 401)
            if roles and row[0] not in roles:
                return _error("Недостаточно прав для этого действия", 403)

            request.user_id = int(data["sub"])
            request.role = row[0]
            return view(request, *args, **kwargs)
        return wrapper
    return decorator