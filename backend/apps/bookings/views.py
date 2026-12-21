"""Бронирование пространств клиентом."""
import json
from datetime import datetime, timedelta

from django.db import IntegrityError, connection, transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from apps.accounts.auth import require_roles
from . import rules
from .rules import TZ, BookingError, iso

CLIENT_ROLES = ("клиент", "представитель организации")


def _error(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"detail": message}, status=status)


def _json(request) -> dict | None:
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _fmt_minutes(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return f"{hours} ч {rest} мин" if rest else f"{hours} ч"


# --- календарь занятости ----------------------------------------------------
@require_roles()
@require_http_methods(["GET"])
def space_calendar(request, space_id: int):
    """Занятые интервалы пространства на дату (без данных клиентов)."""
    try:
        day = datetime.strptime(request.GET.get("date", ""), "%Y-%m-%d").replace(tzinfo=TZ)
    except ValueError:
        return _error("Укажите дату в формате ГГГГ-ММ-ДД")
    with connection.cursor() as cur:
        cur.execute(
            "SELECT start_at, end_at FROM bookings WHERE space_id = %s AND occupies_slot "
            "AND tstzrange(start_at, end_at) && tstzrange(%s, %s) ORDER BY start_at",
            [space_id, day, day + timedelta(days=1)])
        rows = cur.fetchall()
    return JsonResponse([{"start_at": iso(a), "end_at": iso(b)} for a, b in rows], safe=False)


# --- расчёт и создание ------------------------------------------------------
def _quote_json(q: rules.Quote) -> dict:
    return {
        "total": float(q.total),
        "tariff_cost": float(q.tariff_cost),
        "services_cost": float(q.services_cost),
        "duration_min": q.minutes,
        "balance_before_min": q.balance_before,
        "balance_after_min": q.balance_after,
    }


@require_roles(*CLIENT_ROLES)
@require_http_methods(["POST"])
def calculate(request):
    data = _json(request)
    if data is None:
        return _error("Некорректный запрос")
    try:
        quote = rules.build_quote(request.user_id, data)
    except BookingError as exc:
        return _error(exc.message, exc.status)
    return JsonResponse(_quote_json(quote))


@require_roles(*CLIENT_ROLES)
@require_http_methods(["POST"])
def create(request):
    data = _json(request)
    if data is None:
        return _error("Некорректный запрос")
    try:
        with transaction.atomic():
            quote = rules.build_quote(request.user_id, data, lock=True)
            with connection.cursor() as cur:
                cur.execute("SELECT id FROM booking_statuses WHERE name = %s", [rules.ST_PENDING])
                status_id = cur.fetchone()[0]
                cur.execute(
                    "INSERT INTO bookings (user_id, space_id, tariff_id, subscription_id, status_id, "
                    "start_at, end_at, source, cost, spent_minutes) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, 'клиент', %s, %s) RETURNING id",
                    [request.user_id, quote.space_id, quote.tariff_id, quote.subscription_id, status_id,
                     quote.start, quote.end, quote.total, quote.spent_minutes])
                booking_id = cur.fetchone()[0]
                for service_id, _name, price in quote.services:
                    cur.execute(
                        "INSERT INTO booking_services (booking_id, service_id, quantity, price_at_time) "
                        "VALUES (%s, %s, 1, %s)", [booking_id, service_id, price])
                if quote.subscription_id:
                    # Первая фаза: часы резервируются, спишутся окончательно после оказания услуги
                    cur.execute(
                        "UPDATE subscriptions SET balance_minutes = balance_minutes - %s, "
                        "reserved_minutes = reserved_minutes + %s WHERE id = %s",
                        [quote.minutes, quote.minutes, quote.subscription_id])
    except BookingError as exc:
        return _error(exc.message, exc.status)
    except IntegrityError as exc:
        # Запасной барьер от гонки: два клиента успели занять один слот одновременно
        if type(exc.__cause__).__name__ == "ExclusionViolation":
            return _error("Это время уже занято. Выберите другой интервал.", 409)
        raise
    return JsonResponse({"id": booking_id, "status": rules.ST_PENDING, "total": float(quote.total)}, status=201)


# --- мои брони, отмена ------------------------------------------------------
@require_roles(*CLIENT_ROLES)
@require_http_methods(["GET"])
def my_bookings(request):
    with connection.cursor() as cur:
        cur.execute(
            "SELECT b.id, s.id, s.name, b.start_at, b.end_at, bs.name, b.cost, "
            "(bs.name = ANY(%s) AND b.start_at > now()) "
            "FROM bookings b JOIN spaces s ON s.id = b.space_id "
            "JOIN booking_statuses bs ON bs.id = b.status_id "
            "WHERE b.user_id = %s AND b.start_at >= now() - interval '12 months' "
            "ORDER BY b.start_at DESC", [list(rules.CANCELLABLE), request.user_id])
        rows = cur.fetchall()
    return JsonResponse([
        {"id": r[0], "space_id": r[1], "space_name": r[2], "start_at": iso(r[3]), "end_at": iso(r[4]),
         "status": r[5], "cost": float(r[6]), "can_cancel": r[7]}
        for r in rows], safe=False)


def _own_booking(cur, booking_id: int, user_id: int, lock: bool = False) -> dict:
    cur.execute(
        "SELECT b.id, b.start_at, bs.name, b.subscription_id, b.spent_minutes, "
        "COALESCE((SELECT sum(p.amount) FROM payments p JOIN payment_statuses ps ON ps.id = p.status_id "
        "          WHERE p.booking_id = b.id AND ps.name = 'получен'), 0) "
        "FROM bookings b JOIN booking_statuses bs ON bs.id = b.status_id "
        "WHERE b.id = %s AND b.user_id = %s" + (" FOR UPDATE OF b" if lock else ""),
        [booking_id, user_id])
    row = cur.fetchone()
    if row is None:
        raise BookingError("Бронирование не найдено", 404)
    booking = dict(zip(("id", "start_at", "status", "subscription_id", "spent_minutes", "paid"), row))
    if booking["status"] not in rules.CANCELLABLE:
        raise BookingError("Эту бронь нельзя отменить", 409)
    if booking["start_at"] <= datetime.now(TZ):
        raise BookingError("Бронь уже началась, отменить её нельзя", 409)
    return booking


def _terms(booking: dict, conf: dict) -> dict:
    """Условия отмены: бесплатно, если до начала не меньше CancelThresholdMin минут."""
    threshold = conf["CancelThresholdMin"]
    minutes_left = (booking["start_at"] - datetime.now(TZ)).total_seconds() / 60
    spent, paid = booking["spent_minutes"], booking["paid"]
    on_time = minutes_left >= threshold
    free = on_time or (not spent and not paid)

    if on_time and spent:
        message = f"Отмена без потерь. Часы абонемента ({_fmt_minutes(spent)}) вернутся на баланс."
    elif on_time and paid:
        message = f"Отмена без потерь. Оплата будет возвращена в течение {conf['RefundProcessDays']} дн."
    elif on_time:
        message = "Бронь будет отменена без потерь."
    elif free:
        message = "Бронь будет отменена. Оплата не вносилась, часы абонемента не списывались."
    elif spent:
        message = (f"До начала меньше {_fmt_minutes(threshold)}. Часы абонемента "
                   f"({_fmt_minutes(spent)}) не вернутся.")
    else:
        message = f"До начала меньше {_fmt_minutes(threshold)}. Внесённая оплата не возвращается."
    return {"refund": free, "message": message}


@require_roles(*CLIENT_ROLES)
@require_http_methods(["GET"])
def cancel_terms(request, booking_id: int):
    try:
        with connection.cursor() as cur:
            booking = _own_booking(cur, booking_id, request.user_id)
    except BookingError as exc:
        return _error(exc.message, exc.status)
    return JsonResponse(_terms(booking, rules.load_settings()))


@require_roles(*CLIENT_ROLES)
@require_http_methods(["DELETE"])
def cancel(request, booking_id: int):
    conf = rules.load_settings()
    try:
        with transaction.atomic(), connection.cursor() as cur:
            booking = _own_booking(cur, booking_id, request.user_id, lock=True)
            terms = _terms(booking, conf)

            cur.execute("UPDATE bookings SET status_id = (SELECT id FROM booking_statuses WHERE name = %s) "
                        "WHERE id = %s", [rules.ST_CANCELLED, booking_id])
            spent = booking["spent_minutes"]
            if booking["subscription_id"] and spent:
                # Резерв снимается всегда; на баланс часы возвращаются только при своевременной отмене
                cur.execute(
                    "UPDATE subscriptions SET reserved_minutes = reserved_minutes - %s, "
                    "balance_minutes = balance_minutes + %s WHERE id = %s",
                    [spent, spent if terms["refund"] else 0, booking["subscription_id"]])
            if terms["refund"] and booking["paid"]:
                cur.execute(
                    "UPDATE payments SET status_id = (SELECT id FROM payment_statuses WHERE name = 'подлежит возврату') "
                    "WHERE booking_id = %s AND status_id = (SELECT id FROM payment_statuses WHERE name = 'получен')",
                    [booking_id])
    except BookingError as exc:
        return _error(exc.message, exc.status)
    return JsonResponse({"id": booking_id, "status": rules.ST_CANCELLED, "message": terms["message"]})


# --- остаток абонемента -----------------------------------------------------
@require_roles(*CLIENT_ROLES)
@require_http_methods(["GET"])
def subscription_balance(request):
    with connection.cursor() as cur:
        cur.execute(
            "SELECT balance_minutes, reserved_minutes, total_minutes, end_date FROM subscriptions "
            "WHERE user_id = %s AND start_date <= current_date AND end_date >= current_date "
            "ORDER BY end_date, id LIMIT 1", [request.user_id])
        row = cur.fetchone()
    if row is None:
        return _error("Активного абонемента нет", 404)
    return JsonResponse({"balance_minutes": row[0], "reserved_minutes": row[1],
                         "total_minutes": row[2], "end_date": row[3].isoformat()})