"""数据访问层：只在这里连接 SQLite、执行 SQL 和计算统计结果。"""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Iterator, Mapping


DEFAULT_DB = Path(__file__).resolve().parent / "vaccination_registration.sqlite"
DB_TABLES = {
    "recipients": "接种人",
    "vaccines": "疫苗",
    "vaccination_sites": "接种点",
    "staff": "工作人员",
    "vaccination_records": "接种记录",
}
DB_COLUMNS = {
    "recipients": {
        "recipient_id": "接种人ID", "full_name": "姓名", "document_type": "证件类型",
        "document_no": "证件号码", "birth_date": "出生日期", "gender": "性别",
        "contact_phone": "联系电话",
    },
    "vaccines": {
        "vaccine_id": "疫苗ID", "vaccine_name": "疫苗名称", "manufacturer": "生产企业",
        "vaccine_type": "疫苗类型", "approval_no": "批准文号",
        "standard_doses": "标准剂次", "status": "状态",
    },
    "vaccination_sites": {
        "site_id": "接种点ID", "site_name": "接种点名称", "district": "所属区县",
        "address": "详细地址", "contact_phone": "联系电话", "status": "状态",
    },
    "staff": {
        "staff_id": "工作人员ID", "username": "登录账号", "full_name": "姓名",
        "role": "角色", "status": "状态",
    },
    "vaccination_records": {
        "record_id": "接种记录ID", "recipient_id": "接种人ID", "vaccine_id": "疫苗ID",
        "site_id": "接种点ID", "dose_no": "剂次", "batch_no": "疫苗批号",
        "vaccinated_at": "接种时间", "vaccinator_id": "接种人员ID",
    },
}


def physical(table: str) -> str:
    return f'"{DB_TABLES[table]}"'


def db_column(table: str, field: str, alias: str = "") -> str:
    prefix = f"{alias}." if alias else ""
    return f'{prefix}"{DB_COLUMNS[table][field]}"'


def db_selection(table: str, alias: str = "") -> str:
    return ", ".join(
        f'{db_column(table, field, alias)} AS "{field}"' for field in DB_COLUMNS[table]
    )


def record_joins() -> str:
    return (
        f' FROM "接种记录" AS r '
        f'JOIN "接种人" AS p ON {db_column("recipients", "recipient_id", "p")} = {db_column("vaccination_records", "recipient_id", "r")} '
        f'JOIN "疫苗" AS v ON {db_column("vaccines", "vaccine_id", "v")} = {db_column("vaccination_records", "vaccine_id", "r")} '
        f'JOIN "接种点" AS s ON {db_column("vaccination_sites", "site_id", "s")} = {db_column("vaccination_records", "site_id", "r")} '
        f'JOIN "工作人员" AS w ON {db_column("staff", "staff_id", "w")} = {db_column("vaccination_records", "vaccinator_id", "r")} '
    )


def record_detail_selection() -> str:
    return ", ".join((
        db_selection("vaccination_records", "r"),
        f'{db_column("recipients", "full_name", "p")} AS "recipient_name"',
        f'{db_column("recipients", "document_no", "p")} AS "recipient_document_no"',
        f'{db_column("vaccines", "vaccine_name", "v")} AS "vaccine_name"',
        f'{db_column("vaccination_sites", "site_name", "s")} AS "site_name"',
        f'{db_column("staff", "full_name", "w")} AS "vaccinator_name"',
    ))


class DataError(Exception):
    """可直接显示给操作员的输入或数据库错误。"""


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    kind: str = "text"
    choices: tuple[str, ...] = ()
    default: str | None = None


@dataclass(frozen=True)
class TableSpec:
    name: str
    label: str
    pk: str
    fields: tuple[FieldSpec, ...]
    list_fields: tuple[str, ...]

    def field(self, name: str) -> FieldSpec:
        for item in self.fields:
            if item.name == name:
                return item
        raise DataError(f"{self.label}没有字段 {name}")


