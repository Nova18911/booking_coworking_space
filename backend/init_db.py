"""Создание базы данных PostgreSQL по файлам database/schema.sql и database/seed.sql.

Запуск (из корня проекта):
    python backend/init_db.py              # создать БД и загрузить схему и данные
    python backend/init_db.py --recreate   # удалить БД и создать заново (все данные будут потеряны)

Параметры подключения берутся из backend/.env (DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT).
Пользователь должен иметь право создавать БД и расширения (например, postgres).
"""
import argparse
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg import sql

BACKEND_DIR = Path(__file__).resolve().parent
DATABASE_DIR = BACKEND_DIR.parent / "database"
SCHEMA_FILE = DATABASE_DIR / "schema.sql"
SEED_FILE = DATABASE_DIR / "seed.sql"

load_dotenv(BACKEND_DIR / ".env")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        sys.exit(f"Не задана переменная {name}. Проверьте файл backend/.env")
    return value


DB_NAME = env("DB_NAME")
CONN = {
    "user": env("DB_USER"),
    "password": env("DB_PASSWORD"),
    "host": env("DB_HOST", "127.0.0.1"),
    "port": env("DB_PORT", "5432"),
    "connect_timeout": 5,
}


def read_sql(path: Path) -> str:
    if not path.exists():
        sys.exit(f"Файл не найден: {path}")
    return path.read_text(encoding="utf-8")


def database_exists(cur) -> bool:
    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,))
    return cur.fetchone() is not None


def create_database(recreate: bool) -> None:
    """Создаёт пустую БД (подключаясь к служебной базе postgres)."""
    with psycopg.connect(dbname="postgres", autocommit=True, **CONN) as conn:
        with conn.cursor() as cur:
            exists = database_exists(cur)
            if exists and recreate:
                print(f"Удаляю базу {DB_NAME}...")
                cur.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(DB_NAME)))
                exists = False
            if not exists:
                print(f"Создаю базу {DB_NAME}...")
                cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DB_NAME)))
            else:
                print(f"База {DB_NAME} уже существует.")


def schema_loaded() -> bool:
    with psycopg.connect(dbname=DB_NAME, **CONN) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('public.roles') IS NOT NULL")
            return cur.fetchone()[0]


def load_schema_and_seed() -> None:
    """Выполняет schema.sql и seed.sql в одной транзакции: при ошибке изменения откатываются."""
    schema, seed = read_sql(SCHEMA_FILE), read_sql(SEED_FILE)
    with psycopg.connect(dbname=DB_NAME, **CONN) as conn:
        with conn.cursor() as cur:
            print("Применяю schema.sql...")
            cur.execute(schema)
            print("Применяю seed.sql...")
            cur.execute(seed)
        conn.commit()


def print_summary() -> None:
    with psycopg.connect(dbname=DB_NAME, **CONN) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'")
            tables = cur.fetchone()[0]
            cur.execute(
                "SELECT u.email, r.name FROM users u JOIN roles r ON r.id = u.role_id "
                "WHERE r.name = 'администратор' ORDER BY u.id LIMIT 1"
            )
            admin = cur.fetchone()
            cur.execute("SELECT count(*) FROM system_settings")
            settings = cur.fetchone()[0]
    print("\nГотово.")
    print(f"  Таблиц создано: {tables}")
    print(f"  Параметров системы: {settings}")
    if admin:
        print(f"  Администратор по умолчанию: {admin[0]} (смените пароль после первого входа)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Создание БД коворкинга")
    parser.add_argument("--recreate", action="store_true", help="удалить БД и создать заново")
    args = parser.parse_args()

    try:
        create_database(args.recreate)
        if schema_loaded():
            print("Схема уже загружена, пропускаю. Для пересоздания запустите с ключом --recreate.")
            return
        load_schema_and_seed()
        print_summary()
    except psycopg.OperationalError as exc:
        sys.exit(f"Не удалось подключиться к PostgreSQL ({CONN['host']}:{CONN['port']}): {exc}\n"
                 "Проверьте, что сервер запущен, а логин и пароль в backend/.env верны.")
    except psycopg.Error as exc:
        sys.exit(f"Ошибка SQL: {exc}")


if __name__ == "__main__":
    main()