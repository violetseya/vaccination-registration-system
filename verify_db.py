"""验证五张中文 SQLite 表、ER 图、测试数据和完整性约束。"""
import re
import sqlite3
from pathlib import Path

from generate_er import DB, LABELS, RELATIONS, check_database

with sqlite3.connect(DB) as conn:
    conn.execute("PRAGMA foreign_keys = ON")
    columns = check_database(conn)
    counts = {name: conn.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0] for name in LABELS}
    assert all(count >= 10 for count in counts.values()), f"有数据表不足 10 行：{counts}"
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    assert conn.execute('SELECT count(*) FROM "接种记录" r '
                        'JOIN "接种人" p ON p.recipient_id=r.recipient_id '
                        'JOIN "疫苗" v ON v.vaccine_id=r.vaccine_id '
                        'JOIN "接种点" s ON s.site_id=r.site_id '
                        'JOIN "工作人员" w ON w.staff_id=r.vaccinator_id').fetchone()[0] == counts["接种记录"]
    assert conn.execute('SELECT count(*) FROM "接种记录" r JOIN "工作人员" w ON w.staff_id=r.vaccinator_id WHERE w.role <> "接种员"').fetchone()[0] == 0
    roles = {row[0] for row in conn.execute('SELECT DISTINCT role FROM "工作人员"')}
    assert roles == {"管理员", "接种员"}, f"工作人员角色不正确：{roles}"
    staff_schema = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='工作人员'").fetchone()[0]
    assert "role IN ('管理员', '接种员')" in staff_schema and "登记员" not in staff_schema
    assert conn.execute('SELECT count(*) FROM "工作人员" WHERE username <> printf(\'%03d\', staff_id)').fetchone()[0] == 0
    indexes = {row[1] for row in conn.execute('PRAGMA index_list("接种记录")') if row[2]}
    assert "idx_records_recipient_vaccine_dose" in indexes
    expected_unique = {
        "接种人": {("document_type", "document_no")},
        "疫苗": {("approval_no",)},
        "接种点": {("site_name", "address")},
        "工作人员": {("username",)},
        "接种记录": {("recipient_id", "vaccine_id", "dose_no")},
    }
    for table, required in expected_unique.items():
        actual = {
            tuple(item[2] for item in conn.execute(f'PRAGMA index_info("{index[1]}")'))
            for index in conn.execute(f'PRAGMA index_list("{table}")') if index[2]
        }
        assert required <= actual, f"{table} 缺少唯一约束：{required - actual}"

    diagram = (Path(__file__).resolve().parent / "ER图.md").read_text(encoding="utf-8")
    for table, expected in LABELS.items():
        block = re.search(rf"(?m)^    {table} \{{\n(.*?)^    \}}", diagram, re.S | re.M)
        assert block, f"ER 图缺少 {table}"
        attributes = re.findall(r"(?m)^        (INTEGER|TEXT) (\w+)(?: (PK|FK))? ", block.group(1))
        assert [(name, kind) for kind, name, _ in attributes] == [(row["name"], row["type"]) for row in columns[table]]
        assert [name for _, name, flag in attributes if flag == "PK"] == [expected[0][0]]
        assert {name for _, name, flag in attributes if flag == "FK"} == (
            {source for source, _, _, _ in RELATIONS} if table == "接种记录" else set())
    for source, parent, target, _ in RELATIONS:
        assert f"{parent} ||--o{{ 接种记录" in diagram
        assert source in [row["name"] for row in columns["接种记录"]]
        assert target in [row["name"] for row in columns[parent]]

    conn.execute("BEGIN")
    try:
        try:
            conn.execute('INSERT INTO "接种记录" (recipient_id,vaccine_id,site_id,dose_no,batch_no,vaccinated_at,vaccinator_id) '
                         'VALUES (999999,1,1,1,"TEST","2026-12-08 10:00:00",1)')
            raise AssertionError("无效接种人外键未被拒绝")
        except sqlite3.IntegrityError:
            pass
        try:
            conn.execute('INSERT INTO "工作人员" (staff_id, username, full_name, role, status) '
                         'VALUES (999999, "999999", "测试人员", "登记员", "启用")')
            raise AssertionError("旧登记员角色未被数据库拒绝")
        except sqlite3.IntegrityError:
            pass
        try:
            conn.execute('DELETE FROM "工作人员" WHERE staff_id=(SELECT vaccinator_id FROM "接种记录" LIMIT 1)')
            raise AssertionError("有接种记录的工作人员被删除")
        except sqlite3.IntegrityError:
            pass
        try:
            conn.execute('INSERT INTO "工作人员" (staff_id, username, full_name, role, status) '
                         'VALUES (999999, "wrong", "测试人员", "接种员", "启用")')
            raise AssertionError("工作人员账号与编号不一致时未被拒绝")
        except sqlite3.IntegrityError:
            pass
    finally:
        conn.rollback()

print(f"验证通过：{counts}；5 张中文表、{sum(map(len, columns.values()))} 个字段、4 个外键；ER 图一致，完整性约束生效。")