TABLES: dict[str, TableSpec] = {
    "recipients": TableSpec(
        "recipients", "接种人", "recipient_id",
        (
            FieldSpec("full_name", "姓名"),
            FieldSpec("document_type", "证件类型", choices=("居民身份证", "护照", "其他证件")),
            FieldSpec("document_no", "证件号码"),
            FieldSpec("birth_date", "出生日期", kind="date"),
            FieldSpec("gender", "性别", choices=("男", "女", "其他", "未说明")),
            FieldSpec("contact_phone", "联系电话"),
        ),
        ("full_name", "document_type", "document_no", "contact_phone"),
    ),
    "vaccines": TableSpec(
        "vaccines", "疫苗", "vaccine_id",
        (
            FieldSpec("vaccine_name", "疫苗名称"),
            FieldSpec("manufacturer", "生产企业"),
            FieldSpec("vaccine_type", "疫苗类型"),
            FieldSpec("approval_no", "批准文号"),
            FieldSpec("standard_doses", "标准剂次数", kind="positive_int"),
            FieldSpec("status", "状态", choices=("启用", "停用"), default="启用"),
        ),
        ("vaccine_name", "manufacturer", "vaccine_type", "status"),
    ),
    "vaccination_sites": TableSpec(
        "vaccination_sites", "接种点", "site_id",
        (
            FieldSpec("site_name", "接种点名称"),
            FieldSpec("district", "所属区县"),
            FieldSpec("address", "详细地址"),
            FieldSpec("contact_phone", "联系电话"),
            FieldSpec("status", "状态", choices=("启用", "停用"), default="启用"),
        ),
        ("site_name", "district", "address", "status"),
    ),
    "staff": TableSpec(
        "staff", "工作人员", "staff_id",
        (
            FieldSpec("username", "登录账号", kind="readonly"),
            FieldSpec("full_name", "姓名"),
            FieldSpec("role", "角色", choices=("管理员", "接种员")),
            FieldSpec("status", "账号状态", choices=("启用", "停用"), default="启用"),
        ),
        ("username", "full_name", "role", "status"),
    ),
    "vaccination_records": TableSpec(
        "vaccination_records", "接种记录", "record_id",
        (
            FieldSpec("recipient_id", "接种人编号", kind="positive_int"),
            FieldSpec("vaccine_id", "疫苗编号", kind="positive_int"),
            FieldSpec("site_id", "接种点编号", kind="positive_int"),
            FieldSpec("dose_no", "第几剂", kind="positive_int"),
            FieldSpec("batch_no", "疫苗批号"),
            FieldSpec("vaccinated_at", "接种时间", kind="datetime"),
            FieldSpec("vaccinator_id", "接种人员编号", kind="positive_int"),
        ),
        ("recipient_id", "vaccine_id", "site_id", "dose_no", "vaccinated_at"),
    ),
}

LOOKUP_SEARCH = {
    "recipients": ("recipient_id", "full_name", ("full_name", "document_no", "contact_phone")),
    "vaccines": ("vaccine_id", "vaccine_name", ("vaccine_name", "manufacturer", "vaccine_type", "approval_no")),
    "vaccination_sites": ("site_id", "site_name", ("site_name", "district", "address", "contact_phone")),
}

PK_LABELS = {
    "recipient_id": "接种人编号",
    "vaccine_id": "疫苗编号",
    "site_id": "接种点编号",
    "record_id": "记录编号",
    "staff_id": "工作人员编号",
}


def table_spec(table: str) -> TableSpec:
    try:
        return TABLES[table]
    except KeyError as exc:
        raise DataError(f"未知数据表：{table}") from exc


def positive_id(value: object, label: str = "编号") -> int:
    raw = str(value).strip()
    if not re.fullmatch(r"[0-9]+", raw) or int(raw) < 1:
        raise DataError(f"{label}必须是正整数")
    return int(raw)


