#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""内線ナビ 管理コマンド

  python manage.py run [--host 0.0.0.0] [--port 8088]   サーバー起動
  python manage.py run --demo                            デモデータで試す（data/demo.db を使用）
  python manage.py init                                  DB作成（初期設定は画面の /setup で）
  python manage.py create-admin USERNAME                 管理者ユーザーを追加（パスワードは対話入力）
  python manage.py demo-reset [--yes]                    デモデータで初期化（既存データは消えます）
  python manage.py apply-due                             適用日が来た予定変更を適用（cron/タスクスケジューラ用）
  python manage.py backup [--dir PATH]                   バックアップ作成
  python manage.py restore FILE                          バックアップから復元
  python manage.py import-csv FILE [--date YYYY-MM-DD]   電話帳CSVを取込（未来日なら予定変更として登録）
  python manage.py export-csv FILE                       電話帳CSVを出力
  python manage.py import-duty FILE                      当番表CSVを取込
"""
import argparse
import getpass
import os
import socketserver
import sys
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from naisennavi import config  # noqa: E402
from naisennavi.models import db, init_db  # noqa: E402


class ThreadingWSGIServer(socketserver.ThreadingMixIn, WSGIServer):
    daemon_threads = True


class QuietHandler(WSGIRequestHandler):
    def log_request(self, code="-", size="-"):
        if not self.path.startswith("/static/"):
            super().log_request(code, size)


def open_db():
    init_db(config.DB_PATH)
    db.connect(reuse_if_open=True)


def cmd_run(args):
    if args.demo:
        # お試し用：本番DBとは別のファイルを使い、デモデータを自動投入する
        config.DEMO_MODE = True
        if "NAISEN_DB" not in os.environ:
            config.DB_PATH = os.path.join(config.DATA_DIR, "demo.db")
        print(f"デモモードで起動します（DB: {config.DB_PATH}）。ログイン: admin / demo-admin1")
    from naisennavi import create_app
    app = create_app()
    try:
        import waitress  # type: ignore
        print(f"waitress で起動: http://{args.host}:{args.port}/")
        waitress.serve(app, host=args.host, port=args.port, threads=8)
    except ImportError:
        print(f"内蔵サーバー（マルチスレッド）で起動: http://{args.host}:{args.port}/  （停止: Ctrl+C）")
        httpd = make_server(args.host, args.port, app, server_class=ThreadingWSGIServer,
                            handler_class=QuietHandler)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


def cmd_init(_):
    open_db()
    print(f"DBを作成しました: {config.DB_PATH}\nブラウザで /setup を開いて初期設定してください。")


def cmd_create_admin(args):
    open_db()
    from naisennavi import auth, settings
    from naisennavi.models import User
    from naisennavi.presets import install_defaults
    if User.select().where(User.username == args.username).exists():
        sys.exit(f"ユーザー「{args.username}」は既に存在します")
    pw = getpass.getpass("パスワード: ")
    err = auth.password_problem(pw)
    if err:
        sys.exit(err)
    if pw != getpass.getpass("パスワード（確認）: "):
        sys.exit("パスワードが一致しません")
    User.create(username=args.username, display_name=args.username, role="admin",
                password_hash=auth.hash_password(pw))
    install_defaults()
    settings.set("setup_done", "1")
    print("管理者を作成しました")


def cmd_demo_reset(args):
    if not args.yes:
        print(f"対象DB: {config.DB_PATH}")
        ans = input("すべてのデータを削除してデモデータで置き換えます。よろしければ yes と入力: ")
        if ans.strip().lower() != "yes":
            sys.exit("中止しました")
    open_db()
    from naisennavi import demo
    demo.reset()
    print("デモデータを投入しました。ログイン: admin / demo-admin1 ほか（README参照）")


def cmd_apply_due(_):
    open_db()
    from naisennavi import engine
    n = engine.apply_due(force=True)
    print(f"{n} 件の予定変更を適用しました")


def cmd_backup(args):
    open_db()
    from naisennavi import backup
    print(backup.backup_now("cli", dest_dir=args.dir))


def cmd_restore(args):
    open_db()
    from naisennavi import backup
    err = backup.restore(args.file)
    sys.exit(err) if err else print("復元しました（復元前のDBは pre-restore として退避済み）")


def cmd_import_csv(args):
    open_db()
    from naisennavi import csvio, engine
    from naisennavi.util import parse_date, today
    with open(args.file, "rb") as fp:
        raw = fp.read()
    ops, warnings, n = csvio.directory_ops(raw, replace_numbers=args.replace, replace_people=args.replace_people)
    for w in warnings:
        print("警告:", w)
    eff = parse_date(args.date, today())
    cs = engine.submit(f"CSV一括更新（{os.path.basename(args.file)}）", ops, eff, source="csv")
    print(f"{n}行 / {len(ops)}操作 → 状態: {cs.status}")
    if cs.errors:
        print(cs.errors)


def cmd_export_csv(args):
    open_db()
    from naisennavi import csvio
    with open(args.file, "wb") as fp:
        fp.write(csvio.export_directory())
    print(args.file)


def cmd_import_duty(args):
    open_db()
    from naisennavi.admin import import_duty_csv
    with open(args.file, "rb") as fp:
        n, errors = import_duty_csv(fp.read())
    print(f"{n} 件取り込みました")
    for e in errors:
        print("エラー:", e)


def main():
    p = argparse.ArgumentParser(description="内線ナビ 管理コマンド")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--host", default=os.environ.get("NAISEN_HOST", "localhost"))
    r.add_argument("--port", type=int, default=int(os.environ.get("NAISEN_PORT", "8088")))
    r.add_argument("--demo", action="store_true", help="デモデータで試す（data/demo.db を使用。本番DBには触れません）")
    r.set_defaults(func=cmd_run)
    sub.add_parser("init").set_defaults(func=cmd_init)
    c = sub.add_parser("create-admin")
    c.add_argument("username")
    c.set_defaults(func=cmd_create_admin)
    dr = sub.add_parser("demo-reset")
    dr.add_argument("--yes", action="store_true", help="確認なしで実行")
    dr.set_defaults(func=cmd_demo_reset)
    sub.add_parser("apply-due").set_defaults(func=cmd_apply_due)
    b = sub.add_parser("backup")
    b.add_argument("--dir", default=None)
    b.set_defaults(func=cmd_backup)
    rs = sub.add_parser("restore")
    rs.add_argument("file")
    rs.set_defaults(func=cmd_restore)
    i = sub.add_parser("import-csv")
    i.add_argument("file")
    i.add_argument("--date", default=None)
    i.add_argument("--replace", action="store_true", help="CSVにない番号を無効化")
    i.add_argument("--replace-people", action="store_true", help="CSVにない個人を無効化")
    i.set_defaults(func=cmd_import_csv)
    e = sub.add_parser("export-csv")
    e.add_argument("file")
    e.set_defaults(func=cmd_export_csv)
    d = sub.add_parser("import-duty")
    d.add_argument("file")
    d.set_defaults(func=cmd_import_duty)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
