"""本地网页后台：向看板提供 JSON API，并安全地提供静态页面。"""

from __future__ import annotations

import argparse
import json
import logging
import os
import secrets
import subprocess
import sys
import time
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlsplit

from backend import DEFAULT_DB, PK_LABELS, TABLES, DataError, Database, table_spec


ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "dashboard"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


def open_database_file(path: Path) -> str:
    """用系统默认程序打开当前 SQLite 文件；没有关联程序时定位其文件夹。"""
    if sys.platform == "win32":
        try:
            os.startfile(str(path))
            return "opened"
        except OSError:
            os.startfile(str(path.parent))
            return "folder"
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen([opener, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return "opened"


class SessionStore:
    def __init__(self) -> None:
        self._items: dict[str, tuple[int, float]] = {}
        self._lock = Lock()

    def create(self, staff_id: int) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._items[token] = (staff_id, time.time() + 8 * 60 * 60)
        return token

    def get(self, token: str) -> int | None:
        with self._lock:
            item = self._items.get(token)
            if not item:
                return None
            if item[1] <= time.time():
                self._items.pop(token, None)
                return None
            return item[0]

    def delete(self, token: str) -> None:
        with self._lock:
            self._items.pop(token, None)


class DashboardHandler(BaseHTTPRequestHandler):
    database = Database()
    sessions = SessionStore()
    server_version = "VaccinationDashboard/1.0"

    def log_message(self, format: str, *args: object) -> None:
        # 常规访问不刷屏；异常由 logging.exception 单独记录。
        return

    def _send(self, status: int, body: bytes, content_type: str,
              extra_headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict, extra_headers: dict[str, str] | None = None) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8", extra_headers)

    def _session_token(self) -> str:
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except Exception:
            return ""
        return cookie["vax_session"].value if "vax_session" in cookie else ""

    def _current_user(self) -> dict | None:
        staff_id = self.sessions.get(self._session_token())
        return self.database.staff_identity(staff_id) if staff_id else None

    @staticmethod
    def _can_change(user: dict, table: str, method: str) -> bool:
        if method == "GET":
            return table != "staff" or user["role"] == "管理员"
        if table == "staff":
            return user["role"] == "管理员"
        if table == "vaccination_records":
            return user["role"] == "接种员"
        if table == "recipients":
            return user["role"] in ("管理员", "接种员")
        return user["role"] == "管理员"

    def _same_origin(self) -> bool:
        port = self.server.server_port
        host = self.headers.get("Host", "")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin == f"http://{host}"

    def _body(self) -> dict:
        if not self.headers.get("Content-Type", "").lower().startswith("application/json"):
            raise ValueError("请求必须使用 application/json")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("请求长度无效") from exc
        if length < 1 or length > 100_000:
            raise ValueError("请求内容不能为空或超过 100 KB")
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("JSON 格式无效") from exc
        if not isinstance(data, dict):
            raise ValueError("请求内容必须是 JSON 对象")
        return data

    @staticmethod
    def _metadata() -> list[dict]:
        return [
            {
                "name": spec.name,
                "label": spec.label,
                "pk": spec.pk,
                "pk_label": PK_LABELS[spec.pk],
                "fields": [asdict(field) for field in spec.fields],
            }
            for spec in TABLES.values()
        ]

    def _lookups(self) -> dict:
        return {
            "vaccines": [
                {"id": row["vaccine_id"], "label": row["vaccine_name"]}
                for row in self.database.list_records("vaccines")
            ],
            "vaccination_sites": [
                {"id": row["site_id"], "label": row["site_name"]}
                for row in self.database.list_records("vaccination_sites")
            ],
        }

    def _dispatch(self, method: str) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path
        if path in STATIC_FILES and method == "GET":
            filename, content_type = STATIC_FILES[path]
            self._send(200, (STATIC / filename).read_bytes(), content_type)
            return
        if path == "/favicon.ico" and method == "GET":
            self._send(204, b"", "image/x-icon")
            return
        if path == "/api/health" and method == "GET":
            try:
                self.database.check_connection()
            except DataError as exc:
                self._json(503, {"status": "unavailable", "error": str(exc)})
                return
            self._json(200, {"status": "ok", "database": "SQLite"})
            return
        if path == "/api/login" and method == "POST":
            body = self._body()
            user = self.database.authenticate(body.get("username", ""), body.get("password", ""))
            if user is None:
                self._json(401, {"error": "账号不存在或已停用"})
                return
            token = self.sessions.create(user["staff_id"])
            self._json(200, {"user": user}, {
                "Set-Cookie": f"vax_session={token}; HttpOnly; SameSite=Strict; Path=/",
            })
            return
        if path == "/api/logout" and method == "POST":
            self.sessions.delete(self._session_token())
            self._json(200, {"logged_out": True}, {
                "Set-Cookie": "vax_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0",
            })
            return
        user = self._current_user()
        if user is None:
            self._json(401, {"error": "请先登录工作人员账号"})
            return
        if path == "/api/me" and method == "GET":
            self._json(200, {"user": user})
            return
        if path == "/api/database/open" and method == "POST":
            self.database.check_connection()
            result = open_database_file(self.database.path)
            self._json(200, {"result": result, "filename": self.database.path.name})
            return
        if path == "/api/meta" and method == "GET":
            self._json(200, {"tables": self._metadata()})
            return
        if path == "/api/lookups" and method == "GET":
            self._json(200, {"lookups": self._lookups()})
            return
        if path == "/api/recipients/search" and method == "GET":
            keyword = parse_qs(parsed.query).get("q", [""])[0]
            self._json(200, self.database.search_recipients(keyword))
            return
        if path in ("/api/vaccines/search", "/api/vaccination_sites/search") and method == "GET":
            table = path.split("/")[2]
            keyword = parse_qs(parsed.query).get("q", [""])[0]
            self._json(200, self.database.search_candidates(table, keyword, active_only=True))
            return
        if path == "/api/vaccination_records/dose" and method == "GET":
            query = parse_qs(parsed.query)
            self._json(200, self.database.dose_info(
                query.get("recipient_id", [""])[0],
                query.get("vaccine_id", [""])[0],
                query.get("record_id", [None])[0],
            ))
            return
        if path == "/api/suggestions/batches" and method == "GET":
            query = parse_qs(parsed.query)
            self._json(200, self.database.suggest_record_values(
                "batch_no", query.get("vaccine_id", [""])[0], query.get("q", [""])[0],
            ))
            return
        if path == "/api/overview" and method == "GET":
            self._json(200, self.database.dashboard_overview())
            return
        if path == "/api/stats/vaccines" and method == "GET":
            self._json(200, {"rows": self.database.statistics_by_vaccine()})
            return

        parts = path.strip("/").split("/")
        if len(parts) not in (3, 4) or parts[:2] != ["api", "records"]:
            self._json(404, {"error": "页面或接口不存在"})
            return
        table = parts[2]
        table_spec(table)
        if not self._can_change(user, table, method):
            self._json(403, {"error": "当前账号没有执行此操作的权限"})
            return
        if len(parts) == 3:
            if method == "GET":
                query = parse_qs(parsed.query, keep_blank_values=True)
                if "page" in query or "q" in query or "page_size" in query:
                    self._json(200, self.database.list_records_page(
                        table, query.get("q", [""])[0],
                        query.get("page", ["1"])[0], query.get("page_size", ["9"])[0],
                    ))
                else:
                    rows = (
                        self.database.list_vaccination_records_detailed()
                        if table == "vaccination_records"
                        else self.database.list_records(table)
                    )
                    self._json(200, {"records": rows})
                return
            if method == "POST":
                new_id = self.database.add_record(
                    table, self._body(), actor_staff_id=user["staff_id"]
                )
                row = self.database.get_vaccination_record_detailed(new_id) if table == "vaccination_records" else self.database.get_record(table, new_id)
                self._json(201, {"record": row})
                return
        else:
            record_id = parts[3]
            if table == "vaccination_records" and method in ("PATCH", "DELETE"):
                existing = self.database.get_record(table, record_id)
                if existing and existing["vaccinator_id"] != user["staff_id"]:
                    self._json(403, {"error": "只能修改或删除本人确认的接种记录"})
                    return
            if method == "GET":
                row = self.database.get_vaccination_record_detailed(record_id) if table == "vaccination_records" else self.database.get_record(table, record_id)
                self._json(200, {"record": row}) if row else self._json(404, {"error": "未找到对应记录"})
                return
            if method == "PATCH":
                changed = self.database.update_record(table, record_id, self._body())
                row = self.database.get_vaccination_record_detailed(record_id) if table == "vaccination_records" else self.database.get_record(table, record_id)
                self._json(200, {"record": row}) if changed else self._json(404, {"error": "未找到对应记录"})
                return
            if method == "DELETE":
                deleted = self.database.delete_record(table, record_id)
                self._json(200, {"deleted": True}) if deleted else self._json(404, {"error": "未找到对应记录"})
                return
        self._json(405, {"error": "此接口不支持该操作"})

    def _handle(self, method: str) -> None:
        try:
            if method in ("POST", "PATCH", "DELETE") and not self._same_origin():
                self._json(403, {"error": "仅允许从本地看板提交修改"})
                return
            self._dispatch(method)
        except DataError as exc:
            message = str(exc)
            status = 409 if message.startswith(("外键约束失败", "数据重复")) else 400
            self._json(status, {"error": message})
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
        except FileNotFoundError:
            self._json(404, {"error": "页面文件不存在"})
        except Exception:
            logging.exception("看板请求失败")
            self._json(500, {"error": "后台处理失败，请查看服务窗口中的错误信息"})

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def do_PATCH(self) -> None:
        self._handle("PATCH")

    def do_DELETE(self) -> None:
        self._handle("DELETE")


def make_handler(database: Database) -> type[DashboardHandler]:
    class BoundHandler(DashboardHandler):
        pass

    BoundHandler.database = database
    BoundHandler.sessions = SessionStore()
    return BoundHandler


def main() -> None:
    parser = argparse.ArgumentParser(description="启动疫苗接种登记管理看板")
    parser.add_argument("--port", type=int, default=0, help="本地端口，默认自动选择空闲端口")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="SQLite 数据库文件，默认使用本目录数据库")
    parser.add_argument("--no-browser", action="store_true", help="启动时不自动打开浏览器")
    options = parser.parse_args()
    if not options.db.exists():
        if options.db.resolve() != DEFAULT_DB.resolve():
            parser.error(f"指定的 SQLite 数据库不存在：{options.db}")
        from initialize_demo_db import initialize_demo_db
        initialize_demo_db(options.db)
        print(f"已从模拟数据创建 SQLite 数据库：{options.db}", flush=True)
    elif options.db.resolve() == DEFAULT_DB.resolve():
        from migrate_demo_accounts import migrate_demo_accounts
        backup = migrate_demo_accounts(options.db)
        if backup:
            print(f"已升级为编号演示账号，旧数据库备份：{backup}", flush=True)
        from migrate_staff_roles import migrate_staff_roles
        backup = migrate_staff_roles(options.db)
        if backup:
            print(f"已将登记员并入管理员，旧数据库备份：{backup}", flush=True)
        from migrate_chinese_columns import migrate_chinese_columns
        backup = migrate_chinese_columns(options.db)
        if backup:
            print(f"已升级为中文数据库字段，旧数据库备份：{backup}", flush=True)
    server = ThreadingHTTPServer(("127.0.0.1", options.port), make_handler(Database(options.db)))
    server.daemon_threads = True
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"疫苗接种登记看板已启动：{url}", flush=True)
    print(f"当前 SQLite 数据库：{options.db.resolve()}", flush=True)
    print("关闭此窗口或按 Ctrl+C 可停止服务。", flush=True)
    if not options.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n看板服务已停止。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
