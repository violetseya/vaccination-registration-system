"""在临时 SQLite 副本上验证五表 CRUD、身份绑定和统计。"""
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from backend import DEFAULT_DB, DataError, Database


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


if __name__ == "__main__":
    unittest.main()
