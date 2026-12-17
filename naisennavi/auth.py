# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""認証・セッション・権限・監査ログ"""
import datetime
import hashlib
import hmac
import ipaddress
import json
import secrets

from . import config, settings
from .models import ApiToken, AuditLog, Session, User
from .util import now

ITERATIONS = 200_000


# ------------------------------------------------------------------ パスワード
def hash_password(pw):
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt}${dk.hex()}"


def verify_password(pw, stored):
    try:
        algo, it, salt, h = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), int(it))
        return hmac.compare_digest(dk.hex(), h)
    except (ValueError, AttributeError):
        return False


def password_problem(pw):
    if len(pw) < 8:
        return "パスワードは8文字以上にしてください"
    kinds = sum([any(c.isdigit() for c in pw), any(c.isalpha() for c in pw)])
    if kinds < 2:
        return "英字と数字を両方含めてください"
    return None


# ------------------------------------------------------------------ ログイン
def authenticate(username, pw, ip=""):
    """(user, エラーメッセージ)"""
    user = User.get_or_none(User.username == username)
    if user is None or not user.active:
        verify_password(pw, "pbkdf2_sha256$1$x$00")  # タイミング差を減らす
        log(None, "login_failed", f"user:{username}", ip=ip)
        return None, "ユーザー名またはパスワードが違います"
    if user.locked_until and user.locked_until > now():
        log(user, "login_locked", f"user:{username}", ip=ip)
        return None, "ログイン失敗が続いたため一時的にロックされています。しばらくしてから再度お試しください"
    if not verify_password(pw, user.password_hash):
        user.failed_count += 1
        if user.failed_count >= settings.get_int("login_max_fail", 5):
            user.locked_until = now() + datetime.timedelta(minutes=settings.get_int("login_lock_minutes", 15))
            user.failed_count = 0
        user.save()
        log(user, "login_failed", f"user:{username}", ip=ip)
        return None, "ユーザー名またはパスワードが違います"
    user.failed_count = 0
    user.locked_until = None
    user.last_login = now()
    user.save()
    return user, None


def create_session(user, ip=""):
    token = secrets.token_urlsafe(32)
    Session.delete().where(Session.expires_at < now()).execute()
    return Session.create(token=token, user=user, csrf=secrets.token_urlsafe(24), ip=ip,
                          expires_at=now() + datetime.timedelta(hours=config.SESSION_HOURS))


def load_session(token):
    if not token:
        return None
    s = Session.get_or_none(Session.token == token)
    if s is None or s.expires_at < now() or not s.user.active:
        return None
    return s


def revoke_sessions(user, keep=None):
    """ユーザーのセッションを無効化（パスワード変更・無効化時）。keep は残すトークン"""
    q = Session.delete().where(Session.user == user)
    if keep:
        q = Session.delete().where(Session.user == user, Session.token != keep)
    q.execute()


def guest_allowed(ip):
    if not settings.get_bool("guest_access"):
        return False
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for net in settings.get("guest_networks").split(","):
        net = net.strip()
        if not net:
            continue
        try:
            if addr in ipaddress.ip_network(net, strict=False):
                return True
        except ValueError:
            continue
    return False


# ------------------------------------------------------------------ 権限
class Viewer:
    """閲覧者（ログインユーザー／ゲスト／APIトークン）の権限をまとめる"""

    def __init__(self, user=None, guest=False, api_scope=None):
        self.user = user
        self.guest = guest
        self.api_scope = api_scope

    @property
    def role(self):
        if self.user:
            return self.user.role
        return "guest"

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def is_editor(self):
        return self.role in ("editor", "admin")

    @property
    def can_see_devices(self):
        return self.role in ("admin", "operator")

    @property
    def logged_in(self):
        return self.user is not None

    def can_see(self, n):
        """番号（dict または .visibility を持つもの）を表示してよいか"""
        vis = n["visibility"] if isinstance(n, dict) else getattr(n, "visibility", "internal")
        if self.api_scope:
            allowed = {"read_public": 0, "read_internal": 1, "read_all": 2, "duty_write": 1}[self.api_scope]
            return settings.VIS_RANK.get(vis, 1) <= allowed
        if vis == "public":
            return True
        if vis == "internal":
            return self.logged_in or self.guest
        # restricted
        if self.role in ("admin", "operator"):
            return True
        if self.role == "editor" and self.user.department_id:
            dept_id = n.get("department_id") if isinstance(n, dict) else getattr(n, "department_id", None)
            return dept_id is not None and dept_id == self.user.department_id
        return False

    def can_edit_dept(self, dept_id):
        if self.is_admin:
            return True
        return self.role == "editor" and self.user.department_id is not None and \
            dept_id == self.user.department_id


# ------------------------------------------------------------------ APIトークン
def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_api_token(name, scope):
    token = "nn_" + secrets.token_urlsafe(30)
    ApiToken.create(name=name, scope=scope, token_hash=hash_token(token), prefix=token[:8])
    return token


def check_api_token(token):
    if not token:
        return None
    t = ApiToken.get_or_none(ApiToken.token_hash == hash_token(token), ApiToken.active == True)  # noqa: E712
    if t:
        ApiToken.update(last_used_at=now()).where(ApiToken.id == t.id).execute()
    return t


# ------------------------------------------------------------------ 監査ログ
def log(user, action, target="", detail=None, ip=""):
    if isinstance(detail, (dict, list)):
        detail = json.dumps(detail, ensure_ascii=False)
    AuditLog.create(user_id=user.id if user else None,
                    username=user.username if user else "", ip=ip or "",
                    action=action, target=target or "", detail=detail or "")


AUDIT_ACTIONS = {
    "login": "ログイン", "logout": "ログアウト", "login_failed": "ログイン失敗",
    "login_locked": "ロック中ログイン", "view_restricted": "限定番号の閲覧",
    "view_person": "個人詳細の閲覧", "view_devices": "端末台帳の閲覧",
    "change_submit": "変更登録", "change_request": "変更依頼", "change_approve": "変更承認",
    "change_reject": "変更却下", "change_cancel": "予定変更の取消", "change_apply": "予定変更の即時適用",
    "csv_import": "CSV取込", "csv_export": "CSV出力", "print": "印刷・帳票出力",
    "public_export": "外部公開用出力", "user_create": "ユーザー作成", "user_update": "ユーザー更新",
    "password_change": "パスワード変更", "settings_update": "設定変更",
    "backup": "バックアップ", "restore": "復元", "demo_reset": "デモデータ初期化",
    "master_update": "マスタ更新", "duty_import": "当番表取込", "device_update": "端末台帳更新",
    "api_token": "APIトークン操作", "api_access": "API利用", "audit_export": "監査ログ出力",
    "view_history": "過去の内線表閲覧",
}
