"""Правила бронирования: проверка времени, расчёт стоимости, параметры системы."""
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import connection

TZ = ZoneInfo(settings.TIME_ZONE)

ST_PENDING = "ожидает подтверждения"
ST_CONFIRMED = "подтверждено"
ST_PARTIAL = "оплачена частично"
ST_CANCELLED = "отменено"
# Эти брони клиент ещё может отменить (до начала)
CANCELLABLE = (ST_PENDING, ST_CONFIRMED, ST_PARTIAL)

GRID_MIN = 30   # время начала и окончания кратно 30 минутам


class BookingError(Exception):
    """Ошибка бизнес-правил. Текст показывается пользователю."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def iso(dt: datetime) -> str:
    """Дата и время в часовом поясе системы, например 2026-12-22T10:00+03:00."""
    return dt.astimezone(TZ).isoformat(timespec="minutes")


def load_settings() -> dict:
    """Параметры системы из таблицы system_settings (с запасными значениями)."""
    conf = {"CancelThresholdMin": 120, "BookingHorizonDays": 30, "MinDurationMin": 30,
            "WorkHours": "08:00-22:00", "RefundProcessDays": 5}
    with connection.cursor() as cur:
        cur.execute("SELECT key, value, value_type FROM system_settings")
        for key, value, value_type in cur.fetchall():
            conf[key] = int(value) if value_type == "int" else value
    return conf


def parse_moment(value, field: str) -> datetime:
    """Строка вида 2026-12-22T10:00 -> время с поясом. Без пояса считаем, что время системное."""
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError:
        raise BookingError(f"Некорректное значение поля {field}")
    return dt.replace(tzinfo=TZ) if dt.tzinfo is None else dt.astimezone(TZ)


def _work_hours(conf: dict) -> tuple[time, time]:
    try:
        opens, closes = str(conf["WorkHours"]).split("-")
        return time.fromisoformat(opens.strip()), time.fromisoformat(closes.strip())
    except ValueError:
        return time(8, 0), time(22, 0)


def check_interval(start: datetime, end: datetime, conf: dict, type_min_duration: int) -> int:
    """Проверяет интервал. Возвращает длительность в минутах или бросает BookingError."""
    now = datetime.now(TZ)
    if start <= now:
        raise BookingError("Нельзя забронировать время в прошлом")
    if end <= start:
        raise BookingError("Время окончания должно быть позже начала")
    if start.date() != end.date():
        raise BookingError("Бронь должна начинаться и заканчиваться в один день")
    if any(m.minute % GRID_MIN or m.second for m in (start, end)):
        raise BookingError("Время начала и окончания должно быть кратно 30 минутам")

    minutes = int((end - start).total_seconds() // 60)
    minimum = max(conf["MinDurationMin"], type_min_duration)
    if minutes < minimum:
        raise BookingError(f"Минимальная длительность брони — {minimum} мин")

    if start > now + timedelta(days=conf["BookingHorizonDays"]):
        raise BookingError(f"Бронировать можно не более чем на {conf['BookingHorizonDays']} дн. вперёд")

    opens, closes = _work_hours(conf)
    if start.time() < opens or end.time() > closes:
        raise BookingError(f"Коворкинг работает с {opens:%H:%M} до {closes:%H:%M}")
    return minutes


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class Quote:
    space_id: int
    start: datetime
    end: datetime
    minutes: int
    tariff_id: int
    subscription_id: int | None
    balance_before: int | None
    services: list          # [(id, name, price)]
    tariff_cost: Decimal
    services_cost: Decimal

    @property
    def total(self) -> Decimal:
        return self.tariff_cost + self.services_cost

    @property
    def spent_minutes(self) -> int:
        return self.minutes if self.subscription_id else 0

    @property
    def balance_after(self) -> int | None:
        return None if self.balance_before is None else self.balance_before - self.spent_minutes


def build_quote(user_id: int, data: dict, lock: bool = False) -> Quote:
    """Проверяет заявку на бронь и считает стоимость.

    lock=True — строка абонемента блокируется до конца транзакции (при создании брони).
    Часы абонемента используются, если их хватает на всю бронь целиком; иначе
    бронь оплачивается по разовому тарифу.
    """
    try:
        space_id = int(data.get("space_id"))
    except (TypeError, ValueError):
        raise BookingError("Не указано пространство")
    start = parse_moment(data.get("start_at"), "start_at")
    end = parse_moment(data.get("end_at"), "end_at")

    raw_ids = data.get("service_ids") or []
    if not isinstance(raw_ids, list):
        raise BookingError("Некорректный список услуг")
    try:
        service_ids = sorted({int(i) for i in raw_ids})
    except (TypeError, ValueError):
        raise BookingError("Некорректный список услуг")

    conf = load_settings()
    with connection.cursor() as cur:
        cur.execute(
            "SELECT s.is_active, st.min_duration_min FROM spaces s "
            "JOIN space_types st ON st.id = s.type_id WHERE s.id = %s", [space_id])
        row = cur.fetchone()
        if row is None or not row[0]:
            raise BookingError("Пространство не найдено или недоступно", 404)

        minutes = check_interval(start, end, conf, row[1])

        cur.execute(
            "SELECT 1 FROM bookings WHERE space_id = %s AND occupies_slot "
            "AND tstzrange(start_at, end_at) && tstzrange(%s, %s) LIMIT 1", [space_id, start, end])
        if cur.fetchone():
            raise BookingError("Это время уже занято. Выберите другой интервал.", 409)

        services = []
        if service_ids:
            cur.execute("SELECT id, name, price FROM extra_services WHERE id = ANY(%s) AND is_active", [service_ids])
            services = cur.fetchall()
            if len(services) != len(service_ids):
                raise BookingError("Выбрана недоступная дополнительная услуга")

        cur.execute(
            "SELECT s.id, s.balance_minutes, s.tariff_id, t.price_per_hour FROM subscriptions s "
            "JOIN tariffs t ON t.id = s.tariff_id "
            "WHERE s.user_id = %s AND s.start_date <= %s AND s.end_date >= %s AND s.balance_minutes >= %s "
            "ORDER BY s.end_date, s.id LIMIT 1" + (" FOR UPDATE OF s" if lock else ""),
            [user_id, start.date(), start.date(), minutes])
        sub = cur.fetchone()

        if sub:
            subscription_id, balance, tariff_id = sub[0], sub[1], sub[2]
            tariff_cost = Decimal("0")                       # часы покрываются абонементом
        else:
            cur.execute("SELECT id, price_per_hour FROM tariffs WHERE tariff_type = 'разовый' AND is_active "
                        "ORDER BY price_per_hour, id LIMIT 1")
            tariff = cur.fetchone()
            if tariff is None:
                raise BookingError("Тарифы не настроены. Обратитесь к администратору.", 409)
            subscription_id, balance, tariff_id = None, None, tariff[0]
            tariff_cost = _money(Decimal(tariff[1]) * minutes / 60)

    return Quote(
        space_id=space_id, start=start, end=end, minutes=minutes, tariff_id=tariff_id,
        subscription_id=subscription_id, balance_before=balance,
        services=[(s[0], s[1], Decimal(s[2])) for s in services],
        tariff_cost=tariff_cost,
        services_cost=sum((Decimal(s[2]) for s in services), Decimal("0")),
    )