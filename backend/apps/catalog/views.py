"""Пространства, тарифы и дополнительные услуги."""
import json
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from apps.accounts.auth import STAFF, require_roles

MAX_PHOTO_BYTES = 5 * 1024 * 1024
# Сигнатуры файлов: расширение определяем по содержимому, а не по имени
PHOTO_SIGNATURES = (
    (b"\xff\xd8\xff", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
)
ACTIVE_BOOKING_STATUSES = ("подтверждено", "оплачена частично")


def _error(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"detail": message}, status=status)


def _rows(cur) -> list[dict]:
    names = [c.name for c in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def _payload(request) -> tuple[dict, object]:
    """Возвращает (поля, файл фото). Понимает JSON и multipart (в том числе в PUT)."""
    if (request.content_type or "").startswith("multipart/"):
        if request.method != "POST":
            # Django разбирает multipart только для POST, поэтому подменяем метод на время разбора
            original = request.method
            request.method = "POST"
            request._load_post_and_files()
            request.method = original
        return request.POST.dict(), request.FILES.get("photo")
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return {}, None
    return (data if isinstance(data, dict) else {}), None


def _to_bool(value) -> bool:
    return value is True or str(value).lower() in ("true", "1", "on")


# --- фото ------------------------------------------------------------------
def _media_path(url: str | None) -> Path | None:
    """Файл на диске по адресу вида /media/spaces/x.jpg (только внутри MEDIA_ROOT)."""
    if not url or not url.startswith(settings.MEDIA_URL):
        return None
    path = (Path(settings.MEDIA_ROOT) / url[len(settings.MEDIA_URL):]).resolve()
    root = Path(settings.MEDIA_ROOT).resolve()
    return path if root in path.parents else None


def _save_photo(upload) -> str:
    """Проверяет и сохраняет фото, возвращает адрес для браузера. ValueError — если файл не подходит."""
    if upload.size > MAX_PHOTO_BYTES:
        raise ValueError("Фото больше 5 МБ")
    head = upload.read(16)
    upload.seek(0)
    ext = next((e for sig, e in PHOTO_SIGNATURES if head.startswith(sig)), None)
    if ext is None and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        ext = ".webp"
    if ext is None:
        raise ValueError("Фото должно быть в формате JPG, PNG или WEBP")

    folder = Path(settings.MEDIA_ROOT) / "spaces"
    folder.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex + ext
    with open(folder / name, "wb") as f:
        for chunk in upload.chunks():
            f.write(chunk)
    return f"{settings.MEDIA_URL}spaces/{name}"


def _delete_photo(url: str | None) -> None:
    path = _media_path(url)
    if path and path.is_file():
        path.unlink()


# --- проверка полей пространства -------------------------------------------
def _clean_space(data: dict, partial: bool) -> dict:
    """Проверяет присланные поля. Возвращает словарь колонок для записи. ValueError — текст для пользователя."""
    out = {}
    if "name" in data or not partial:
        name = str(data.get("name", "")).strip()
        if not name or len(name) > 100:
            raise ValueError("Укажите название (до 100 символов)")
        out["name"] = name
    if "type" in data or not partial:
        with connection.cursor() as cur:
            cur.execute("SELECT id FROM space_types WHERE name = %s", [str(data.get("type", "")).strip()])
            row = cur.fetchone()
        if row is None:
            raise ValueError("Выберите тип пространства из списка")
        out["type_id"] = row[0]
    if "capacity" in data or not partial:
        try:
            capacity = int(str(data.get("capacity", "")).strip())
        except ValueError:
            raise ValueError("Вместимость должна быть целым числом")
        if not 1 <= capacity <= 1000:
            raise ValueError("Вместимость должна быть от 1 до 1000")
        out["capacity"] = capacity
    if "equipment" in data:
        equipment = str(data.get("equipment") or "").strip()
        if len(equipment) > 1000:
            raise ValueError("Описание оборудования не длиннее 1000 символов")
        out["equipment"] = equipment or None
    if "is_active" in data:
        out["is_active"] = _to_bool(data["is_active"])
    return out


SPACE_SELECT = (
    "SELECT s.id, s.name, st.name AS type, s.type_id, s.capacity, s.equipment, s.photo, s.is_active "
    "FROM spaces s JOIN space_types st ON st.id = s.type_id"
)


def _get_space(space_id: int) -> dict | None:
    with connection.cursor() as cur:
        cur.execute(SPACE_SELECT + " WHERE s.id = %s", [space_id])
        rows = _rows(cur)
    return rows[0] if rows else None


# --- администратор: пространства -------------------------------------------
@require_roles(*STAFF)
@require_http_methods(["GET", "POST"])
def admin_spaces(request):
    if request.method == "GET":
        with connection.cursor() as cur:
            cur.execute(SPACE_SELECT + " ORDER BY s.name")
            return JsonResponse(_rows(cur), safe=False)

    data, upload = _payload(request)
    try:
        values = _clean_space(data, partial=False)
        photo = _save_photo(upload) if upload else None
    except ValueError as exc:
        return _error(str(exc))
    values["photo"] = photo
    values.setdefault("is_active", True)

    columns = ", ".join(values)
    marks = ", ".join(["%s"] * len(values))
    try:
        with connection.cursor() as cur:
            cur.execute(f"INSERT INTO spaces ({columns}) VALUES ({marks}) RETURNING id", list(values.values()))
            new_id = cur.fetchone()[0]
    except IntegrityError:
        _delete_photo(photo)
        return _error("Пространство с таким названием уже существует", 409)
    return JsonResponse(_get_space(new_id), status=201)


@require_roles(*STAFF)
@require_http_methods(["GET", "PUT"])
def admin_space_detail(request, space_id: int):
    space = _get_space(space_id)
    if space is None:
        return _error("Пространство не найдено", 404)
    if request.method == "GET":
        return JsonResponse(space)

    data, upload = _payload(request)
    try:
        values = _clean_space(data, partial=True)
        new_photo = _save_photo(upload) if upload else None
    except ValueError as exc:
        return _error(str(exc))
    if new_photo:
        values["photo"] = new_photo

    if not values:
        return JsonResponse(space)

    try:
        with transaction.atomic():
            if values.get("is_active") is False and space["is_active"]:
                with connection.cursor() as cur:
                    cur.execute(
                        "SELECT count(*) FROM bookings b JOIN booking_statuses bs ON bs.id = b.status_id "
                        "WHERE b.space_id = %s AND b.end_at > now() AND bs.name = ANY(%s)",
                        [space_id, list(ACTIVE_BOOKING_STATUSES)],
                    )
                    if cur.fetchone()[0]:
                        raise PermissionError
            sets = ", ".join(f"{col} = %s" for col in values)
            with connection.cursor() as cur:
                cur.execute(f"UPDATE spaces SET {sets} WHERE id = %s", [*values.values(), space_id])
    except PermissionError:
        _delete_photo(new_photo)
        return _error("Нельзя деактивировать: у пространства есть подтверждённые брони на будущие даты. "
                      "Сначала перенесите или отмените их.", 409)
    except IntegrityError:
        _delete_photo(new_photo)
        return _error("Пространство с таким названием уже существует", 409)

    if new_photo:
        _delete_photo(space["photo"])          # старое фото больше не нужно
    return JsonResponse(_get_space(space_id))


# --- клиент и сотрудники: каталог ------------------------------------------
def _parse_interval(date_s: str, from_s: str, to_s: str):
    """Возвращает (начало, конец) в часовом поясе системы или None, если интервал не задан."""
    if not (date_s and from_s and to_s):
        return None
    tz = ZoneInfo(settings.TIME_ZONE)
    try:
        start = datetime.strptime(f"{date_s} {from_s}", "%Y-%m-%d %H:%M").replace(tzinfo=tz)
        end = datetime.strptime(f"{date_s} {to_s}", "%Y-%m-%d %H:%M").replace(tzinfo=tz)
    except ValueError:
        raise ValueError("Некорректные дата или время")
    if end <= start:
        raise ValueError("Время окончания должно быть позже начала")
    return start, end


@require_roles()
@require_http_methods(["GET"])
def spaces_catalog(request):
    """Активные пространства. Если заданы date, from, to — для каждого указано is_free."""
    try:
        interval = _parse_interval(
            request.GET.get("date", ""), request.GET.get("from", ""), request.GET.get("to", ""))
    except ValueError as exc:
        return _error(str(exc))

    params: list = []
    if interval:
        free_sql = (
            "NOT EXISTS (SELECT 1 FROM bookings b WHERE b.space_id = s.id AND b.occupies_slot "
            "AND tstzrange(b.start_at, b.end_at) && tstzrange(%s, %s))"
        )
        params += [interval[0], interval[1]]
    else:
        free_sql = "NULL::boolean"

    sql = (
        "SELECT s.id, s.name, st.name AS type, s.capacity, s.equipment, s.photo, "
        "(SELECT min(price_per_hour) FROM tariffs WHERE tariff_type = 'разовый' AND is_active) AS price_per_hour, "
        f"{free_sql} AS is_free "
        "FROM spaces s JOIN space_types st ON st.id = s.type_id WHERE s.is_active"
    )
    type_name = request.GET.get("type", "").strip()
    if type_name:
        sql += " AND st.name = %s"
        params.append(type_name)
    sql += " ORDER BY s.name"

    with connection.cursor() as cur:
        cur.execute(sql, params)
        rows = _rows(cur)
    for row in rows:
        if row["price_per_hour"] is not None:
            row["price_per_hour"] = float(row["price_per_hour"])
    return JsonResponse(rows, safe=False)


@require_roles()
@require_http_methods(["GET"])
def space_public(request, space_id: int):
    """Одно активное пространство для страницы бронирования."""
    with connection.cursor() as cur:
        cur.execute(
            "SELECT s.id, s.name, st.name AS type, s.capacity, s.equipment, s.photo, "
            "(SELECT min(price_per_hour) FROM tariffs WHERE tariff_type = 'разовый' AND is_active) "
            "AS price_per_hour FROM spaces s JOIN space_types st ON st.id = s.type_id "
            "WHERE s.id = %s AND s.is_active", [space_id])
        rows = _rows(cur)
    if not rows:
        return _error("Пространство не найдено", 404)
    if rows[0]["price_per_hour"] is not None:
        rows[0]["price_per_hour"] = float(rows[0]["price_per_hour"])
    return JsonResponse(rows[0])


@require_roles()
@require_http_methods(["GET"])
def services_public(request):
    """Активные дополнительные услуги для формы бронирования."""
    return _price_list("SELECT id, name, price FROM extra_services WHERE is_active ORDER BY name", "price")


# --- администратор: тарифы и услуги ----------------------------------------
def _price(value) -> Decimal:
    try:
        price = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Цена должна быть числом")
    if not price.is_finite() or not 0 <= price <= 1_000_000:
        raise ValueError("Цена должна быть от 0 до 1 000 000")
    return price.quantize(Decimal("0.01"))


def _price_list(sql: str, price_field: str) -> JsonResponse:
    with connection.cursor() as cur:
        cur.execute(sql)
        rows = _rows(cur)
    for row in rows:
        row[price_field] = float(row[price_field])
    return JsonResponse(rows, safe=False)


@require_roles(*STAFF)
@require_http_methods(["GET"])
def admin_tariffs(request):
    return _price_list(
        "SELECT id, name, tariff_type, price_per_hour, is_active FROM tariffs ORDER BY tariff_type, name",
        "price_per_hour")


@require_roles(*STAFF)
@require_http_methods(["PUT"])
def admin_tariff_detail(request, tariff_id: int):
    data, _ = _payload(request)
    try:
        price = _price(data.get("price_per_hour"))
    except ValueError as exc:
        return _error(str(exc))
    with connection.cursor() as cur:
        cur.execute("UPDATE tariffs SET price_per_hour = %s WHERE id = %s", [price, tariff_id])
        if cur.rowcount == 0:
            return _error("Тариф не найден", 404)
    return JsonResponse({"id": tariff_id, "price_per_hour": float(price)})


@require_roles(*STAFF)
@require_http_methods(["GET"])
def admin_services(request):
    return _price_list("SELECT id, name, price, is_active FROM extra_services ORDER BY name", "price")


@require_roles(*STAFF)
@require_http_methods(["PUT"])
def admin_service_detail(request, service_id: int):
    data, _ = _payload(request)
    try:
        price = _price(data.get("price"))
    except ValueError as exc:
        return _error(str(exc))
    with connection.cursor() as cur:
        cur.execute("UPDATE extra_services SET price = %s WHERE id = %s", [price, service_id])
        if cur.rowcount == 0:
            return _error("Услуга не найдена", 404)
    return JsonResponse({"id": service_id, "price": float(price)})