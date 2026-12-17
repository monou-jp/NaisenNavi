# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""内線ナビ（NaisenNavi）— 院内電話帳・内線表システム"""


def create_app():
    """WSGI アプリを返す。グループウェア等に組み込む場合は
    parent_app.mount('/phonebook/', create_app()) のようにマウントする。"""
    from .web import app, ensure_db
    ensure_db()
    return app
