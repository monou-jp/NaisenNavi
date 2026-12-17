# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""起動時設定（環境変数）。病院ごとの運用設定は DB の Setting で管理する。"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG_DIR = os.path.dirname(os.path.abspath(__file__))

DATA_DIR = os.environ.get("NAISEN_DATA_DIR", os.path.join(BASE_DIR, "data"))
DB_PATH = os.environ.get("NAISEN_DB", os.path.join(DATA_DIR, "naisennavi.db"))
BACKUP_DIR = os.environ.get("NAISEN_BACKUP_DIR", os.path.join(DATA_DIR, "backups"))

# デモモード（公開デモサイト用）。1 でダミーデータ・定期リセット・一部機能の制限が有効。
# 注意: デモモードでは DB の全テーブルを定期的に削除して作り直すため、本番データでは絶対に有効にしないこと。
DEMO_MODE = os.environ.get("NAISEN_DEMO", "0") == "1"
# デモの自動リセット間隔（時間）。0 で無効
DEMO_RESET_HOURS = float(os.environ.get("NAISEN_DEMO_RESET_HOURS", "6"))

# グループウェア等に組み込む場合のURLプレフィックス（例: /phonebook）
BASE_PATH = os.environ.get("NAISEN_BASE_PATH", "").rstrip("/")

# Cookie に Secure 属性を付ける（HTTPS 運用時は 1）
COOKIE_SECURE = os.environ.get("NAISEN_COOKIE_SECURE", "0") == "1"

SESSION_HOURS = int(os.environ.get("NAISEN_SESSION_HOURS", "12"))

# リバースプロキシのIPアドレス（CIDR、カンマ区切り）。ここから来た接続に限り X-Forwarded-For を信用する。
# 空なら X-Forwarded-For は無視し、接続元アドレス（REMOTE_ADDR）だけを使う。
TRUSTED_PROXIES = [x.strip() for x in os.environ.get("NAISEN_TRUSTED_PROXIES", "").split(",") if x.strip()]

# AGPL 第13条: ネットワーク越しの利用者にソースコードの入手先を示す。
# 改変版を運用する場合は、改変後のソースコードの公開先に変更すること。
SOURCE_URL = os.environ.get("NAISEN_SOURCE_URL", "https://github.com/monou-jp/NaisenNavi")

APP_NAME = "内線ナビ"
APP_NAME_EN = "NaisenNavi"
VERSION = "1.0.0"
