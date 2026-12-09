"""从模拟 SQLite 数据生成 GitHub Pages 浏览器演示数据。"""
from __future__ import annotations

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from backend import DEFAULT_DB, DB_TABLES, Database
from generate_er import OUTPUT as ER_SVG
from web_server import DashboardHandler

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "docs"


def main(db_path: Path = DEFAULT_DB) -> None:
    db = Database(db_path)
    recipients = db.list_records("recipients")
    vaccines = db.list_records("vaccines")
    sites = db.list_records("vaccination_sites")
    staff = db.list_records("staff")
    records = db.list_records("vaccination_records")
    if (not recipients or
        any(not row["document_no"].startswith("DEMO-") for row in recipients) or
        any(not row["approval_no"].startswith("DEMO-") for row in vaccines) or
        any(not row["site_name"].startswith("模拟") for row in sites) or
        any(not row["full_name"].startswith(("测试", "演示")) for row in staff) or
        any(row["username"] != f"{row['staff_id']:03d}" for row in staff) or
        any(not row["batch_no"].startswith("DEMO-") for row in records)):
        raise SystemExit("发现非模拟数据，已停止导出，以免在 Pages 公开真实资料")
    tables = {
        table: db.list_records(table)
        for table in ("recipients", "vaccines", "vaccination_sites", "staff", "vaccination_records")
    }
    payload = {"tables": tables, "statistics": db.statistics_by_vaccine(),
               "metadata": DashboardHandler._metadata()}
    DOCS.mkdir(exist_ok=True)
    (DOCS / "demo_data.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = ["-- 与 schema.sql 配套的模拟数据；仅包含编号账号和两种工作人员角色。",
             "PRAGMA foreign_keys = ON;", "BEGIN TRANSACTION;"]
    with closing(sqlite3.connect(db_path)) as connection:
        for table in DB_TABLES.values():
            columns = [row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')]
            quoted_columns = ", ".join(f'"{column}"' for column in columns)
            for row in connection.execute(f'SELECT * FROM "{table}" ORDER BY 1'):
                literals = ", ".join(connection.execute("SELECT quote(?)", (value,)).fetchone()[0]
                                     for value in row)
                lines.append(f'INSERT INTO "{table}" ({quoted_columns}) VALUES ({literals});')
    lines.append("COMMIT;")
    (ROOT / "seed_test_data.sql").write_text("\n".join(lines) + "\n", encoding="utf-8")
    shutil.copyfile(ER_SVG, DOCS / "ER图.svg")
    print("已生成 GitHub Pages 浏览器演示数据、SQL 测试数据和 ER 图；未导出数据库文件")


if __name__ == "__main__":
    main()
