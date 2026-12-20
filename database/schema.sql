-- ============================================================================
-- Система управления бронированием коворкинг-пространства
-- Схема БД, PostgreSQL 14+ (файл database/schema.sql)
-- Запускать от имени суперпользователя (нужны расширения btree_gist и pgcrypto).
-- Файл можно запускать повторно: сначала удаляются старые таблицы (ВСЕ ДАННЫЕ БУДУТ ПОТЕРЯНЫ).
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS btree_gist;   -- запрет пересечения броней
CREATE EXTENSION IF NOT EXISTS pgcrypto;     -- хеширование пароля (bcrypt)

-- ---------------------------------------------------------------------------
-- 0. Удаление старых объектов (для повторного запуска)
-- ---------------------------------------------------------------------------
DROP TABLE IF EXISTS
    audit_log, notifications, waitlist, payments, booking_services, bookings,
    booking_groups, spaces, subscriptions, tariffs, users, organizations,
    system_settings, extra_services, space_types, payment_methods, payment_statuses,
    status_transitions, booking_statuses, roles
CASCADE;
DROP FUNCTION IF EXISTS trg_booking_status() CASCADE;
DROP FUNCTION IF EXISTS trg_audit_immutable() CASCADE;

-- ---------------------------------------------------------------------------
-- 1. Справочники
-- ---------------------------------------------------------------------------
CREATE TABLE roles (                              -- Роль
    id    smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name  varchar(50) NOT NULL UNIQUE
);

CREATE TABLE booking_statuses (                   -- Статус_брони
    id            smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          varchar(50) NOT NULL UNIQUE,
    occupies_slot boolean NOT NULL,               -- занимает ли слот
    is_final      boolean NOT NULL                -- финальный статус (переходов нет)
);

CREATE TABLE status_transitions (                 -- Переход_статуса
    from_status_id smallint NOT NULL REFERENCES booking_statuses(id),
    to_status_id   smallint NOT NULL REFERENCES booking_statuses(id),
    PRIMARY KEY (from_status_id, to_status_id),
    CHECK (from_status_id <> to_status_id)
);

CREATE TABLE payment_statuses (                   -- Статус_платежа
    id    smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name  varchar(50) NOT NULL UNIQUE
);

CREATE TABLE payment_methods (                    -- Способ_оплаты
    id    smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name  varchar(50) NOT NULL UNIQUE
);

CREATE TABLE space_types (                        -- Тип_пространства
    id               smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name             varchar(100) NOT NULL UNIQUE,
    min_duration_min integer NOT NULL DEFAULT 30 CHECK (min_duration_min >= 30)
);

CREATE TABLE extra_services (                     -- Доп_услуга
    id        integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name      varchar(100) NOT NULL UNIQUE,
    price     numeric(10,2) NOT NULL CHECK (price >= 0),
    is_active boolean NOT NULL DEFAULT true
);

