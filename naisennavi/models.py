# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""データモデル（Peewee / SQLite）"""
import json

from peewee import (
    BooleanField, CharField, DateField, DateTimeField, ForeignKeyField,
    IntegerField, Model, SqliteDatabase, TextField,
)

from .util import now

db = SqliteDatabase(None)


class BaseModel(Model):
    class Meta:
        database = db


# ---------------------------------------------------------------- 設定
class Setting(BaseModel):
    key = CharField(primary_key=True)
    value = TextField(default="")


# ---------------------------------------------------------------- 電話帳本体
class Department(BaseModel):
    code = CharField(unique=True)                 # 部署コード（CSV連携のキー）
    name = CharField()                            # 正式名
    short_name = CharField(default="")            # 略称（3病棟、医事 など）
    kana = CharField(default="")                  # ふりがな
    parent = ForeignKeyField("self", null=True, backref="children", on_delete="SET NULL")
    building = CharField(default="")              # 建物
    floor = CharField(default="")                 # フロア
    room = CharField(default="")                  # 部屋・場所の補足
    keywords = TextField(default="")              # 担当業務キーワード
    description = TextField(default="")           # 業務内容の説明
    is_window = BooleanField(default=False)       # 外部向け窓口
    sort_order = IntegerField(default=100)
    active = BooleanField(default=True)
    updated_at = DateTimeField(default=now)


class Person(BaseModel):
    staff_no = CharField(unique=True)             # 職員番号（CSV連携のキー）
    name = CharField()
    kana = CharField(default="")
    title = CharField(default="")                 # 役職
    department = ForeignKeyField(Department, null=True, backref="people", on_delete="SET NULL")
    keywords = TextField(default="")
    note = TextField(default="")
    sort_order = IntegerField(default=100)
    active = BooleanField(default=True)
    updated_at = DateTimeField(default=now)


class PhoneNumber(BaseModel):
    department = ForeignKeyField(Department, null=True, backref="numbers", on_delete="SET NULL")
    person = ForeignKeyField(Person, null=True, backref="numbers", on_delete="SET NULL")
    label = CharField(default="")                 # 用途（ナースステーション、師長、受付 等）
    kind = CharField(default="ext")               # ext/phs/smart/direct/fax/rep/mobile/other
    number = CharField()
    number_norm = CharField(index=True, default="")
    visibility = CharField(default="internal")    # public / internal / restricted
    sort_order = IntegerField(default=100)
    note = CharField(default="")
    active = BooleanField(default=True)
    updated_at = DateTimeField(default=now)


# ---------------------------------------------------------------- 利用者・認証
class User(BaseModel):
    username = CharField(unique=True)
    display_name = CharField()
    password_hash = CharField()
    role = CharField(default="viewer")            # viewer / operator / editor / admin
    department = ForeignKeyField(Department, null=True, on_delete="SET NULL")
    active = BooleanField(default=True)
    must_change_password = BooleanField(default=False)
    failed_count = IntegerField(default=0)
    locked_until = DateTimeField(null=True)
    last_login = DateTimeField(null=True)
    created_at = DateTimeField(default=now)


class Session(BaseModel):
    token = CharField(primary_key=True)
    user = ForeignKeyField(User, on_delete="CASCADE")
    csrf = CharField()
    ip = CharField(default="")
    created_at = DateTimeField(default=now)
    expires_at = DateTimeField()


class ApiToken(BaseModel):
    name = CharField()
    token_hash = CharField(unique=True)
    prefix = CharField(default="")
    scope = CharField(default="read_internal")    # read_public / read_internal / read_all / duty_write
    active = BooleanField(default=True)
    created_at = DateTimeField(default=now)
    last_used_at = DateTimeField(null=True)


class Favorite(BaseModel):
    user = ForeignKeyField(User, on_delete="CASCADE")
    number = ForeignKeyField(PhoneNumber, on_delete="CASCADE")
    sort_order = IntegerField(default=100)
    created_at = DateTimeField(default=now)

    class Meta:
        indexes = ((("user", "number"), True),)


# ---------------------------------------------------------------- 予定変更・履歴
class ChangeSet(BaseModel):
    title = CharField()
    effective_date = DateField()
    # requested(承認待ち) / scheduled(適用待ち) / applied / rejected / cancelled / failed
    status = CharField(default="scheduled", index=True)
    ops = TextField(default="[]")
    source = CharField(default="manual")          # manual / csv / request / api
    created_by = ForeignKeyField(User, null=True, backref="+", on_delete="SET NULL")
    created_at = DateTimeField(default=now)
    approved_by = ForeignKeyField(User, null=True, backref="+", on_delete="SET NULL")
    approved_at = DateTimeField(null=True)
    applied_at = DateTimeField(null=True)
    diffs = TextField(default="[]")
    errors = TextField(default="")
    note = TextField(default="")

    @property
    def ops_list(self):
        return json.loads(self.ops or "[]")

    @property
    def diff_list(self):
        return json.loads(self.diffs or "[]")


class Snapshot(BaseModel):
    """日ごとの電話帳全体のスナップショット（過去の内線表参照用）"""
    date = DateField(unique=True)
    data = TextField()
    created_at = DateTimeField(default=now)


# ---------------------------------------------------------------- 緊急・時間外
class DutyType(BaseModel):
    code = CharField(unique=True)
    name = CharField()                            # 内科当直、外科オンコール 等
    category = CharField(default="night")         # night / holiday / oncall / other
    shared_number = CharField(default="")         # 当直PHSなど固定の番号
    time_note = CharField(default="")             # 17:15〜翌8:30 等
    visibility = CharField(default="internal")
    sort_order = IntegerField(default=100)
    active = BooleanField(default=True)


