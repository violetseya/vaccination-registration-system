"""把旧 SQLite 五表的英文字段原位改为中文，保留全部数据和约束。"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from backend import DB_COLUMNS, DB_TABLES, DEFAULT_DB


def migrate_chinese_columns(path: Path = DEFAULT_DB) -> Path | None:
    path = Path(path).resolve()
    with closing(sqlite3.connect(path)) as connection:
        actual = {
            table: [row[1] for row in connection.execute(f'PRAGMA table_info("{name}")')]
            for table, name in DB_TABLES.items()
        }
        old = all(actual[table] == list(DB_COLUMNS[table]) for table in DB_TABLES)
        current = all(actual[table] == list(DB_COLUMNS[table].values()) for table in DB_TABLES)
        if current:
            return None
        if not old:
            raise ValueError("数据库字段结构未知，无法自动改为中文字段名")

        backup_dir = path.parent / "backups"
        backup_dir.mkdir(exist_ok=True)
        backup = backup_dir / f"before_chinese_columns_{datetime.now():%Y%m%d_%H%M%S}.sqlite"
        if backup.exists():
            raise FileExistsError(f"备份文件已存在：{backup}")
        with closing(sqlite3.connect(backup)) as target:
            connection.backup(target)

        counts = {
            name: connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            for name in DB_TABLES.values()
        }
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            connection.execute("BEGIN IMMEDIATE")
            for table, name in DB_TABLES.items():
                for old_name, new_name in DB_COLUMNS[table].items():
                    connection.execute(
                        f'ALTER TABLE "{name}" RENAME COLUMN "{old_name}" TO "{new_name}"'
                    )
            for table, name in DB_TABLES.items():
                columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{name}")')]
                if columns != list(DB_COLUMNS[table].values()):
                    raise ValueError(f"{name} 的中文字段迁移不完整")
                if connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] != counts[name]:
                    raise ValueError(f"{name} 的记录数在迁移后发生变化")
            if connection.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("迁移后外键检查未通过")
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("迁移后完整性检查未通过")
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
    return backup


if __name__ == "__main__":
    result = migrate_chinese_columns()
    print(f"中文字段迁移完成；旧库备份：{result}" if result else "数据库字段已是中文，无需迁移")
