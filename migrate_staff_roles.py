"""将旧 SQLite 库的登记员并入管理员，保留工作人员编号和业务记录。"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from backend import DEFAULT_DB


LEGACY_STAFF_TABLE = '''CREATE TABLE "工作人员_new" (
    staff_id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE CHECK (username = printf('%03d', staff_id)),
    full_name TEXT NOT NULL CHECK (length(trim(full_name)) > 0),
    role TEXT NOT NULL CHECK (role IN ('管理员', '接种员')),
    status TEXT NOT NULL DEFAULT '启用' CHECK (status IN ('启用', '停用'))
)'''
LEGACY_INSERT_TRIGGER = '''CREATE TRIGGER validate_vaccinator_insert BEFORE INSERT ON "接种记录"
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM "工作人员" WHERE staff_id = NEW.vaccinator_id
          AND role = '接种员' AND status = '启用'
    ) THEN RAISE(ABORT, '接种人员账号无效或未启用') END;
END'''
LEGACY_CHANGE_TRIGGER = '''CREATE TRIGGER validate_vaccinator_change BEFORE UPDATE OF vaccinator_id ON "接种记录"
WHEN NEW.vaccinator_id <> OLD.vaccinator_id
BEGIN
    SELECT RAISE(ABORT, '接种人员身份不可更改');
END'''


def migrate_staff_roles(path: Path = DEFAULT_DB) -> Path | None:
    path = Path(path).resolve()
    with closing(sqlite3.connect(path)) as connection:
        row = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = '工作人员'"
        ).fetchone()
        if row is None:
            raise ValueError("数据库缺少工作人员表")
        if "登记员" not in row[0]:
            return None
        columns = [item[1] for item in connection.execute('PRAGMA table_info("工作人员")')]
        if columns != ["staff_id", "username", "full_name", "role", "status"]:
            raise ValueError("工作人员表结构未知，请先完成编号账号迁移")

        backup_dir = path.parent / "backups"
        backup_dir.mkdir(exist_ok=True)
        backup = backup_dir / f"before_two_roles_{datetime.now():%Y%m%d_%H%M%S}.sqlite"
        if backup.exists():
            raise FileExistsError(f"备份文件已存在：{backup}")
        with closing(sqlite3.connect(backup)) as target:
            connection.backup(target)

        prior_count = connection.execute('SELECT COUNT(*) FROM "工作人员"').fetchone()[0]
        seq_row = connection.execute(
            "SELECT seq FROM sqlite_sequence WHERE name = '工作人员'"
        ).fetchone()
        prior_sequence = seq_row[0] if seq_row else 0

        connection.execute("PRAGMA foreign_keys = OFF")
        try:
            connection.execute("BEGIN IMMEDIATE")
            old_triggers = connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'trigger' "
                "AND tbl_name = '接种记录' AND name LIKE 'validate_vaccinator_%'"
            ).fetchall()
            for (name,) in old_triggers:
                connection.execute(f'DROP TRIGGER "{name.replace(chr(34), chr(34) * 2)}"')
            connection.execute(LEGACY_STAFF_TABLE)
            connection.execute(
                'INSERT INTO "工作人员_new" (staff_id, username, full_name, role, status) '
                "SELECT staff_id, username, "
                "CASE WHEN staff_id = 12 AND full_name = '演示登记员' THEN '演示管理员02' ELSE full_name END, "
                "CASE WHEN role = '登记员' THEN '管理员' ELSE role END, status FROM \"工作人员\""
            )
            connection.execute('DROP TABLE "工作人员"')
            connection.execute('ALTER TABLE "工作人员_new" RENAME TO "工作人员"')
            connection.execute(LEGACY_INSERT_TRIGGER)
            connection.execute(LEGACY_CHANGE_TRIGGER)
            if prior_sequence:
                result = connection.execute(
                    "UPDATE sqlite_sequence SET seq = MAX(seq, ?) WHERE name = '工作人员'",
                    (prior_sequence,),
                )
                if not result.rowcount:
                    connection.execute(
                        "INSERT INTO sqlite_sequence (name, seq) VALUES ('工作人员', ?)",
                        (prior_sequence,),
                    )
            if connection.execute('SELECT COUNT(*) FROM "工作人员"').fetchone()[0] != prior_count:
                raise ValueError("迁移后工作人员数量不一致")
            if connection.execute('SELECT COUNT(*) FROM "工作人员" WHERE role = ?', ("登记员",)).fetchone()[0]:
                raise ValueError("迁移后仍有登记员角色")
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
    result = migrate_staff_roles()
    print(f"两角色迁移完成；旧库备份：{result}" if result else "数据库已是两种角色，无需迁移")
