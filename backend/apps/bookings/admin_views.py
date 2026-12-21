"""Работа администратора с бронями: список, подтверждение, отклонение."""
import json
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.db import connection, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from apps.accounts.auth import STAFF, require_roles
from . import rules
from .rules import TZ, BookingError, iso

ST_REJECTED = "отклонено"
CAN_CONFIRM = (rules.ST_PENDING, rules.ST_PARTIAL)
CAN_REJECT = (rules.ST_PENDING,)

PAID_SQL = (
    "COALESCE((SELECT sum(p.amount) FROM payments p JOIN payment_statuses ps ON ps.id = p.status_id "
    "WHERE p.booking_id = b.id AND ps.name = 'получен'), 0)"
)


def _error(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"detail": message}, status=status)


def _json(request) -> dict | None:
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _like(text: str) -> str:
    """Подстрока для ILIKE без спецсимволов % и _ от пользователя."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _audit(cur, user_id: int, booking_id: int, action: str, field: str, old: str, new: str) -> None:
    cur.execute(
        "INSERT INTO audit_log (object_type, object_id, action, field, old_value, new_value, user_id) "
        "VALUES ('booking', %s, %s, %s, %s, %s, %s)", [booking_id, action, field, old, new, user_id])


def _notify(cur, booking_id: int, kind: str) -> None:
    """Ставит e-mail-уведомление клиенту в очередь (отправка выполняется отдельно)."""
    cur.execute(
        "INSERT INTO notifications (user_id, booking_id, type) "
        "SELECT user_id, id, %s FROM bookings WHERE id = %s", [kind, booking_id])


# --- список -----------------------------------------------------------------
@require_roles(*STAFF)
@require_http_methods(["GET"])
def bookings_list(request):
    where, params = [], []

    status = request.GET.get("status", "").strip()
    if status:
        where.append("bs.name = %s")
        params.append(status)

    day_s = request.GET.get("date", "").strip()
    if day_s:
        try:
            day = datetime.strptime(day_s, "%Y-%m-%d").replace(tzinfo=TZ)
        except ValueError:
            return _error("Некорректная дата")
        where.append("b.start_at >= %s AND b.start_at < %s")
        params += [day, day + timedelta(days=1)]

    space_id = request.GET.get("spaceId", "").strip()
    if space_id:
        if not space_id.isdigit():
            return _error("Некорректное пространство")
        where.append("b.space_id = %s")
        params.append(int(space_id))

    q = request.GET.get("q", "").strip()
    if q:
        where.append("(u.full_name ILIKE %s OR u.phone ILIKE %s OR u.email ILIKE %s)")
        params += [_like(q)] * 3

    sql = (
        "SELECT b.id, u.full_name, u.email, u.phone, s.name, b.start_at, b.end_at, bs.name, b.cost, "
        f"{PAID_SQL} FROM bookings b "
        "JOIN users u ON u.id = b.user_id JOIN spaces s ON s.id = b.space_id "
        "JOIN booking_statuses bs ON bs.id = b.status_id "
        + ("WHERE " + " AND ".join(where) if where else "")
        + " ORDER BY (bs.name = 'ожидает подтверждения') DESC, b.start_at DESC LIMIT 500"
    )
    with connection.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    return JsonResponse([
        {"id": r[0], "client_name": r[1], "client_email": r[2], "client_phone": r[3], "space_name": r[4],
         "start_at": iso(r[5]), "end_at": iso(r[6]), "status": r[7], "cost": float(r[8]), "paid": float(r[9])}
        for r in rows], safe=False)


# --- общая загрузка брони с блокировкой -------------------------------------
def _lock_booking(cur, booking_id: int) -> dict:
    cur.execute(
        "SELECT b.id, bs.name, b.cost, b.subscription_id, b.spent_minutes, "
        f"{PAID_SQL} FROM bookings b JOIN booking_statuses bs ON bs.id = b.status_id "
        "WHERE b.id = %s FOR UPDATE OF b", [booking_id])
    row = cur.fetchone()
    if row is None:
        raise BookingError("Бронирование не найдено", 404)
    return dict(zip(("id", "status", "cost", "subscription_id", "spent_minutes", "paid"), row))


def _set_status(cur, booking_id: int, name: str) -> None:
    cur.execute("UPDATE bookings SET status_id = (SELECT id FROM booking_statuses WHERE name = %s) WHERE id = %s",
                [name, booking_id])


# --- подтверждение ----------------------------------------------------------
def _parse_paid_at(value) -> datetime:
    try:
        day = date.fromisoformat(str(value))
    except ValueError:
        raise BookingError("Укажите дату оплаты")
    today = datetime.now(TZ).date()
    if day > today:
        raise BookingError("Дата оплаты не может быть в будущем")
    return datetime.now(TZ) if day == today else datetime(day.year, day.month, day.day, 12, 0, tzinfo=TZ)


@require_roles(*STAFF)
@require_http_methods(["POST"])
def confirm(request, booking_id: int):
    data = _json(request)
    if data is None:
        return _error("Некорректный запрос")
    try:
        amount = Decimal(str(data.get("amount", "")))
    except InvalidOperation:
        return _error("Сумма должна быть числом")
    if not amount.is_finite() or amount < 0 or amount > 10_000_000:
        return _error("Некорректная сумма")
    amount = amount.quantize(Decimal("0.01"))
    partial = data.get("partial") is True

    try:
        paid_at = _parse_paid_at(data.get("paid_at"))
        with transaction.atomic(), connection.cursor() as cur:
            booking = _lock_booking(cur, booking_id)
            if booking["status"] not in CAN_CONFIRM:
                raise BookingError(f"Бронь в статусе «{booking['status']}» подтвердить нельзя", 409)

            due = Decimal(booking["cost"]) - Decimal(booking["paid"])
            if due <= 0:
                amount = Decimal("0")                      # платить нечего (например, часы абонемента)
            elif amount <= 0:
                raise BookingError("Укажите сумму оплаты")
            elif amount > due:
                raise BookingError(f"Сумма больше остатка к оплате ({due} ₽)")
            elif amount < due and not partial:
                raise BookingError("Сумма меньше стоимости. Отметьте бронь как «оплачена частично».")

            if amount > 0:
                cur.execute("SELECT id FROM payment_methods WHERE name = %s", [str(data.get("method", "")).strip()])
                method = cur.fetchone()
                if method is None:
                    raise BookingError("Выберите способ оплаты из списка")
                cur.execute(
                    "INSERT INTO payments (booking_id, method_id, status_id, amount, paid_at, recorded_by) "
                    "VALUES (%s, %s, (SELECT id FROM payment_statuses WHERE name = 'получен'), %s, %s, %s)",
                    [booking_id, method[0], amount, paid_at, request.user_id])

            new_status = rules.ST_PARTIAL if amount < due else rules.ST_CONFIRMED
            if new_status != booking["status"]:
                _set_status(cur, booking_id, new_status)
                _audit(cur, request.user_id, booking_id, "изменение", "status", booking["status"], new_status)
                _notify(cur, booking_id, "бронь подтверждена" if new_status == rules.ST_CONFIRMED
                        else "получена частичная оплата")
            if amount > 0:
                _audit(cur, request.user_id, booking_id, "оплата", "payment", "", str(amount))
    except BookingError as exc:
        return _error(exc.message, exc.status)
    return JsonResponse({"id": booking_id, "status": new_status, "paid": float(Decimal(booking["paid"]) + amount)})


# --- отклонение -------------------------------------------------------------
@require_roles(*STAFF)
@require_http_methods(["POST"])
def reject(request, booking_id: int):
    data = _json(request)
    if data is None:
        return _error("Некорректный запрос")
    comment = str(data.get("comment") or "").strip()
    if len(comment) > 500:
        return _error("Причина отклонения не длиннее 500 символов")

    try:
        with transaction.atomic(), connection.cursor() as cur:
            booking = _lock_booking(cur, booking_id)
            if booking["status"] not in CAN_REJECT:
                raise BookingError(f"Бронь в статусе «{booking['status']}» отклонить нельзя", 409)

            _set_status(cur, booking_id, ST_REJECTED)
            if comment:
                cur.execute("UPDATE bookings SET comment = %s WHERE id = %s", [comment, booking_id])

            spent = booking["spent_minutes"]
            if booking["subscription_id"] and spent:
                # Отклонение — не вина клиента: резерв снимается и часы возвращаются на баланс
                cur.execute(
                    "UPDATE subscriptions SET reserved_minutes = reserved_minutes - %s, "
                    "balance_minutes = balance_minutes + %s WHERE id = %s",
                    [spent, spent, booking["subscription_id"]])
            if booking["paid"]:
                cur.execute(
                    "UPDATE payments SET status_id = (SELECT id FROM payment_statuses WHERE name = 'подлежит возврату') "
                    "WHERE booking_id = %s AND status_id = (SELECT id FROM payment_statuses WHERE name = 'получен')",
                    [booking_id])

            _audit(cur, request.user_id, booking_id, "изменение", "status", booking["status"], ST_REJECTED)
            _notify(cur, booking_id, "бронь отклонена")
    except BookingError as exc:
        return _error(exc.message, exc.status)
    return JsonResponse({"id": booking_id, "status": ST_REJECTED})