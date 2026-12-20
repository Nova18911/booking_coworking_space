-- ============================================================================
-- Начальные данные (файл database/seed.sql). Запускать после schema.sql
-- ============================================================================

INSERT INTO roles (name) VALUES
    ('клиент'), ('представитель организации'), ('администратор'), ('управляющий');

INSERT INTO booking_statuses (name, occupies_slot, is_final) VALUES
    ('ожидает подтверждения', true,  false),
    ('подтверждено',          true,  false),
    ('оплачена частично',     true,  false),
    ('отклонено',             false, true),
    ('отменено',              false, true),
    ('завершено',             true,  true);

INSERT INTO status_transitions (from_status_id, to_status_id)
SELECT f.id, t.id
FROM (VALUES
    ('ожидает подтверждения', 'подтверждено'),
    ('ожидает подтверждения', 'оплачена частично'),
    ('ожидает подтверждения', 'отклонено'),
    ('ожидает подтверждения', 'отменено'),
    ('оплачена частично',     'подтверждено'),
    ('оплачена частично',     'отменено'),
    ('подтверждено',          'отменено'),
    ('подтверждено',          'завершено')
) AS p(from_name, to_name)
JOIN booking_statuses f ON f.name = p.from_name
JOIN booking_statuses t ON t.name = p.to_name;

INSERT INTO payment_statuses (name) VALUES ('получен'), ('подлежит возврату'), ('возвращён');
INSERT INTO payment_methods  (name) VALUES ('наличные'), ('карта'), ('перевод');

INSERT INTO space_types (name, min_duration_min) VALUES
    ('Рабочее место', 30), ('Кабинет', 30), ('Переговорная', 30);

-- Тарифы, дополнительные услуги, пространства и клиенты не заполняются:
-- их добавляет администратор на странице «Пространства и тарифы».
-- Перед первой бронью нужно создать хотя бы один тариф с типом «разовый».

INSERT INTO system_settings (key, value, value_type, unit, description) VALUES
    ('CancelThresholdMin',  '120',          'int',        'мин', 'Порог бесплатной отмены до начала брони'),
    ('BookingHorizonDays',  '30',           'int',        'дн',  'Горизонт бронирования'),
    ('MinDurationMin',      '30',           'int',        'мин', 'Минимальная длительность брони'),
    ('WorkHours',           '08:00-22:00',  'time_range', NULL,  'Рабочие часы коворкинга'),
    ('PaymentWaitMin',      '120',          'int',        'мин', 'Срок ожидания оплаты до автоснятия брони'),
    ('LowBalanceMin',       '120',          'int',        'мин', 'Порог уведомления о низком остатке часов'),
    ('MaxGroupBookingSize', '20',           'int',        'шт',  'Максимум броней в групповой операции'),
    ('RefundProcessDays',   '5',            'int',        'дн',  'Срок обработки возврата'),
    ('Timezone',            'Europe/Moscow','string',     NULL,  'Часовой пояс системы');

-- Администратор по умолчанию. ПАРОЛЬ ТОЛЬКО ДЛЯ РАЗРАБОТКИ: смените его после первого входа.
INSERT INTO users (email, password_hash, full_name, phone, role_id, pd_consent, consent_date)
SELECT 'admin@coworking.local',
       crypt('Admin#2026', gen_salt('bf', 12)),
       'Администратор по умолчанию', NULL,
       r.id, true, now()
FROM roles r WHERE r.name = 'администратор';