def normalize_value(field: FieldSpec, value: object) -> str | int:
    if value is None:
        raise DataError(f"{field.label}不能为空")
    raw = str(value).strip()
    if field.kind == "positive_int":
        return positive_id(raw, field.label)
    if not raw:
        raise DataError(f"{field.label}不能为空")
    if field.choices and raw not in field.choices:
        raise DataError(f"{field.label}只能填写：{'、'.join(field.choices)}")
    if field.kind == "date":
        try:
            if date.fromisoformat(raw).isoformat() != raw:
                raise ValueError
        except ValueError as exc:
            raise DataError(f"{field.label}格式应为 YYYY-MM-DD，且日期有效") from exc
    if field.kind == "datetime":
        try:
            parsed = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
            if parsed.strftime("%Y-%m-%d %H:%M:%S") != raw:
                raise ValueError
        except ValueError as exc:
            raise DataError(f"{field.label}格式应为 YYYY-MM-DD HH:MM:SS，且时间有效") from exc
    return raw


def _friendly_integrity_error(error: sqlite3.IntegrityError) -> DataError:
    message = str(error)
    if "FOREIGN KEY constraint failed" in message:
        return DataError("外键约束失败：请检查关联编号，或先删除引用此行的接种记录")
    if "UNIQUE constraint failed" in message:
        return DataError("数据重复，违反唯一约束：" + message.split(":", 1)[-1].strip())
    if "NOT NULL constraint failed" in message:
        return DataError("必填字段不能为空：" + message.split(":", 1)[-1].strip())
    if "CHECK constraint failed" in message:
        return DataError("输入不符合数据表约束，请检查填写内容")
    return DataError("数据不符合完整性约束：" + message)


