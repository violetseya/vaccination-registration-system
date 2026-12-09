"""把旧演示库的工作人员账号迁为编号账号，保留全部业务数据。"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from backend import DEFAULT_DB


ROOT = Path(__file__).resolve().parent


def migrate_demo_accounts(path: Path = DEFAULT_DB) -> Path | None:
    path = Path(path).resolve()
    with closing(sqlite3.connect(path)) as connection:
        columns = [row[1] for row in connection.execute('PRAGMA table_info("工作人员")')]
        if columns == ["staff_id", "username", "full_name", "role", "status"]:
            return None
        if columns != ["staff_id", "username", "full_name", "role", "password_hash", "status"]:
            raise ValueError("工作人员表结构未知，无法自动迁移")

        backup_dir = path.parent / "backups"
        backup_dir.mkdir(exist_ok=True)
        backup = backup_dir / f"before_demo_accounts_{datetime.now():%Y%m%d_%H%M%S}.sqlite"
        if backup.exists():
            raise FileExistsError(f"备份文件已存在：{backup}")
        with closing(sqlite3.connect(backup)) as target:
            connection.backup(target)

        source = (ROOT / "schema.sql").read_text(encoding="utf-8")
        table_sql = source.split('CREATE TABLE "工作人员" (', 1)[1].split('CREATE TABLE "接种记录"', 1)[0]
        table_sql = 'CREATE TABLE "工作人员_new" (' + table_sql.strip()
        insert_trigger = 'CREATE TRIGGER validate_vaccinator_insert ' + source.split(
            'CREATE TRIGGER validate_vaccinator_insert', 1
        )[1].split('CREATE TRIGGER validate_vaccinator_change', 1)[0].strip()
        connection.execute("PRAGMA foreign_keys = OFF")
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("DROP TRIGGER validate_vaccinator_insert")
            connection.execute(table_sql)
            connection.execute(
                'INSERT INTO "工作人员_new" (staff_id, username, full_name, role, status) '
                "SELECT staff_id, printf('%03d', staff_id), "
                "CASE WHEN staff_id = 12 AND full_name = '演示登记员' THEN '演示管理员02' ELSE full_name END, "
                "CASE WHEN role = '登记员' THEN '管理员' ELSE role END, status FROM \"工作人员\""
            )
            connection.execute('DROP TABLE "工作人员"')
            connection.execute('ALTER TABLE "工作人员_new" RENAME TO "工作人员"')
            connection.execute(insert_trigger)
            if connection.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("迁移后外键检查未通过")
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("迁移后完整性检查未通过")
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.execute("PRAGMA foreign_keys = ON")
    return backup


if __name__ == "__main__":
    result = migrate_demo_accounts()
    print(f"账号迁移完成；旧库备份：{result}" if result else "数据库已是编号账号，无需迁移")
