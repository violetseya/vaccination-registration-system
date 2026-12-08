"""从实际 SQLite 结构校验并生成中文 ER 图。"""
from __future__ import annotations

import sqlite3
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / "vaccination_registration.sqlite"
OUTPUT = ROOT / "ER图.svg"
LABELS = {
    "接种人": [("recipient_id", "接种人编号"), ("full_name", "姓名"), ("document_type", "证件类型"), ("document_no", "证件号码"), ("birth_date", "出生日期"), ("gender", "性别"), ("contact_phone", "联系电话")],
    "疫苗": [("vaccine_id", "疫苗编号"), ("vaccine_name", "疫苗名称"), ("manufacturer", "生产企业"), ("vaccine_type", "疫苗类型"), ("approval_no", "批准文号"), ("standard_doses", "标准剂次数"), ("status", "状态")],
    "接种点": [("site_id", "接种点编号"), ("site_name", "接种点名称"), ("district", "所属区县"), ("address", "详细地址"), ("contact_phone", "联系电话"), ("status", "状态")],
    "工作人员": [("staff_id", "工作人员编号"), ("username", "登录账号"), ("full_name", "姓名"), ("role", "角色"), ("password_hash", "密码摘要"), ("status", "状态")],
    "接种记录": [("record_id", "记录编号"), ("recipient_id", "接种人编号"), ("vaccine_id", "疫苗编号"), ("site_id", "接种点编号"), ("dose_no", "第几剂"), ("batch_no", "疫苗批号"), ("vaccinated_at", "接种时间"), ("vaccinator_id", "接种人员编号")],
}
RELATIONS = [
    ("recipient_id", "接种人", "recipient_id", "接受接种"),
    ("vaccine_id", "疫苗", "vaccine_id", "用于接种"),
    ("site_id", "接种点", "site_id", "实施地点"),
    ("vaccinator_id", "工作人员", "staff_id", "接种员确认"),
]


def check_database(conn: sqlite3.Connection) -> dict[str, list[sqlite3.Row]]:
    conn.row_factory = sqlite3.Row
    names = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    if names != set(LABELS):
        raise ValueError(f"数据表不一致：实际={sorted(names)}，预期={sorted(LABELS)}")
    result = {}
    for table, fields in LABELS.items():
        rows = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
        if [row["name"] for row in rows] != [field[0] for field in fields] or not 5 <= len(rows) <= 8:
            raise ValueError(f"{table} 字段与 ER 图不一致")
        if [row["name"] for row in rows if row["pk"]] != [fields[0][0]]:
            raise ValueError(f"{table} 主键不一致")
        actual_fk = {(row["from"], row["table"], row["to"]) for row in conn.execute(f'PRAGMA foreign_key_list("{table}")')}
        expected_fk = {(source, parent, target) for source, parent, target, _ in RELATIONS}
        if actual_fk != (expected_fk if table == "接种记录" else set()):
            raise ValueError(f"{table} 外键与 ER 图不一致：{actual_fk}")
        if table == "接种记录" and any(not row["notnull"] for row in rows if row["name"] in {item[0] for item in RELATIONS}):
            raise ValueError("接种记录外键应全部为 NOT NULL")
        result[table] = rows
    return result