class Database:
    def __init__(self, path: str | Path = DEFAULT_DB):
        self.path = Path(path).resolve()

    def check_connection(self) -> None:
        """验证当前数据库文件仍可读取，并包含系统所需的表。"""
        with self._connection() as connection:
            connection.execute('SELECT 1 FROM "接种人" LIMIT 1').fetchone()

    @contextmanager
    def _connection(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        if not self.path.is_file():
            raise DataError(f"找不到 SQLite 数据库：{self.path}")
        try:
            connection = sqlite3.connect(self.path, timeout=5)
        except sqlite3.Error as exc:
            raise DataError(f"无法打开 SQLite 数据库：{exc}") from exc
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            if write:
                connection.execute("BEGIN IMMEDIATE")
            yield connection
            if write:
                connection.commit()
        except sqlite3.IntegrityError as exc:
            if write:
                connection.rollback()
            raise _friendly_integrity_error(exc) from exc
        except sqlite3.Error as exc:
            if write:
                connection.rollback()
            raise DataError(f"SQLite 操作失败：{exc}") from exc
        except BaseException:
            if write:
                connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _values(spec: TableSpec, payload: Mapping[str, object], *, partial: bool) -> dict[str, str | int]:
        editable = [field for field in spec.fields if field.kind != "readonly"]
        allowed = {field.name for field in editable}
        unexpected = set(payload) - allowed
        if unexpected:
            raise DataError(f"{spec.label}不允许修改字段：{', '.join(sorted(unexpected))}")
        values = {}
        for field in editable:
            if field.name in payload:
                values[field.name] = normalize_value(field, payload[field.name])
            elif not partial:
                if field.default is None:
                    raise DataError(f"缺少必填字段：{field.label}")
                values[field.name] = normalize_value(field, field.default)
        if partial and not values:
            raise DataError("没有需要修改的字段")
        return values

    def add_record(self, table: str, payload: Mapping[str, object],
                   actor_staff_id: int | None = None) -> int:
        spec = table_spec(table)
        if table == "staff":
            values = self._values(spec, payload, partial=False)
            with self._connection(write=True) as conn:
                next_id = conn.execute(
                    'SELECT COALESCE((SELECT seq FROM sqlite_sequence WHERE name = ?), 0) + 1',
                    ("工作人员",),
                ).fetchone()[0]
                result = conn.execute(
                    'INSERT INTO "工作人员" ("工作人员ID", "登录账号", "姓名", "角色", "状态") '
                    'VALUES (?, ?, ?, ?, ?)',
                    (next_id, f"{next_id:03d}", values["full_name"], values["role"], values["status"]),
                )
                return int(result.lastrowid)
        if table == "vaccination_records" and any(key in payload for key in ("vaccinator_id", "vaccinator_name")):
            raise DataError("接种人员身份由当前登录账号确定，不能手动指定")
        supplied_dose = "dose_no" in payload
        raw = ({**payload, "dose_no": payload.get("dose_no", 1),
                "vaccinator_id": positive_id(actor_staff_id, "接种人员编号")}
               if table == "vaccination_records" else payload)
        values = self._values(spec, raw, partial=False)
        columns = [field.name for field in spec.fields]
        placeholders = ", ".join("?" for _ in columns)
        sql = f'INSERT INTO {physical(table)} ({", ".join(db_column(table, column) for column in columns)}) VALUES ({placeholders})'
        with self._connection(write=True) as conn:
            if table == "vaccination_records":
                self._require_vaccinator(conn, values["vaccinator_id"])
                self._require_active(conn, "vaccines", values["vaccine_id"], "疫苗")
                self._require_active(conn, "vaccination_sites", values["site_id"], "接种点")
                expected = self._next_dose(conn, values["recipient_id"], values["vaccine_id"])
                if supplied_dose and values["dose_no"] != expected:
                    raise DataError(f"该接种人接种此疫苗应登记第 {expected} 剂，不能填写第 {values['dose_no']} 剂")
                values["dose_no"] = expected
            result = conn.execute(sql, [values[column] for column in columns])
            return int(result.lastrowid)

    def list_records(self, table: str) -> list[dict]:
        spec = table_spec(table)
        selection = db_selection(table)
        with self._connection() as conn:
            rows = conn.execute(f'SELECT {selection} FROM {physical(table)} ORDER BY {db_column(table, spec.pk)}').fetchall()
        return [dict(row) for row in rows]

    def list_records_page(self, table: str, keyword: str = "", page: object = 1,
                          page_size: object = 9) -> dict:
        """只向管理列表返回当前页，搜索范围与列表中可查询的字段一致。"""
        spec = table_spec(table)
        term = str(keyword).strip()
        if len(term) > 80:
            raise DataError("搜索词不能超过 80 个字符")
        current_page = positive_id(page, "页码")
        size = positive_id(page_size, "每页条数")
        if size > 100:
            raise DataError("每页最多显示 100 条记录")
        if table == "vaccination_records":
            source = record_joins()
            selection = record_detail_selection()
            searchable = [db_column(table, field, "r") for field in (spec.pk, *(item.name for item in spec.fields))]
            searchable += [db_column(t, f, a) for t, f, a in (
                ("recipients", "full_name", "p"), ("recipients", "document_no", "p"),
                ("vaccines", "vaccine_name", "v"), ("vaccination_sites", "site_name", "s"),
                ("staff", "full_name", "w"),
            )]
            ordering = f'{db_column(table, "vaccinated_at", "r")} DESC, {db_column(table, "record_id", "r")} DESC'
        else:
            source = f' FROM {physical(table)} '
            selection = db_selection(table)
            searchable = [db_column(table, field) for field in (spec.pk, *(item.name for item in spec.fields))]
            ordering = f'{db_column(table, spec.pk)} ASC'
        where = ""
        parameters: list[object] = []
        if term:
            where = " WHERE " + " OR ".join(
                f"instr(lower(CAST({field} AS TEXT)), lower(?)) > 0" for field in searchable
            )
            parameters = [term] * len(searchable)
        with self._connection() as conn:
            total = conn.execute("SELECT COUNT(*)" + source + where, parameters).fetchone()[0]
            page_count = max(1, (total + size - 1) // size)
            current_page = min(current_page, page_count)
            rows = conn.execute(
                "SELECT " + selection + source + where +
                " ORDER BY " + ordering + " LIMIT ? OFFSET ?",
                [*parameters, size, (current_page - 1) * size],
            ).fetchall()
        return {
            "records": [dict(row) for row in rows], "total": total,
            "page": current_page, "page_size": size,
        }

    def get_record(self, table: str, record_id: object) -> dict | None:
        spec = table_spec(table)
        key = positive_id(record_id, PK_LABELS[spec.pk])
        selection = db_selection(table)
        with self._connection() as conn:
            row = conn.execute(
                f'SELECT {selection} FROM {physical(table)} WHERE {db_column(table, spec.pk)} = ?', (key,)
            ).fetchone()
        return dict(row) if row else None

    def update_record(self, table: str, record_id: object, changes: Mapping[str, object]) -> bool:
        spec = table_spec(table)
        key = positive_id(record_id, PK_LABELS[spec.pk])
        if table == "vaccination_records" and any(field in changes for field in ("vaccinator_id", "vaccinator_name")):
            raise DataError("接种人员身份不可修改")
        if table == "staff":
            values = self._values(spec, changes, partial=True)
        else:
            values = self._values(spec, changes, partial=True)
        with self._connection(write=True) as conn:
            found = conn.execute(
                f'SELECT {db_selection(table)} FROM {physical(table)} WHERE {db_column(table, spec.pk)} = ?', (key,)
            ).fetchone()
            if not found:
                return False
            if table == "staff" and found["role"] == "管理员" and found["status"] == "启用":
                if values.get("role", found["role"]) != "管理员" or values.get("status", found["status"]) != "启用":
                    self._protect_last_admin(conn)
            if table == "vaccination_records":
                recipient_id = values.get("recipient_id", found["recipient_id"])
                vaccine_id = values.get("vaccine_id", found["vaccine_id"])
                if vaccine_id != found["vaccine_id"]:
                    self._require_active(conn, "vaccines", vaccine_id, "疫苗")
                if "site_id" in values and values["site_id"] != found["site_id"]:
                    self._require_active(conn, "vaccination_sites", values["site_id"], "接种点")
                expected = self._dose_for_record(conn, found, recipient_id, vaccine_id)
                if "dose_no" in values and values["dose_no"] != expected:
                    raise DataError(f"此接种记录的剂次应为第 {expected} 剂，不能改为第 {values['dose_no']} 剂")
                values["dose_no"] = expected
            columns = list(values)
            assignments = ", ".join(f'{db_column(table, column)} = ?' for column in columns)
            conn.execute(
                f'UPDATE {physical(table)} SET {assignments} WHERE {db_column(table, spec.pk)} = ?',
                [values[column] for column in columns] + [key],
            )
            return True

    def delete_record(self, table: str, record_id: object) -> bool:
        spec = table_spec(table)
        key = positive_id(record_id, PK_LABELS[spec.pk])
        with self._connection(write=True) as conn:
            if table == "staff":
                staff = conn.execute('SELECT "角色" AS role, "状态" AS status FROM "工作人员" WHERE "工作人员ID" = ?', (key,)).fetchone()
                if staff and staff["role"] == "管理员" and staff["status"] == "启用":
                    self._protect_last_admin(conn)
            if table == "vaccination_records":
                row = conn.execute(
                    f'SELECT {db_selection("vaccination_records")} FROM "接种记录" WHERE "接种记录ID" = ?', (key,)
                ).fetchone()
                if row is not None:
                    latest = conn.execute(
                        'SELECT MAX("剂次") FROM "接种记录" '
                        'WHERE "接种人ID" = ? AND "疫苗ID" = ?',
                        (row["recipient_id"], row["vaccine_id"]),
                    ).fetchone()[0]
                    if row["dose_no"] != latest:
                        raise DataError("请先删除该接种人此疫苗的后续剂次，再删除这条记录")
            result = conn.execute(
                f'DELETE FROM {physical(table)} WHERE {db_column(table, spec.pk)} = ?', (key,)
            )
            return result.rowcount > 0

    def statistics_by_vaccine(self) -> list[dict]:
        """统计每种疫苗的接种剂次数及接种人数，包含零记录的疫苗。"""
        with self._connection() as conn:
            rows = conn.execute(
                'SELECT v."疫苗ID" AS vaccine_id, v."疫苗名称" AS vaccine_name, '
                'COUNT(r."接种记录ID") AS vaccination_count, '
                'COUNT(DISTINCT r."接种人ID") AS recipient_count '
                'FROM "疫苗" AS v '
                'LEFT JOIN "接种记录" AS r ON r."疫苗ID" = v."疫苗ID" '
                'GROUP BY v."疫苗ID", v."疫苗名称" '
                'ORDER BY vaccination_count DESC, v."疫苗ID" ASC'
            ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _protect_last_admin(conn: sqlite3.Connection) -> None:
        count = conn.execute(
            'SELECT COUNT(*) FROM "工作人员" WHERE "角色" = ? AND "状态" = ?', ("管理员", "启用")
        ).fetchone()[0]
        if count <= 1:
            raise DataError("至少需要保留一个启用的管理员账号")

    @staticmethod
    def _require_vaccinator(conn: sqlite3.Connection, staff_id: int) -> None:
        row = conn.execute(
            'SELECT "角色" AS role, "状态" AS status FROM "工作人员" WHERE "工作人员ID" = ?', (staff_id,)
        ).fetchone()
        if row is None or row["role"] != "接种员" or row["status"] != "启用":
            raise DataError("只有启用的接种员账号可以确认接种记录")

    def authenticate(self, username: str, password: str = "") -> dict | None:
        name = str(username).strip()
        if not name:
            return None
        with self._connection() as conn:
            row = conn.execute(
                f'SELECT {db_selection("staff")} FROM "工作人员" '
                'WHERE "登录账号" = ? AND "状态" = ?', (name, "启用")
            ).fetchone()
        if not row:
            return None
        return {key: row[key] for key in ("staff_id", "username", "full_name", "role", "status")}

    def staff_identity(self, staff_id: int) -> dict | None:
        with self._connection() as conn:
            row = conn.execute(
                f'SELECT {db_selection("staff")} FROM "工作人员" WHERE "工作人员ID" = ?',
                (staff_id,),
            ).fetchone()
        return dict(row) if row and row["status"] == "启用" else None

    @staticmethod
    def _require_active(conn: sqlite3.Connection, table: str, key: int, label: str) -> None:
        pk = TABLES[table].pk
        row = conn.execute(f'SELECT {db_column(table, "status")} AS status FROM {physical(table)} WHERE {db_column(table, pk)} = ?', (key,)).fetchone()
        if row is None:
            raise DataError(f"所选{label}不存在，请重新选择")
        if row["status"] != "启用":
            raise DataError(f"所选{label}已停用，不能用于新接种记录")

    @staticmethod
    def _next_dose(conn: sqlite3.Connection, recipient_id: int, vaccine_id: int) -> int:
        for table, key, label in (("recipients", recipient_id, "接种人"), ("vaccines", vaccine_id, "疫苗")):
            pk = TABLES[table].pk
            if conn.execute(f'SELECT 1 FROM {physical(table)} WHERE {db_column(table, pk)} = ?', (key,)).fetchone() is None:
                raise DataError(f"所选{label}不存在，请重新选择")
        count, maximum = conn.execute(
            'SELECT COUNT(*), COALESCE(MAX("剂次"), 0) FROM "接种记录" '
            'WHERE "接种人ID" = ? AND "疫苗ID" = ?', (recipient_id, vaccine_id),
        ).fetchone()
        if count != maximum:
            raise DataError("该接种人此疫苗的历史剂次不连续，请先核对已有记录")
        return maximum + 1

    def _dose_for_record(self, conn: sqlite3.Connection, current: sqlite3.Row,
                         recipient_id: int, vaccine_id: int) -> int:
        if recipient_id == current["recipient_id"] and vaccine_id == current["vaccine_id"]:
            return current["dose_no"]
        latest = conn.execute(
            'SELECT MAX("剂次") FROM "接种记录" WHERE "接种人ID" = ? AND "疫苗ID" = ?',
            (current["recipient_id"], current["vaccine_id"]),
        ).fetchone()[0]
        if current["dose_no"] != latest:
            raise DataError("这条记录后面还有同一疫苗的剂次，不能更换接种人或疫苗")
        return self._next_dose(conn, recipient_id, vaccine_id)

    def dose_info(self, recipient_id: object, vaccine_id: object,
                  record_id: object | None = None) -> dict:
        recipient = positive_id(recipient_id, "接种人编号")
        vaccine = positive_id(vaccine_id, "疫苗编号")
        with self._connection() as conn:
            vaccine_row = conn.execute(
                'SELECT "标准剂次" AS standard_doses, "状态" AS status FROM "疫苗" WHERE "疫苗ID" = ?', (vaccine,)
            ).fetchone()
            if vaccine_row is None:
                raise DataError("所选疫苗不存在，请重新选择")
            if record_id is None:
                dose_no = self._next_dose(conn, recipient, vaccine)
            else:
                record = conn.execute(
                    f'SELECT {db_selection("vaccination_records")} FROM "接种记录" WHERE "接种记录ID" = ?',
                    (positive_id(record_id, "记录编号"),),
                ).fetchone()
                if record is None:
                    raise DataError("找不到这条接种记录")
                dose_no = self._dose_for_record(conn, record, recipient, vaccine)
            previous = conn.execute(
                'SELECT "接种时间" AS vaccinated_at FROM "接种记录" '
                'WHERE "接种人ID" = ? AND "疫苗ID" = ? AND "剂次" < ? '
                'ORDER BY "剂次" DESC LIMIT 1', (recipient, vaccine, dose_no),
            ).fetchone()
            following = conn.execute(
                'SELECT "接种时间" AS vaccinated_at FROM "接种记录" '
                'WHERE "接种人ID" = ? AND "疫苗ID" = ? AND "剂次" > ? '
                'ORDER BY "剂次" ASC LIMIT 1', (recipient, vaccine, dose_no),
            ).fetchone()
        return {
            "dose_no": dose_no, "previous_doses": dose_no - 1,
            "standard_doses": vaccine_row["standard_doses"],
            "vaccine_status": vaccine_row["status"],
            "previous_vaccinated_at": previous["vaccinated_at"] if previous else None,
            "next_vaccinated_at": following["vaccinated_at"] if following else None,
        }

    def search_candidates(self, table: str, keyword: str, limit: int = 20,
                          active_only: bool = False) -> dict:
        """为三个关联选择框查询少量候选。表名和字段均来自固定白名单。"""
        if table not in LOOKUP_SEARCH:
            raise DataError("不支持搜索此类候选数据")
        pk, label_field, fields = LOOKUP_SEARCH[table]
        term = str(keyword).strip()
        if len(term) > 80:
            raise DataError("搜索词不能超过 80 个字符")
        limit = max(1, min(limit, 50))
        selection = db_selection(table)
        pk_column = db_column(table, pk)
        if not term:
            with self._connection() as conn:
                rows = conn.execute(
                    f'SELECT {selection} FROM {physical(table)} '
                    f'{"WHERE " + db_column(table, "status") + " = ? " if active_only and table != "recipients" else ""}'
                    f'ORDER BY {pk_column} ASC LIMIT ?',
                    (("启用", limit + 1) if active_only and table != "recipients" else (limit + 1,)),
                ).fetchall()
            return {"results": [dict(row) for row in rows[:limit]], "has_more": len(rows) > limit}
        exact_id = int(term) if term.isascii() and term.isdecimal() and len(term) <= 18 else -1
        filters = " OR ".join(f'instr(lower({db_column(table, field)}), lower(?)) > 0' for field in fields)
        active_filter = f'{db_column(table, "status")} = ? AND ' if active_only and table != "recipients" else ""
        active_parameters = ["启用"] if active_filter else []
        with self._connection() as conn:
            rows = conn.execute(
                f'SELECT {selection} FROM {physical(table)} WHERE {active_filter}({filters} OR {pk_column} = ?) '
                f'ORDER BY CASE WHEN {pk_column} = ? THEN 0 '
                f'WHEN lower({db_column(table, label_field)}) = lower(?) THEN 1 '
                f'WHEN instr(lower({db_column(table, label_field)}), lower(?)) = 1 THEN 2 '
                f'ELSE 3 END, {pk_column} DESC LIMIT ?',
                (*active_parameters, *([term] * len(fields)), exact_id,
                 exact_id, term, term, limit + 1),
            ).fetchall()
        return {"results": [dict(row) for row in rows[:limit]], "has_more": len(rows) > limit}

    def search_recipients(self, keyword: str, limit: int = 20) -> dict:
        return self.search_candidates("recipients", keyword, limit)

    def suggest_record_values(self, field: str, related_id: object, keyword: str = "", limit: int = 20) -> dict:
        """按疫苗读取历史批号候选，保留新批号手工录入。"""
        relations = {
            "batch_no": ("vaccine_id", "疫苗编号"),
        }
        if field not in relations:
            raise DataError("不支持查询此字段的历史候选")
        relation, label = relations[field]
        key = positive_id(related_id, label)
        term = str(keyword).strip()
        if len(term) > 80:
            raise DataError("搜索词不能超过 80 个字符")
        limit = max(1, min(limit, 50))
        with self._connection() as conn:
            rows = conn.execute(
                f'SELECT DISTINCT {db_column("vaccination_records", field)} AS value FROM "接种记录" '
                f'WHERE {db_column("vaccination_records", relation)} = ? '
                f'AND instr(lower({db_column("vaccination_records", field)}), lower(?)) > 0 '
                f'ORDER BY value LIMIT ?', (key, term, limit + 1),
            ).fetchall()
        return {"results": [row["value"] for row in rows[:limit]], "has_more": len(rows) > limit}

    def list_vaccination_records_detailed(self) -> list[dict]:
        """供看板列表展示的接种记录，附带三个外键指向的名称。"""
        with self._connection() as conn:
            rows = conn.execute(
                f'SELECT {record_detail_selection()}' + record_joins() +
                'ORDER BY r."接种时间" DESC, r."接种记录ID" DESC'
            ).fetchall()
        return [dict(row) for row in rows]

    def get_vaccination_record_detailed(self, record_id: object) -> dict | None:
        """读取单条接种记录及其关联名称，供详情和编辑表单使用。"""
        key = positive_id(record_id, "记录编号")
        with self._connection() as conn:
            row = conn.execute(
                f'SELECT {record_detail_selection()}' + record_joins() +
                'WHERE r."接种记录ID" = ?',
                (key,),
            ).fetchone()
        return dict(row) if row else None

    def dashboard_overview(self) -> dict:
        """看板首页的四表数量和最近接种情况。"""
        with self._connection() as conn:
            counts = {
                table: conn.execute(f'SELECT count(*) FROM {physical(table)}').fetchone()[0]
                for table in TABLES
            }
            rows = conn.execute(
                'SELECT r."接种记录ID" AS record_id, r."剂次" AS dose_no, '
                'r."接种时间" AS vaccinated_at, p."姓名" AS recipient_name, '
                'v."疫苗名称" AS vaccine_name, s."接种点名称" AS site_name '
                'FROM "接种记录" AS r '
                'JOIN "接种人" AS p ON p."接种人ID" = r."接种人ID" '
                'JOIN "疫苗" AS v ON v."疫苗ID" = r."疫苗ID" '
                'JOIN "接种点" AS s ON s."接种点ID" = r."接种点ID" '
                'ORDER BY r."接种时间" DESC, r."接种记录ID" DESC LIMIT 6'
            ).fetchall()
        return {"counts": counts, "recent_records": [dict(row) for row in rows]}