class DutyAssignment(BaseModel):
    duty_type = ForeignKeyField(DutyType, backref="assignments", on_delete="CASCADE")
    date = DateField(index=True)
    person = ForeignKeyField(Person, null=True, on_delete="SET NULL")
    person_name = CharField(default="")           # 職員マスタにいない人（非常勤など）
    number = CharField(default="")                # 個別の連絡先（空なら当番種別の番号）
    note = CharField(default="")
    source = CharField(default="manual")


class ContactGroup(BaseModel):
    # after_hours(夜間・休日) / emergency_code(院内緊急コード) / disaster(災害時連絡網) / other
    category = CharField(default="after_hours")
    name = CharField()
    note = TextField(default="")
    visibility = CharField(default="internal")
    sort_order = IntegerField(default=100)
    active = BooleanField(default=True)


class ContactEntry(BaseModel):
    group = ForeignKeyField(ContactGroup, backref="entries", on_delete="CASCADE")
    parent = ForeignKeyField("self", null=True, backref="children", on_delete="SET NULL")
    role = CharField(default="")                  # 役割（連絡する立場）
    name = CharField(default="")                  # 連絡先名（部署・人・外部機関）
    number = CharField(default="")
    number2 = CharField(default="")
    time_note = CharField(default="")
    note = CharField(default="")
    sort_order = IntegerField(default=100)


class Holiday(BaseModel):
    date = DateField(unique=True)
    name = CharField(default="")
    kind = CharField(default="national")          # national / hospital


# ---------------------------------------------------------------- 検索補助・印刷
class Synonym(BaseModel):
    """同義語グループ（例: 給与,給料,賞与）。検索時に相互展開する"""
    words = CharField()
    note = CharField(default="")


class PrintLayout(BaseModel):
    name = CharField()
    paper = CharField(default="A4P")              # A4P / A4L / A3P / A3L / pocket
    columns = IntegerField(default=2)
    font_size = CharField(default="9")            # pt
    group_by = CharField(default="department")    # department / building / kind / none
    sort_by = CharField(default="order")          # order / kana / number
    fields = TextField(default='["dept","label","kind","number"]')
    kinds = TextField(default="[]")               # 空=すべて
    scope = CharField(default="all")              # all / dept（部署の番号のみ）/ people（個人の番号のみ）
    max_visibility = CharField(default="internal")
    title = CharField(default="内線表")
    footer = CharField(default="")
    pocket_w_mm = IntegerField(default=86)
    pocket_h_mm = IntegerField(default=54)
    sort_order = IntegerField(default=100)

    @property
    def field_list(self):
        return json.loads(self.fields or "[]")

    @property
    def kind_list(self):
        return json.loads(self.kinds or "[]")


# ---------------------------------------------------------------- 端末台帳
class Device(BaseModel):
    asset_no = CharField(unique=True)             # 管理番号
    kind = CharField(default="phs")               # phs / smart / other
    model = CharField(default="")
    serial = CharField(default="")
    number = CharField(default="")
    status = CharField(default="in_use")          # in_use / spare / repair / retired / lost
    assigned_department = ForeignKeyField(Department, null=True, on_delete="SET NULL")
    assigned_person = ForeignKeyField(Person, null=True, on_delete="SET NULL")
    assigned_note = CharField(default="")
    purchased_on = DateField(null=True)
    note = TextField(default="")
    updated_at = DateTimeField(default=now)


class DeviceEvent(BaseModel):
    device = ForeignKeyField(Device, backref="events", on_delete="CASCADE")
    date = DateField()
    kind = CharField(default="other")             # lend/return/failure/repair_out/repair_in/replace/retire/other
    note = TextField(default="")
    user = ForeignKeyField(User, null=True, on_delete="SET NULL")
    created_at = DateTimeField(default=now)


# ---------------------------------------------------------------- 監査ログ
class AuditLog(BaseModel):
    at = DateTimeField(default=now, index=True)
    user_id = IntegerField(null=True)
    username = CharField(default="")
    ip = CharField(default="")
    action = CharField(index=True)
    target = CharField(default="")
    detail = TextField(default="")


ALL_MODELS = [
    Setting, Department, Person, PhoneNumber, User, Session, ApiToken, Favorite,
    ChangeSet, Snapshot, DutyType, DutyAssignment, ContactGroup, ContactEntry,
    Holiday, Synonym, PrintLayout, Device, DeviceEvent, AuditLog,
]


def init_db(path):
    import os
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    db.init(path, pragmas={
        "journal_mode": "wal",
        "foreign_keys": 1,
        "busy_timeout": 5000,
        "synchronous": "normal",
    })
    db.connect(reuse_if_open=True)
    db.create_tables(ALL_MODELS, safe=True)
    migrate_columns()
    db.close()


def migrate_columns():
    """新しいバージョンで追加された列を既存DBに追加する（簡易マイグレーション）。

    列の追加のみに対応。新しい列は必ず default か null=True を付けること。
    列の削除・型変更が必要になった場合は、個別の移行処理を書くこと。"""
    from playhouse.migrate import SqliteMigrator, migrate
    migrator = SqliteMigrator(db)
    ops = []
    for model in ALL_MODELS:
        table = model._meta.table_name
        existing = {c.name for c in db.get_columns(table)}
        for field in model._meta.sorted_fields:
            if field.column_name not in existing:
                ops.append(migrator.add_column(table, field.column_name, field))
    if ops:
        with db.atomic():
            migrate(*ops)
