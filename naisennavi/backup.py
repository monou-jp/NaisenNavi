# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""バックアップと復元（SQLite オンラインバックアップAPIを使用）"""
import datetime
import glob
import os
import sqlite3

from . import config, settings
from .models import db

REQUIRED_TABLES = {"department", "person", "phonenumber", "user", "changeset"}


def backup_now(label="manual", dest_dir=None):
    dest_dir = dest_dir or config.BACKUP_DIR
    os.makedirs(dest_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(dest_dir, f"naisennavi-{stamp}-{label}.db")
    src = sqlite3.connect(config.DB_PATH)
    dst = sqlite3.connect(path)
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    prune()
    return path


def list_backups():
    files = sorted(glob.glob(os.path.join(config.BACKUP_DIR, "naisennavi-*.db")), reverse=True)
    out = []
    for f in files:
        st = os.stat(f)
        out.append({"name": os.path.basename(f), "path": f, "size": st.st_size,
                    "mtime": datetime.datetime.fromtimestamp(st.st_mtime).replace(microsecond=0)})
    return out


def prune():
    keep = max(settings.get_int("backup_keep", 14), 1)
    autos = [b for b in list_backups() if b["name"].endswith("-auto.db")]
    for b in autos[keep:]:
        try:
            os.remove(b["path"])
        except OSError:
            pass


def validate(path):
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        ok = con.execute("pragma integrity_check").fetchone()[0]
        con.close()
    except sqlite3.DatabaseError as e:
        return f"SQLiteデータベースとして読み込めません: {e}"
    if not REQUIRED_TABLES <= tables:
        return "内線ナビのバックアップファイルではありません"
    if ok != "ok":
        return f"整合性チェックに失敗しました: {ok}"
    return None


def restore(path):
    """path のDBで現在のDBを置き換える（事前に現状を pre-restore として退避）"""
    err = validate(path)
    if err:
        return err
    backup_now("pre-restore")
    if not db.is_closed():
        db.close()
    src = sqlite3.connect(path)
    dst = sqlite3.connect(config.DB_PATH)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    settings.clear_cache()
    return None


def auto_backup_if_due():
    if not settings.get_bool("auto_backup_daily"):
        return
    t = datetime.date.today().isoformat()
    if settings.get("last_backup_date") == t:
        return
    settings.set("last_backup_date", t)
    try:
        backup_now("auto")
    except Exception:  # noqa: BLE001  バックアップ失敗で画面を止めない
        settings.set("last_backup_date", "")
