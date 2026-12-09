"""生成可解压运行的离线包，排除本机备份和临时文件。"""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from build_pages_demo import main as build_pages_demo
from initialize_demo_db import initialize_demo_db

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "release" / "vaccination-registration-system-offline.zip"
FILES = [
    ".gitignore", "README.md", "start_system.bat", "main.py", "web_server.py",
    "backend.py", "initialize_demo_db.py", "schema.sql", "seed_test_data.sql",
    "ER图.md", "ER图.svg", "generate_er.py", "verify_db.py",
    "migrate_demo_accounts.py", "migrate_staff_roles.py", "migrate_chinese_columns.py",
    "build_pages_demo.py", "build_release.py",
    "test_system.py", "test_web.py", "test_frontend.cjs", "test_pages_demo.cjs",
    "dashboard/index.html", "dashboard/app.js", "dashboard/style.css",
    "docs/.nojekyll", "docs/index.html", "docs/style.css", "docs/app.js", "docs/demo_api.js", "docs/demo_data.json", "docs/ER图.svg",
]


def main() -> None:
    if any(Path(name).suffix.lower() in {".sqlite", ".sqlite3", ".db"} for name in FILES):
        raise SystemExit("离线更新包不能包含数据库文件，以免覆盖已录入的数据")
    OUTPUT.parent.mkdir(exist_ok=True)
    snapshot = OUTPUT.parent / "publish_snapshot.sqlite"
    if snapshot.exists():
        raise SystemExit(f"发布快照已存在，请先检查：{snapshot}")
    try:
        initialize_demo_db(snapshot)
        build_pages_demo(snapshot)
        missing = [name for name in FILES if not (ROOT / name).is_file()]
        if missing:
            raise SystemExit(f"离线包缺少文件：{missing}")
        with ZipFile(OUTPUT, "w", ZIP_DEFLATED, compresslevel=9) as archive:
            for name in FILES:
                archive.write(ROOT / name, f"vaccination-registration-system/{name}")
    finally:
        snapshot.unlink(missing_ok=True)
    with ZipFile(OUTPUT) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError(f"压缩包校验失败：{bad}")
    print(f"离线包已生成：{OUTPUT}（{OUTPUT.stat().st_size} 字节，{len(FILES)} 个文件）")


if __name__ == "__main__":
    main()
