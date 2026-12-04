"""Migrate C:\\Users\\Administrator\\Desktop\\三级教育\\data into data/edu/ safely (read-only on source)."""
import argparse
import hashlib
import os
import shutil
import sqlite3
from pathlib import Path
from cryptography.fernet import Fernet


DEFAULT_SRC = Path(r"C:\Users\Administrator\Desktop\三级教育\data")
DEFAULT_DST = Path(__file__).resolve().parent.parent / "data" / "edu"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def migrate(src: Path, dst: Path, force: bool = False) -> None:
    if not (src / "zhuan.db").is_file():
        raise FileNotFoundError(f"Source DB missing: {src / 'zhuan.db'}")
    if not (src / "encryption.key").is_file():
        raise FileNotFoundError(f"Source key missing: {src / 'encryption.key'}")

    dst.mkdir(parents=True, exist_ok=True)
    (dst / "files").mkdir(parents=True, exist_ok=True)
    (dst / "temp").mkdir(parents=True, exist_ok=True)

    dst_db = dst / "edu.db"
    if dst_db.exists() and not force:
        raise FileExistsError(f"Target DB already exists: {dst_db} (pass --force to replace)")

    # 1. Online SQLite backup (WAL-safe, read-only against source)
    tmp_db = dst / "edu.db.migrating"
    tmp_db.unlink(missing_ok=True)
    src_uri = src / "zhuan.db"
    src_conn = sqlite3.connect(f"file:{src_uri.as_posix()}?mode=ro", uri=True)
    try:
        dst_conn = sqlite3.connect(tmp_db)
        try:
            src_conn.backup(dst_conn)
            dst_conn.execute("DELETE FROM auth_sessions")
            dst_conn.commit()
        finally:
            dst_conn.close()
    finally:
        src_conn.close()
    os.replace(tmp_db, dst_db)

    # 2. Copy encryption.key and migration-report.json with SHA-256 verification
    for src_name, dst_name in [("encryption.key", "encryption.key"), ("migration-report.json", "migration-report.json")]:
        src_file = src / src_name
        if src_file.is_file():
            dst_file = dst / dst_name
            shutil.copy2(src_file, dst_file)
            assert sha256_file(src_file) == sha256_file(dst_file), f"SHA256 mismatch on {dst_name}"

    # 3. Copy files/ directory with per-file SHA-256 verification
    src_files = src / "files"
    dst_files = dst / "files"
    copied = 0
    if src_files.is_dir():
        for item in sorted(src_files.iterdir()):
            if item.is_file():
                target = dst_files / item.name
                shutil.copy2(item, target)
                assert sha256_file(item) == sha256_file(target), f"SHA256 mismatch on {item.name}"
                copied += 1

    # 4. Verify row counts + Fernet decryption in destination DB
    key = (dst / "encryption.key").read_bytes().strip()
    fernet = Fernet(key)
    check_conn = sqlite3.connect(dst_db)
    try:
        counts = {}
        for table in ("people", "enrollments", "questions", "legacy_exams", "assets", "certificates", "education", "attempts", "signatures", "archives", "training_events", "courses"):
            counts[table] = check_conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        rows = check_conn.execute("SELECT id, name, id_encrypted FROM people").fetchall()
        for pid, pname, enc in rows:
            dec = fernet.decrypt(enc.encode()).decode()
            if len(dec) < 6:
                raise RuntimeError(f"Unexpected decrypted ID length for person {pid} ({pname})")
        integrity = check_conn.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        check_conn.close()

    print(f"Migrated DB to {dst_db} (integrity={integrity})")
    print(f"Verified {copied} files with SHA-256")
    print("Row counts:", counts)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", type=Path, default=DEFAULT_SRC)
    parser.add_argument("--dst", type=Path, default=DEFAULT_DST)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    migrate(args.src, args.dst, force=args.force)


if __name__ == "__main__":
    main()
