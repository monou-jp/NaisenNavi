#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
#
# 共有レンタルサーバー（Apache + CGI）用の入口。
#
# 配置例（docs/deployment.md 参照）:
#   ~/naisennavi/                 アプリ一式（manage.py, naisennavi/ など）。公開ディレクトリの外に置く
#   ~/naisennavi/data/            DB・バックアップ（Web から見えないこと）
#   ~/public_html/naisen/index.cgi  このファイル（パーミッション 755、改行コード LF）
#   ~/public_html/naisen/.htaccess  htaccess.sample をコピー
import os
import sys

# アプリ一式を置いた場所（公開ディレクトリの外を推奨）
APP_DIR = os.path.expanduser("~/naisennavi")
sys.path.insert(0, APP_DIR)
os.environ.setdefault("NAISEN_DATA_DIR", os.path.join(APP_DIR, "data"))
# 公開URLのパス（.htaccess で index.cgi を隠す場合）
os.environ.setdefault("NAISEN_BASE_PATH", "/naisen")
# HTTPS で公開する場合は 1
os.environ.setdefault("NAISEN_COOKIE_SECURE", "1")

# 公開デモサイトにする場合だけ、次の2行のコメントを外す（DB は定期的に全削除されます）
# os.environ.setdefault("NAISEN_DEMO", "1")
# os.environ.setdefault("NAISEN_DEMO_RESET_HOURS", "6")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import bottle  # noqa: E402
from naisennavi import create_app  # noqa: E402

bottle.run(create_app(), server="cgi")
