"""一次性迁移旧四表数据库，保留原记录并建立中文表名和工作人员账号。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from backend import DEFAULT_DB, hash_password


ROOT = Path(__file__).resolve().parent
TEMP_DB = ROOT / "vaccination_registration_migrating.sqlite"
SCHEMA = ROOT / "schema.sql"
SEED = ROOT / "seed_test_data.sql"

COPIES = (
    ("recipients", "接种人", ("recipient_id", "full_name", "document_type", "document_no",
                           "birth_date", "gender", "contact_phone")),
    ("vaccines", "疫苗", ("vaccine_id", "vaccine_name", "manufacturer", "vaccine_type",
                       "approval_no", "standard_doses", "status")),
    ("vaccination_sites", "接种点", ("site_id", "site_name", "district", "address",
                               "contact_phone", "status")),
)


def sql_literal(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, int):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def export_seed(connection: sqlite3.Connection) -> None:
    tables = ("接种人", "疫苗", "接种点", "工作人员", "接种记录")
    lines = ["-- 与 schema.sql 配套的模拟数据；密码仅存储 PBKDF2 哈希。", "PRAGMA foreign_keys = ON;", "BEGIN TRANSACTION;"]
    for table in tables:
        columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]
        quoted = ", ".join('"' + name + '"' for name in columns)
        for row in connection.execute(f'SELECT * FROM "{table}" ORDER BY 1'):
            values = ", ".join(sql_literal(value) for value in row)
            lines.append(f'INSERT INTO "{table}" ({quoted}) VALUES ({values});')
    lines.append("COMMIT;")
    SEED.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    if TEMP_DB.exists():
        raise SystemExit(f"迁移临时文件已存在，请先检查：{TEMP_DB}")
    source = sqlite3.connect(DEFAULT_DB)
    source.row_factory = sqlite3.Row
    names = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if names != {"recipients", "vaccines", "vaccination_sites", "vaccination_records"}:
        source.close()
        raise SystemExit("当前数据库不是待迁移的旧四表结构，已停止")
    records = source.execute("SELECT * FROM vaccination_records ORDER BY record_id").fetchall()
    staff_names = sorted({row["vaccinator_name"] for row in records})
    if not staff_names:
        source.close()
        raise SystemExit("旧数据库没有接种人员，无法映射已有记录")
    target = sqlite3.connect(TEMP_DB)
    try:
        target.executescript(SCHEMA.read_text(encoding="utf-8"))
        target.execute("PRAGMA foreign_keys = ON")
        target.execute("BEGIN")
        for old_name, new_name, columns in COPIES:
            field_list = ", ".join(columns)
            markers = ", ".join("?" for _ in columns)
            rows = source.execute(f"SELECT {field_list} FROM {old_name} ORDER BY 1").fetchall()
            target.executemany(
                f'INSERT INTO "{new_name}" ({field_list}) VALUES ({markers})',
                [tuple(row[column] for column in columns) for row in rows],
            )
        staff_ids: dict[str, int] = {}
        for index, full_name in enumerate(staff_names, 1):
            username = f"vax{index:02d}"
            password = f"VaxDemo{index:02d}!"
            staff_ids[full_name] = target.execute(
                'INSERT INTO "工作人员" (username, full_name, role, password_hash, status) '
                'VALUES (?, ?, ?, ?, ?)',
                (username, full_name, "接种员", hash_password(password), "启用"),
            ).lastrowid
        for username, full_name, role, password in (
            ("admin", "演示管理员", "管理员", "AdminDemo2026!"),
            ("registrar", "演示登记员", "登记员", "RegisterDemo2026!"),
        ):
            target.execute(
                'INSERT INTO "工作人员" (username, full_name, role, password_hash, status) '
                'VALUES (?, ?, ?, ?, ?)',
                (username, full_name, role, hash_password(password), "启用"),
            )
        target.executemany(
            'INSERT INTO "接种记录" '
            '(record_id, recipient_id, vaccine_id, site_id, dose_no, batch_no, vaccinated_at, vaccinator_id) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            [
                (row["record_id"], row["recipient_id"], row["vaccine_id"], row["site_id"],
                 row["dose_no"], row["batch_no"], row["vaccinated_at"], staff_ids[row["vaccinator_name"]])
                for row in records
            ],
        )
        target.commit()
        if target.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("迁移后外键检查失败")
        if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("迁移后 SQLite 完整性检查失败")
        if target.execute('SELECT COUNT(*) FROM "接种记录"').fetchone()[0] != len(records):
            raise RuntimeError("迁移前后接种记录数量不一致")
        export_seed(target)
    except BaseException:
        target.rollback()
        target.close()
        source.close()
        TEMP_DB.unlink(missing_ok=True)
        raise
    target.close()
    source.close()
    TEMP_DB.replace(DEFAULT_DB)
    print(f"迁移完成：5 张中文表，保留 {len(records)} 条接种记录，建立 {len(staff_names) + 2} 个工作人员账号")


if __name__ == "__main__":
    main()
