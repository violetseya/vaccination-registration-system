"""在临时 SQLite 副本上验证五表 CRUD、身份绑定和统计。"""
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from backend import DEFAULT_DB, DataError, Database
from migrate_staff_roles import migrate_staff_roles


class SystemTests(unittest.TestCase):
    def setUp(self):
        descriptor, name = tempfile.mkstemp(prefix="vaccination_test_", suffix=".sqlite", dir=Path(__file__).resolve().parent)
        os.close(descriptor)
        self.path = Path(name)
        self.addCleanup(self.path.unlink, missing_ok=True)
        with closing(sqlite3.connect(DEFAULT_DB)) as source, closing(sqlite3.connect(self.path)) as target:
            source.backup(target)
        self.db = Database(self.path)

    def test_five_table_crud_and_statistics(self):
        db = self.db
        staff = db.add_record("staff", {"full_name": "测试接种员", "role": "接种员", "status": "启用"})
        person = db.add_record("recipients", {"full_name": "功能测试人", "document_type": "其他证件", "document_no": "TEST-P-2026", "birth_date": "1999-01-01", "gender": "未说明", "contact_phone": "00000009991"})
        vaccine = db.add_record("vaccines", {"vaccine_name": "功能测试疫苗", "manufacturer": "测试企业", "vaccine_type": "测试类型", "approval_no": "TEST-V-2026", "standard_doses": 2})
        site = db.add_record("vaccination_sites", {"site_name": "功能测试点", "district": "测试区", "address": "测试路 1 号", "contact_phone": "00000009992"})
        record_payload = {"recipient_id": person, "vaccine_id": vaccine, "site_id": site, "batch_no": "TEST-B-1", "vaccinated_at": "2026-12-08 10:00:00"}
        record = db.add_record("vaccination_records", record_payload, actor_staff_id=staff)
        ids = {"staff": staff, "recipients": person, "vaccines": vaccine, "vaccination_sites": site, "vaccination_records": record}
        primary_keys = {"staff": "staff_id", "recipients": "recipient_id", "vaccines": "vaccine_id", "vaccination_sites": "site_id", "vaccination_records": "record_id"}
        for table, key in ids.items():
            self.assertIsNotNone(db.get_record(table, key))
            self.assertTrue(any(row[primary_keys[table]] == key for row in db.list_records(table)))
            self.assertGreaterEqual(db.list_records_page(table, "测试")["total"], 1)
        account = f"{staff:03d}"
        self.assertEqual(db.get_record("staff", staff)["username"], account)
        self.assertEqual(db.authenticate(account, "任意内容")["staff_id"], staff)
        self.assertEqual(db.authenticate(account, "")["staff_id"], staff)
        self.assertIsNone(db.authenticate("999", "任意内容"))
        with self.assertRaises(DataError):
            db.add_record("staff", {"full_name": "旧角色", "role": "登记员", "status": "启用"})
        with self.assertRaises(DataError):
            db.update_record("staff", staff, {"username": "999"})
        self.assertEqual(db.get_record("vaccination_records", record)["vaccinator_id"], staff)
        self.assertEqual(db.get_record("vaccination_records", record)["dose_no"], 1)
        self.assertEqual(db.dose_info(person, vaccine)["dose_no"], 2)
        self.assertEqual(next(row for row in db.statistics_by_vaccine() if row["vaccine_id"] == vaccine)["vaccination_count"], 1)
        changes = {"staff": {"full_name": "测试接种员甲"}, "recipients": {"contact_phone": "00000009993"}, "vaccines": {"manufacturer": "更新测试企业"}, "vaccination_sites": {"address": "测试路 2 号"}, "vaccination_records": {"batch_no": "TEST-B-2"}}
        for table, key in ids.items():
            self.assertTrue(db.update_record(table, key, changes[table]))
            field, value = next(iter(changes[table].items()))
            self.assertEqual(db.get_record(table, key)[field], value)
        with self.assertRaises(DataError):
            db.delete_record("staff", staff)
        with self.assertRaises(DataError):
            db.delete_record("recipients", person)
        for table in ("vaccination_records", "recipients", "vaccines", "vaccination_sites", "staff"):
            self.assertTrue(db.delete_record(table, ids[table]))

    def test_identity_and_integrity_rejections(self):
        db = self.db
        payload = {"recipient_id": 1, "vaccine_id": 3, "site_id": 1, "batch_no": "TEST-B", "vaccinated_at": "2026-12-08 11:00:00"}
        actor = db.authenticate("001", "任意内容")["staff_id"]
        with self.assertRaises(DataError):
            db.add_record("vaccination_records", {**payload, "vaccinator_id": actor}, actor_staff_id=actor)
        with self.assertRaises(DataError):
            db.add_record("vaccination_records", payload, actor_staff_id=db.authenticate("011", "任意内容")["staff_id"])
        with self.assertRaises(DataError):
            db.add_record("vaccination_records", {**payload, "dose_no": 1}, actor_staff_id=actor)
        with self.assertRaises(DataError):
            db.update_record("vaccination_records", 1, {"vaccinator_id": actor})
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_legacy_role_migration_preserves_staff_and_record(self):
        schema = (Path(__file__).resolve().parent / "schema.sql").read_text(encoding="utf-8")
        old_schema = schema.replace("role IN ('管理员', '接种员')",
                                    "role IN ('管理员', '登记员', '接种员')")
        with tempfile.TemporaryDirectory(prefix="vaccination_role_test_") as directory:
            path = Path(directory) / "legacy.sqlite"
            with closing(sqlite3.connect(path)) as conn:
                conn.executescript(old_schema)
                conn.execute("PRAGMA foreign_keys = ON")
                conn.executemany(
                    'INSERT INTO "工作人员" (staff_id, username, full_name, role, status) '
                    'VALUES (?, ?, ?, ?, ?)',
                    [(1, "001", "测试接种员", "接种员", "启用"),
                     (11, "011", "演示管理员", "管理员", "启用"),
                     (12, "012", "演示登记员", "登记员", "启用")],
                )
                conn.execute('INSERT INTO "接种人" VALUES (1, "测试人", "其他证件", "DEMO-P", "2000-01-01", "女", "00000000001")')
                conn.execute('INSERT INTO "疫苗" VALUES (1, "模拟疫苗", "模拟企业", "灭活", "DEMO-V", 2, "启用")')
                conn.execute('INSERT INTO "接种点" VALUES (1, "模拟点", "模拟区", "模拟地址", "00000000002", "启用")')
                conn.execute('INSERT INTO "接种记录" VALUES (1, 1, 1, 1, 1, "DEMO-B", "2026-01-01 10:00:00", 1)')
                conn.commit()
            backup = migrate_staff_roles(path)
            self.assertTrue(backup.is_file())
            self.assertIsNone(migrate_staff_roles(path))
            with closing(sqlite3.connect(path)) as conn:
                conn.execute("PRAGMA foreign_keys = ON")
                self.assertEqual(conn.execute('SELECT username, full_name, role FROM "工作人员" WHERE staff_id=12').fetchone(),
                                 ("012", "演示管理员02", "管理员"))
                self.assertEqual(conn.execute('SELECT vaccinator_id FROM "接种记录"').fetchone()[0], 1)
                self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute('INSERT INTO "工作人员" (staff_id,username,full_name,role,status) '
                                 'VALUES (13,"013","旧角色","登记员","启用")')
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute('INSERT INTO "接种记录" VALUES '
                                 '(2,1,1,1,2,"DEMO-B2","2026-01-02 10:00:00",12)')


if __name__ == "__main__":
    unittest.main()
