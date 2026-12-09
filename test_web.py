"""在临时 SQLite 副本上通过本地 HTTP 验证登录、权限和身份绑定。"""
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from backend import DEFAULT_DB, DataError, Database
from web_server import make_handler


class WebTests(unittest.TestCase):
    def setUp(self):
        descriptor, name = tempfile.mkstemp(prefix="vaccination_web_test_", suffix=".sqlite", dir=Path(__file__).resolve().parent)
        os.close(descriptor)
        self.path = Path(name)
        with closing(sqlite3.connect(DEFAULT_DB)) as source, closing(sqlite3.connect(self.path)) as target:
            source.backup(target)
        self.db = Database(self.path)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.db))
        self.server.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.cookie = ""

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.path.unlink(missing_ok=True)

    def call(self, method, path, body=None):
        headers = {"Cookie": self.cookie} if self.cookie else {}
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(self.base + path, data=data, headers=headers, method=method)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            payload = response.read()
            cookie = response.headers.get("Set-Cookie")
            if cookie:
                self.cookie = cookie.split(";", 1)[0]
            if "application/json" in response.headers.get("Content-Type", ""):
                return response.status, json.loads(payload)
            return response.status, payload.decode("utf-8")

    def login(self, username, password):
        status, payload = self.call("POST", "/api/login", {"username": username, "password": password})
        self.assertEqual(status, 200, payload)
        return payload["user"]

    def test_database_status_and_open_current_file(self):
        self.assertEqual(self.call("POST", "/api/database/open")[0], 401)
        self.assertEqual(self.call("GET", "/api/health"),
                         (200, {"status": "ok", "database": "SQLite"}))
        self.login("001", "任意内容")
        with patch("web_server.open_database_file", return_value="opened") as opener:
            self.assertEqual(self.call("POST", "/api/database/open"),
                             (200, {"result": "opened", "filename": self.path.name}))
            opener.assert_called_once_with(self.path)
        with patch.object(self.db, "check_connection", side_effect=DataError("数据库不可读")):
            self.assertEqual(self.call("GET", "/api/health"),
                             (503, {"status": "unavailable", "error": "数据库不可读"}))

    def test_disabled_staff_account_cannot_continue_work(self):
        self.login("001", "任意内容")
        vaccinator_cookie = self.cookie
        self.cookie = ""
        self.login("011", "任意内容")
        admin_cookie = self.cookie
        self.assertEqual(self.call("PATCH", "/api/records/staff/1", {"status": "停用"})[0], 200)
        self.cookie = vaccinator_cookie
        self.assertEqual(self.call("GET", "/api/me")[0], 401)
        self.assertEqual(self.call("POST", "/api/records/vaccination_records", {})[0], 401)
        self.cookie = ""
        self.assertEqual(self.call("POST", "/api/login", {"username": "001", "password": "任意内容"})[0], 401)
        self.cookie = admin_cookie
        self.assertEqual(self.call("PATCH", "/api/records/staff/1", {"status": "启用"})[0], 200)
        self.cookie = ""
        self.assertEqual(self.call("POST", "/api/login", {"username": "001", "password": "任意内容"})[0], 200)

    def test_login_and_role_permissions(self):
        self.assertEqual(self.call("GET", "/")[0], 200)
        self.assertEqual(self.call("GET", "/vaccination_registration.sqlite")[0], 401)
        self.assertEqual(self.call("GET", "/api/meta")[0], 401)
        self.assertEqual(self.call("POST", "/api/login", {"username": "999", "password": "任意内容"})[0], 401)
        admin = self.login("011", "任意内容")
        self.assertEqual(admin["role"], "管理员")
        self.assertEqual(self.call("POST", "/api/login", {"username": "011", "password": ""})[0], 200)
        self.assertEqual(len(self.call("GET", "/api/meta")[1]["tables"]), 5)
        self.assertEqual(self.call("GET", "/api/records/staff?page=1")[0], 200)
        self.assertNotIn("password_hash", self.call("GET", "/api/records/staff/1")[1]["record"])
        self.assertEqual(self.call("POST", "/api/records/vaccination_records", {})[0], 403)
        self.assertEqual(self.call("POST", "/api/records/staff", {"full_name": "旧角色", "role": "登记员", "status": "启用"})[0], 400)
        created = self.call("POST", "/api/records/staff", {"full_name": "网页测试员", "role": "接种员", "status": "启用"})
        self.assertEqual(created[0], 201, created)
        new_id = created[1]["record"]["staff_id"]
        self.assertEqual(created[1]["record"]["username"], f"{new_id:03d}")
        self.assertEqual(self.call("PATCH", f"/api/records/staff/{new_id}", {"username": "999"})[0], 400)
        self.assertEqual(self.call("PATCH", f"/api/records/staff/{new_id}", {"full_name": "网页测试员甲"})[0], 200)
        self.assertEqual(self.call("DELETE", f"/api/records/staff/{new_id}")[0], 200)
        self.call("POST", "/api/logout")
        self.assertEqual(self.call("GET", "/api/me")[0], 401)
        merged = self.login("012", "任意内容")
        self.assertEqual(merged["role"], "管理员")
        self.assertEqual(self.call("GET", "/api/records/staff")[0], 200)
        self.assertEqual(self.call("POST", "/api/records/vaccination_records", {})[0], 403)
        self.assertEqual(self.call("GET", "/api/overview")[0], 200)
        status, response = self.call("POST", "/api/records/recipients", {
            "full_name": "网页测试接种人", "document_type": "其他证件",
            "document_no": "WEB-P-2026", "birth_date": "2000-01-01",
            "gender": "未说明", "contact_phone": "00000009993",
        })
        self.assertEqual(status, 201, response)
        person_id = response["record"]["recipient_id"]
        self.assertEqual(self.call("GET", f"/api/records/recipients/{person_id}")[0], 200)
        self.assertEqual(self.call("PATCH", f"/api/records/recipients/{person_id}", {"contact_phone": "00000009994"})[0], 200)
        self.assertEqual(self.call("DELETE", f"/api/records/recipients/{person_id}")[0], 200)

    def test_vaccinator_bound_to_login(self):
        actor = self.login("001", "任意内容")
        self.assertEqual(self.call("GET", "/api/records/staff")[0], 403)
        self.assertEqual(self.call("POST", "/api/records/vaccines", {})[0], 403)
        self.assertEqual(self.call("POST", "/api/records/vaccination_sites", {})[0], 403)
        status, person = self.call("POST", "/api/records/recipients", {
            "full_name": "接种员补录人", "document_type": "其他证件",
            "document_no": "WEB-FRONTLINE-P", "birth_date": "2000-01-01",
            "gender": "未说明", "contact_phone": "00000009995",
        })
        self.assertEqual(status, 201, person)
        person_id = person["record"]["recipient_id"]
        self.assertEqual(self.call("PATCH", f"/api/records/recipients/{person_id}", {"contact_phone": "00000009996"})[0], 200)
        self.assertEqual(self.call("DELETE", f"/api/records/recipients/{person_id}")[0], 200)
        payload = {"recipient_id": 1, "vaccine_id": 3, "site_id": 1, "batch_no": "WEB-BOUND", "vaccinated_at": "2026-12-08 11:00:00"}
        self.assertEqual(self.call("POST", "/api/records/vaccination_records", {**payload, "vaccinator_id": 2})[0], 400)
        status, response = self.call("POST", "/api/records/vaccination_records", payload)
        self.assertEqual(status, 201, response)
        record_id = response["record"]["record_id"]
        self.assertEqual(response["record"]["vaccinator_id"], actor["staff_id"])
        self.assertEqual(self.call("PATCH", f"/api/records/vaccination_records/{record_id}", {"vaccinator_id": 2})[0], 400)
        self.assertEqual(self.call("PATCH", f"/api/records/vaccination_records/{record_id}", {"batch_no": "WEB-CORRECTED"})[0], 200)
        self.call("POST", "/api/logout")
        self.login("002", "任意内容")
        self.assertEqual(self.call("PATCH", f"/api/records/vaccination_records/{record_id}", {"batch_no": "FORGED"})[0], 403)
        self.assertEqual(self.call("DELETE", f"/api/records/vaccination_records/{record_id}")[0], 403)
        self.assertEqual(self.db.get_record("vaccination_records", record_id)["batch_no"], "WEB-CORRECTED")


if __name__ == "__main__":
    unittest.main()
