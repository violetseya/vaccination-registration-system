"""首次运行时，从公开的模拟数据在本机创建 SQLite 数据库。"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from backend import DEFAULT_DB, DB_TABLES, hash_password


ROOT = Path(__file__).resolve().parent
COLUMNS = {
    "recipients": ("recipient_id", "full_name", "document_type", "document_no", "birth_date", "gender", "contact_phone"),
    "vaccines": ("vaccine_id", "vaccine_name", "manufacturer", "vaccine_type", "approval_no", "standard_doses", "status"),
    "vaccination_sites": ("site_id", "site_name", "district", "address", "contact_phone", "status"),
    "staff": ("staff_id", "username", "full_name", "role", "password_hash", "status"),
    "vaccination_records": ("record_id", "recipient_id", "vaccine_id", "site_id", "dose_no", "batch_no", "vaccinated_at", "vaccinator_id"),
}


def demo_password(username: str) -> str:
    if username == "admin":
        return "AdminDemo2026!"
    if username == "registrar":
        return "RegisterDemo2026!"
    if username.startswith("vax") and username[3:].isdigit() and 1 <= int(username[3:]) <= 10:
        return f"VaxDemo{int(username[3:]):02d}!"
    raise ValueError(f"没有演示密码的账号：{username}")


def initialize_demo_db(path: Path = DEFAULT_DB) -> bool:
    """数据库不存在时生成它；已有文件一律保留。"""
    path = Path(path).resolve()
    if path.exists():
        return False
    data = json.loads((ROOT / "docs" / "demo_data.json").read_text(encoding="utf-8"))["tables"]
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix="vaccination_init_", suffix=".sqlite", dir=path.parent)
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        with closing(sqlite3.connect(temporary)) as connection:
            with connection:
                connection.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
                connection.execute("PRAGMA foreign_keys = ON")
                for table, columns in COLUMNS.items():
                    rows = data[table]
                    placeholders = ", ".join("?" for _ in columns)
                    names = ", ".join(f'"{column}"' for column in columns)
                    sql = f'INSERT INTO "{DB_TABLES[table]}" ({names}) VALUES ({placeholders})'
                    values = []
                    for row in rows:
                        values.append(tuple(hash_password(demo_password(row["username"])) if column == "password_hash"
                                            else row[column] for column in columns))
                    connection.executemany(sql, values)
                if connection.execute("PRAGMA foreign_key_check").fetchall():
                    raise ValueError("模拟数据存在无效外键")
                if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("新建数据库完整性检查未通过")
        if path.exists():
            return False
        os.replace(temporary, path)
        return True
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    print("已创建本机模拟 SQLite 数据库" if initialize_demo_db() else "数据库已存在，未覆盖")
