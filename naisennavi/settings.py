# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""病院ごとの運用設定（DB の Setting テーブル）"""
import json

from .models import Setting

DEFAULTS = {
    "setup_done": "0",
    "hospital_name": "サンプル病院",
    "hospital_short": "",
    # ログインなし閲覧（院内端末向け）。許可するネットワークを CIDR で指定
    "guest_access": "0",
    "guest_networks": "127.0.0.1/32,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16",
    # iframe 埋め込みを許可する親サイト（例: https://groupware.example.local）。空なら同一オリジンのみ
    "embed_origins": "",
    # 部署更新担当の変更を承認制にする
    "editor_needs_approval": "1",
    # 時間帯（夜間・休日表示の切替）
    "weekday_start": "08:30",
    "weekday_end": "17:15",
    "saturday_mode": "closed",   # closed / half / open
    "saturday_end": "12:30",
    # 当直表の日付切替時刻（この時刻までは前日の当番を表示）
    "duty_switch_time": "08:30",
    # 番号を tel: リンクにする（院内スマホからタップ発信）
    "tel_links": "1",
    "tel_prefix_external": "",   # 外線発信の頭番号（例: 0）。外線系の種別にだけ付く
    "kind_labels": "",           # 種別の表示名の上書き（JSON）
    "external_kinds": '["direct","fax","rep","mobile"]',
    # セキュリティ
    "login_max_fail": "5",
    "login_lock_minutes": "15",
    # バックアップ
    "auto_backup_daily": "1",
    "backup_keep": "14",
    # 外部公開用一覧
    "public_title": "電話番号のご案内",
    "public_note": "受付時間：平日 8:30〜17:15（土日祝・年末年始を除く）",
    # 印刷フッター（共通）
    "print_footer": "番号の変更は総務課（内線 ****）まで",
    # 内部状態
    "last_apply_date": "",
    "last_backup_date": "",
    "last_demo_reset": "",
}

DEFAULT_KINDS = {
    "ext": "内線",
    "phs": "PHS",
    "smart": "院内スマホ",
    "direct": "直通",
    "fax": "FAX",
    "rep": "代表",
    "mobile": "業務携帯",
    "other": "その他",
}

VISIBILITY = {
    "public": "外部案内可",
    "internal": "院内",
    "restricted": "限定",
}
VIS_RANK = {"public": 0, "internal": 1, "restricted": 2}

ROLES = {
    "viewer": "職員（閲覧）",
    "operator": "交換・受付（限定番号も閲覧）",
    "editor": "部署更新担当",
    "admin": "管理者（総務・情報システム）",
}

_cache = {}


def clear_cache():
    _cache.clear()


def get(key):
    if key in _cache:
        return _cache[key]
    row = Setting.get_or_none(Setting.key == key)
    val = row.value if row else DEFAULTS.get(key, "")
    _cache[key] = val
    return val


def get_bool(key):
    return get(key) == "1"


def get_int(key, default=0):
    try:
        return int(get(key))
    except ValueError:
        return default


def set(key, value):  # noqa: A001
    Setting.insert(key=key, value=str(value)).on_conflict_replace().execute()
    _cache[key] = str(value)


def kind_labels():
    labels = dict(DEFAULT_KINDS)
    raw = get("kind_labels")
    if raw:
        try:
            labels.update({k: v for k, v in json.loads(raw).items() if k in labels and v})
        except ValueError:
            pass
    return labels


def external_kinds():
    try:
        return json.loads(get("external_kinds"))
    except ValueError:
        return ["direct", "fax", "rep", "mobile"]