CREATE TABLE system_settings (                    -- Параметр_системы
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    key         varchar(100) NOT NULL UNIQUE,
    value       varchar(255) NOT NULL,
    value_type  varchar(20)  NOT NULL CHECK (value_type IN ('int', 'string', 'time_range')),
    unit        varchar(20),
    description varchar(255),
    updated_at  timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- 2. Пользователи, организации, тарифы, абонементы
-- ---------------------------------------------------------------------------
CREATE TABLE organizations (                      -- Организация
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name           varchar(200) NOT NULL,
    inn            varchar(12)  NOT NULL UNIQUE CHECK (inn ~ '^[0-9]{10}([0-9]{2})?$'),
    contract_no    varchar(50),
    contract_date  date,
    contact_person varchar(150)
);

CREATE TABLE users (                              -- Пользователь
    id              integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email           varchar(254) NOT NULL UNIQUE,         -- логин
    password_hash   varchar(255) NOT NULL,                -- хеш с солью, пароль не хранится
    full_name       varchar(200) NOT NULL,
    phone           varchar(20),
    role_id         smallint NOT NULL REFERENCES roles(id),
    organization_id integer REFERENCES organizations(id),
    pd_consent      boolean NOT NULL DEFAULT false,       -- согласие на обработку ПДн
    consent_date    timestamptz,
    consent_version varchar(20),
    is_anonymized   boolean NOT NULL DEFAULT false,       -- ПДн обезличены
    is_active       boolean NOT NULL DEFAULT true,
    created_at      timestamptz NOT NULL DEFAULT now(),
    CHECK (NOT pd_consent OR consent_date IS NOT NULL)
);
CREATE INDEX ix_users_organization ON users(organization_id);

CREATE TABLE tariffs (                            -- Тариф
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name           varchar(100) NOT NULL,
    tariff_type    varchar(20)  NOT NULL CHECK (tariff_type IN ('разовый', 'абонемент')),
    price_per_hour numeric(10,2) NOT NULL CHECK (price_per_hour >= 0),
    is_active      boolean NOT NULL DEFAULT true
);

CREATE TABLE subscriptions (                      -- Абонемент
    id               integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id          integer NOT NULL REFERENCES users(id),
    tariff_id        integer NOT NULL REFERENCES tariffs(id),
    total_minutes    integer NOT NULL CHECK (total_minutes > 0),
    balance_minutes  integer NOT NULL CHECK (balance_minutes >= 0),   -- свободно
    reserved_minutes integer NOT NULL DEFAULT 0 CHECK (reserved_minutes >= 0),
    start_date       date NOT NULL,
    end_date         date NOT NULL,
    CHECK (end_date > start_date),
    CHECK (balance_minutes + reserved_minutes <= total_minutes)
);
CREATE INDEX ix_subscriptions_user ON subscriptions(user_id);

-- ---------------------------------------------------------------------------
-- 3. Пространства
-- ---------------------------------------------------------------------------
CREATE TABLE spaces (                             -- Пространство
    id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       varchar(100) NOT NULL UNIQUE,
    type_id    smallint NOT NULL REFERENCES space_types(id),
    capacity   integer NOT NULL CHECK (capacity > 0),
    equipment  text,
    photo      varchar(255),                      -- путь к файлу в каталоге медиа
    is_active  boolean NOT NULL DEFAULT true
);

-- ---------------------------------------------------------------------------
-- 4. Бронирование
-- ---------------------------------------------------------------------------
CREATE TABLE booking_groups (                     -- Групповая_бронь (2–20 броней проверяет приложение)
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    creator_id  integer NOT NULL REFERENCES users(id),
    name        varchar(150),
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE bookings (                           -- Бронирование
    id                integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id           integer NOT NULL REFERENCES users(id),         -- клиент
    space_id          integer NOT NULL REFERENCES spaces(id),
    tariff_id         integer NOT NULL REFERENCES tariffs(id),
    subscription_id   integer REFERENCES subscriptions(id),
    group_id          integer REFERENCES booking_groups(id),
    created_by        integer REFERENCES users(id),                  -- если бронь оформил администратор
    status_id         smallint NOT NULL REFERENCES booking_statuses(id),
    payment_method_id smallint REFERENCES payment_methods(id),       -- планируемый способ оплаты
    start_at          timestamptz NOT NULL,
    end_at            timestamptz NOT NULL,
    source            varchar(20) NOT NULL DEFAULT 'клиент' CHECK (source IN ('клиент', 'администратор')),
    cost              numeric(10,2) NOT NULL DEFAULT 0 CHECK (cost >= 0),
    spent_minutes     integer NOT NULL DEFAULT 0 CHECK (spent_minutes >= 0),
    comment           text,
    occupies_slot     boolean NOT NULL DEFAULT true,                 -- заполняется триггером
    created_at        timestamptz NOT NULL DEFAULT now(),
    CHECK (end_at > start_at),
    CHECK (end_at - start_at >= interval '30 minutes'),
    -- Две «занимающие слот» брони одного пространства не могут пересекаться
    CONSTRAINT bookings_no_overlap EXCLUDE USING gist (
        space_id WITH =,
        tstzrange(start_at, end_at) WITH &&
    ) WHERE (occupies_slot)
);
CREATE INDEX ix_bookings_user         ON bookings(user_id);
CREATE INDEX ix_bookings_space_start  ON bookings(space_id, start_at);
CREATE INDEX ix_bookings_status       ON bookings(status_id);
CREATE INDEX ix_bookings_group        ON bookings(group_id);

CREATE TABLE booking_services (                   -- Услуга_брони
    id             integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id     integer NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    service_id     integer NOT NULL REFERENCES extra_services(id),
    quantity       integer NOT NULL DEFAULT 1 CHECK (quantity > 0),
    price_at_time  numeric(10,2) NOT NULL CHECK (price_at_time >= 0),
    UNIQUE (booking_id, service_id)
);

CREATE TABLE payments (                           -- Платёж
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id  integer NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
    method_id   smallint NOT NULL REFERENCES payment_methods(id),
    status_id   smallint NOT NULL REFERENCES payment_statuses(id),
    amount      numeric(10,2) NOT NULL CHECK (amount > 0),
    paid_at     timestamptz NOT NULL DEFAULT now(),
    recorded_by integer REFERENCES users(id)      -- администратор, внёсший оплату
);
CREATE INDEX ix_payments_booking ON payments(booking_id);

CREATE TABLE waitlist (                           -- Лист_ожидания
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id     integer NOT NULL REFERENCES users(id),
    space_id    integer NOT NULL REFERENCES spaces(id),
    start_at    timestamptz NOT NULL,
    end_at      timestamptz NOT NULL,
    status      varchar(20) NOT NULL DEFAULT 'ожидает'
                CHECK (status IN ('ожидает', 'уведомлён', 'отменена')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    CHECK (start_at < end_at)
);
CREATE INDEX ix_waitlist_space_start ON waitlist(space_id, start_at);

-- ---------------------------------------------------------------------------
-- 5. Уведомления и аудит
-- ---------------------------------------------------------------------------
CREATE TABLE notifications (                      -- Уведомление
    id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id     integer NOT NULL REFERENCES users(id),
    booking_id  integer REFERENCES bookings(id) ON DELETE SET NULL,
    type        varchar(50) NOT NULL,
    channel     varchar(10) NOT NULL DEFAULT 'email' CHECK (channel IN ('email')),
    status      varchar(20) NOT NULL DEFAULT 'ожидает'
                CHECK (status IN ('ожидает', 'отправлено', 'ошибка')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    sent_at     timestamptz
);
CREATE INDEX ix_notifications_status ON notifications(status);

CREATE TABLE audit_log (                          -- Журнал_аудита (только добавление)
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    object_type varchar(50)  NOT NULL,
    object_id   integer      NOT NULL,
    action      varchar(20)  NOT NULL,
    field       varchar(100),
    old_value   text,
    new_value   text,
    changed_at  timestamptz  NOT NULL DEFAULT now(),
    user_id     integer REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX ix_audit_object ON audit_log(object_type, object_id);

-- ---------------------------------------------------------------------------
-- 6. Триггеры
-- ---------------------------------------------------------------------------
-- 6.1 Смена статуса брони только по таблице переходов; признак occupies_slot
CREATE OR REPLACE FUNCTION trg_booking_status() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.status_id IS DISTINCT FROM OLD.status_id THEN
        IF NOT EXISTS (SELECT 1 FROM status_transitions
                       WHERE from_status_id = OLD.status_id AND to_status_id = NEW.status_id) THEN
            RAISE EXCEPTION 'Недопустимый переход статуса брони: % -> %', OLD.status_id, NEW.status_id
                USING ERRCODE = '23514';
        END IF;
    END IF;
    SELECT occupies_slot INTO NEW.occupies_slot FROM booking_statuses WHERE id = NEW.status_id;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER bookings_status_biu
    BEFORE INSERT OR UPDATE ON bookings
    FOR EACH ROW EXECUTE FUNCTION trg_booking_status();

-- 6.2 Журнал аудита нельзя изменять и удалять
CREATE OR REPLACE FUNCTION trg_audit_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Журнал аудита нельзя изменять или удалять';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_log_no_change
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION trg_audit_immutable();