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
                        'JOIN "接种人" p ON p."接种人ID"=r."接种人ID" '
                        'JOIN "疫苗" v ON v."疫苗ID"=r."疫苗ID" '
                        'JOIN "接种点" s ON s."接种点ID"=r."接种点ID" '
                        'JOIN "工作人员" w ON w."工作人员ID"=r."接种人员ID"').fetchone()[0] == counts["接种记录"]
    assert conn.execute('SELECT count(*) FROM "接种记录" r JOIN "工作人员" w '
                        'ON w."工作人员ID"=r."接种人员ID" WHERE w."角色" <> ?', ("接种员",)).fetchone()[0] == 0
    roles = {row[0] for row in conn.execute('SELECT DISTINCT "角色" FROM "工作人员"')}
    assert roles == {"管理员", "接种员"}, f"工作人员角色不正确：{roles}"
    staff_schema = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='工作人员'").fetchone()[0]
    assert '"角色" IN (\'管理员\', \'接种员\')' in staff_schema and "登记员" not in staff_schema
    assert conn.execute('SELECT count(*) FROM "工作人员" WHERE "登录账号" <> printf(\'%03d\', "工作人员ID")').fetchone()[0] == 0
    indexes = {row[1] for row in conn.execute('PRAGMA index_list("接种记录")') if row[2]}
    assert "idx_records_recipient_vaccine_dose" in indexes
    expected_unique = {
        "接种人": {("证件类型", "证件号码")},
        "疫苗": {("批准文号",)},
        "接种点": {("接种点名称", "详细地址")},
        "工作人员": {("登录账号",)},
        "接种记录": {("接种人ID", "疫苗ID", "剂次")},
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
            conn.execute('INSERT INTO "接种记录" ("接种人ID","疫苗ID","接种点ID","剂次","疫苗批号","接种时间","接种人员ID") '
                         'VALUES (999999,1,1,1,"TEST","2026-12-08 10:00:00",1)')
            raise AssertionError("无效接种人外键未被拒绝")
        except sqlite3.IntegrityError:
            pass
        try:
            conn.execute('INSERT INTO "工作人员" ("工作人员ID", "登录账号", "姓名", "角色", "状态") '
                         'VALUES (999999, "999999", "测试人员", "登记员", "启用")')
            raise AssertionError("旧登记员角色未被数据库拒绝")
        except sqlite3.IntegrityError:
            pass
        try:
            conn.execute('DELETE FROM "工作人员" WHERE "工作人员ID"=(SELECT "接种人员ID" FROM "接种记录" LIMIT 1)')
            raise AssertionError("有接种记录的工作人员被删除")
        except sqlite3.IntegrityError:
            pass
        try:
            conn.execute('INSERT INTO "工作人员" ("工作人员ID", "登录账号", "姓名", "角色", "状态") '
                         'VALUES (999999, "wrong", "测试人员", "接种员", "启用")')
            raise AssertionError("工作人员账号与编号不一致时未被拒绝")
        except sqlite3.IntegrityError:
            pass
    finally:
        conn.rollback()

print(f"验证通过：{counts}；5 张中文表、{sum(map(len, columns.values()))} 个字段、4 个外键；ER 图一致，完整性约束生效。")