def make_svg(columns: dict[str, list[sqlite3.Row]]) -> str:
    positions = {"接种人": (50, 145, "#2864B4"), "疫苗": (50, 620, "#188D9A"), "接种点": (1310, 145, "#7A5CB4"), "工作人员": (1310, 620, "#547181"), "接种记录": (680, 365, "#D27032")}
    font = "Microsoft YaHei, Noto Sans CJK SC, sans-serif"
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1850" height="1060" viewBox="0 0 1850 1060" role="img" aria-labelledby="title desc">',
        '<title id="title">疫苗接种登记管理系统 ER 图</title>',
        '<desc id="desc">五张中文数据表，四条一对多联系。</desc>',
        '<rect width="1850" height="1060" fill="#F5F8FC"/>',
        f'<text x="50" y="63" font-size="32" font-weight="700" fill="#17324D" font-family="{font}">疫苗接种登记管理系统 · ER 图</text>',
        f'<text x="50" y="98" font-size="17" fill="#557089" font-family="{font}">5 张数据表 · 1 张业务流水表 · 4 条 1:n 联系 · 与 SQLite 实际建库一致</text>',
    ]
    links = [("接种人", 540, 320, 680, 455, 610, 365), ("疫苗", 540, 795, 680, 670, 610, 750), ("接种点", 1310, 320, 1170, 455, 1240, 365), ("工作人员", 1310, 795, 1170, 670, 1240, 750)]
    captions = {parent: label for _, parent, _, label in RELATIONS}
    for parent, x1, y1, x2, y2, lx, ly in links:
        color = positions[parent][2]
        parts.append(f'<path d="M{x1} {y1} L{x2} {y2}" fill="none" stroke="{color}" stroke-width="3.5"/>')
        parts.append(f'<rect x="{lx-55}" y="{ly-31}" width="110" height="58" rx="12" fill="white" stroke="{color}" stroke-width="2"/>')
        parts.append(f'<text x="{lx}" y="{ly-6}" text-anchor="middle" font-size="18" font-weight="700" fill="{color}">1 : n</text>')
        parts.append(f'<text x="{lx}" y="{ly+14}" text-anchor="middle" font-size="12" fill="#52677c" font-family="{font}">{captions[parent]}</text>')
    fk_names = {source for source, _, _, _ in RELATIONS}
    for table, (x, y, color) in positions.items():
        fields = columns[table]
        card_height = 75 + 36 * len(fields) + 18
        parts.extend([
            f'<rect x="{x}" y="{y}" width="490" height="{card_height}" rx="18" fill="white" stroke="#D6E1EA" stroke-width="2"/>',
            f'<path d="M{x+18} {y} H{x+472} Q{x+490} {y} {x+490} {y+18} V{y+63} H{x} V{y+18} Q{x} {y} {x+18} {y}" fill="{color}"/>',
            f'<text x="{x+22}" y="{y+39}" font-size="23" font-weight="700" fill="white" font-family="{font}">{table}</text>',
            f'<text x="{x+470}" y="{y+39}" text-anchor="end" font-size="13" fill="white" font-family="{font}">{"业务流水表" if table == "接种记录" else "实体表"}</text>',
        ])
        labels = dict(LABELS[table])
        for i, col in enumerate(fields):
            name, row_y = col["name"], y + 76 + i * 36
            if i % 2 == 0:
                parts.append(f'<rect x="{x+12}" y="{row_y}" width="466" height="34" rx="5" fill="#F2F7FB"/>')
            badge = "PK" if col["pk"] else "FK" if table == "接种记录" and name in fk_names else ""
            if badge:
                parts.append(f'<text x="{x+22}" y="{row_y+24}" font-size="13" font-weight="700" fill="{color}">{badge}</text>')
            parts.append(f'<text x="{x+56}" y="{row_y+24}" font-size="15" fill="#253A50" font-family="Consolas, Arial, sans-serif">{escape(name)}</text>')
            parts.append(f'<text x="{x+310}" y="{row_y+24}" font-size="15" fill="#435E78" font-family="{font}">{labels[name]}</text>')
            parts.append(f'<text x="{x+474}" y="{row_y+24}" text-anchor="end" font-size="12" fill="#6F8296">{escape(col["type"])}</text>')
    parts.append(f'<text x="50" y="1022" font-size="16" fill="#526B83" font-family="{font}">每条接种记录必须关联 1 位接种人、1 种疫苗、1 个接种点和 1 位工作人员（接种员）；每个父实体可对应 0～多条记录。</text>')
    parts.append('</svg>')
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    with sqlite3.connect(DB) as connection:
        structure = check_database(connection)
    OUTPUT.write_text(make_svg(structure), encoding="utf-8")
    print(f"已核对 {len(structure)} 张中文表、{sum(map(len, structure.values()))} 个字段、{len(RELATIONS)} 个外键；已生成 {OUTPUT}")
