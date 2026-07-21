"""Database migration CLI untuk SIDEBA.

Mendukung perintah ala Laravel:
- python migrate.py status
- python migrate.py migrate
"""

import os
import sys
from importlib import import_module
from pathlib import Path
from typing import List

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
MIGRATION_TABLE = "sideba_migrations"


def _load_env() -> None:
    load_dotenv()


def _get_db_url() -> str:
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "3306")
    user = os.getenv("DB_USERNAME", "root")
    password = os.getenv("DB_PASSWORD", "")
    database_name = os.getenv("DB_DATABASE", "sideba")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{database_name}?charset=utf8mb4"


def _get_engine():
    return create_engine(_get_db_url(), pool_pre_ping=True)


def _ensure_migration_table(engine):
    with engine.connect() as conn:
        conn.execute(text(
            f"CREATE TABLE IF NOT EXISTS {MIGRATION_TABLE} ("
            "id INT PRIMARY KEY AUTO_INCREMENT, "
            "migration VARCHAR(255) NOT NULL UNIQUE, "
            "batch INT NOT NULL, "
            "applied_at DATETIME NOT NULL"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;"
        ))
        conn.commit()


def _list_migration_files() -> List[Path]:
    return sorted([p for p in MIGRATIONS_DIR.glob("*.py") if p.name != "__init__.py"])


def _applied_migrations(engine) -> List[str]:
    with engine.connect() as conn:
        result = conn.execute(text(f"SELECT migration FROM {MIGRATION_TABLE} ORDER BY id")).fetchall()
    return [row[0] for row in result]


def _record_migration(engine, migration_name: str, batch: int) -> None:
    with engine.connect() as conn:
        conn.execute(
            text(f"INSERT INTO {MIGRATION_TABLE} (migration, batch, applied_at) VALUES (:migration, :batch, NOW())"),
            {"migration": migration_name, "batch": batch},
        )
        conn.commit()


def _get_next_batch(engine) -> int:
    with engine.connect() as conn:
        result = conn.execute(text(f"SELECT MAX(batch) FROM {MIGRATION_TABLE}")).fetchone()
    return int(result[0] or 0) + 1


def status() -> None:
    engine = _get_engine()
    _ensure_migration_table(engine)
    applied = set(_applied_migrations(engine))
    files = _list_migration_files()

    print("Migration status:")
    for path in files:
        name = path.stem
        marker = "✔" if name in applied else "✗"
        print(f" {marker} {name}")


def migrate() -> None:
    engine = _get_engine()
    _ensure_migration_table(engine)
    applied = set(_applied_migrations(engine))
    files = _list_migration_files()
    next_batch = _get_next_batch(engine)

    pending = [path for path in files if path.stem not in applied]
    if not pending:
        print("Tidak ada migrasi baru.")
        return

    for path in pending:
        module_name = f"migrations.{path.stem}"
        print(f"Menjalankan migrasi: {path.stem}")
        module = import_module(module_name)

        if not hasattr(module, "metadata"):
            raise RuntimeError(f"Migration {path.stem} tidak memiliki objek metadata")

        with engine.connect() as conn:
            module.metadata.create_all(conn)
            conn.commit()

        _record_migration(engine, path.stem, next_batch)
        print(f"Migrasi selesai: {path.stem}")


def help_text() -> None:
    print("Usage: python migrate.py [status|migrate]")


def main() -> None:
    _load_env()
    if len(sys.argv) != 2:
        help_text()
        return

    command = sys.argv[1].lower()
    if command == "status":
        status()
    elif command == "migrate":
        migrate()
    else:
        help_text()


if __name__ == "__main__":
    main()
