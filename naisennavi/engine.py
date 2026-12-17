# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""変更適用エンジン

部署・個人・番号の変更はすべて「操作（op）のリスト」として ChangeSet に記録し、
- 適用日が今日以前なら即時適用
- 未来なら scheduled のまま保持し、適用日になったら自動適用
- 部署更新担当からの依頼は requested（承認待ち）
とする。適用結果は差分（diffs）として残し、日ごとのスナップショットも保存する。
未来日の内線表は、予定変更をトランザクション内で仮適用→ロールバックして生成する。
"""
import datetime
import json
import threading

from . import settings
from .models import ChangeSet, Department, Person, PhoneNumber, Snapshot, db
from .util import norm_number, now, to_int, today, truthy

MODELS = {"department": Department, "person": Person, "number": PhoneNumber}
MODEL_LABELS = {"department": "部署", "person": "個人", "number": "番号"}

FIELDS = {
    "department": ["code", "name", "short_name", "kana", "parent_code", "building", "floor",
                   "room", "keywords", "description", "is_window", "sort_order", "active"],
    "person": ["staff_no", "name", "kana", "title", "department_code", "keywords", "note",
               "sort_order", "active"],
    "number": ["department_code", "person_staff_no", "label", "kind", "number", "visibility",
               "sort_order", "note", "active"],
}
FIELD_LABELS = {
    "code": "部署コード", "name": "名称・氏名", "short_name": "略称", "kana": "ふりがな",
    "parent_code": "上位部署", "building": "建物", "floor": "フロア", "room": "場所補足",
    "keywords": "担当業務キーワード", "description": "業務内容", "is_window": "外部窓口",
    "sort_order": "並び順", "active": "有効", "staff_no": "職員番号", "title": "役職",
    "department_code": "所属・部署", "note": "備考", "person_staff_no": "個人",
    "label": "用途", "kind": "種別", "number": "番号", "visibility": "公開範囲",
}
BOOL_FIELDS = {"is_window", "active"}
INT_FIELDS = {"sort_order"}

_lock = threading.Lock()


class OpError(Exception):
    pass


# ------------------------------------------------------------------ 値の変換
def _dept_by_code(code):
    if not code:
        return None
    d = Department.get_or_none(Department.code == code)
    if d is None:
        raise OpError(f"部署コード「{code}」が見つかりません")
    return d


def _person_by_no(no):
    if not no:
        return None
    p = Person.get_or_none(Person.staff_no == no)
    if p is None:
        raise OpError(f"職員番号「{no}」が見つかりません")
    return p


def _current_value(obj, field):
    """差分表示用：オブジェクトの現在値を『操作の値と同じ形式』で返す"""
    if obj is None:
        return None
    if field == "parent_code":
        return obj.parent.code if obj.parent_id else ""
    if field == "department_code":
        return obj.department.code if obj.department_id else ""
    if field == "person_staff_no":
        return obj.person.staff_no if obj.person_id else ""
    return getattr(obj, field)


def _coerce(field, value):
    if field in BOOL_FIELDS:
        return value if isinstance(value, bool) else truthy(value)
    if field in INT_FIELDS:
        return to_int(value, 100)
    return "" if value is None else str(value).strip()


def _assign(obj, field, value):
    if field == "parent_code":
        obj.parent = _dept_by_code(value)
    elif field == "department_code":
        obj.department = _dept_by_code(value)
    elif field == "person_staff_no":
        obj.person = _person_by_no(value)
    else:
        setattr(obj, field, value)
        if field == "number":
            obj.number_norm = norm_number(value)


def _display(field, value):
    if value is None:
        return ""
    if field in BOOL_FIELDS:
        return "はい" if value else "いいえ"
    if field == "kind":
        return settings.kind_labels().get(value, value)
    if field == "visibility":
        return settings.VISIBILITY.get(value, value)
    if field in ("department_code", "parent_code") and value:
        d = Department.get_or_none(Department.code == value)
        return f"{d.name}" if d else value
    if field == "person_staff_no" and value:
        p = Person.get_or_none(Person.staff_no == value)
        return p.name if p else value
    return str(value)


def obj_label(model, obj):
    if obj is None:
        return ""
    if model == "department":
        return obj.name
    if model == "person":
        return f"{obj.name}（{obj.title}）" if obj.title else obj.name
    owner = obj.person.name if obj.person_id else (obj.department.name if obj.department_id else "")
    kind = settings.kind_labels().get(obj.kind, obj.kind)
    return f"{owner} {obj.label} {kind} {obj.number}".strip()


# ------------------------------------------------------------------ 操作の解決
def find_object(model, key):
    M = MODELS[model]
    if not key:
        return None
    if key.get("id"):
        return M.get_or_none(M.id == to_int(key["id"]))
    if model == "department" and key.get("code"):
        return Department.get_or_none(Department.code == key["code"])
    if model == "person" and key.get("staff_no"):
        return Person.get_or_none(Person.staff_no == key["staff_no"])
    if model == "number" and key.get("match"):
        m = key["match"]
        q = PhoneNumber.select().where(
            PhoneNumber.number_norm == norm_number(m.get("number")),
            PhoneNumber.kind == (m.get("kind") or "ext"),
        )
        dept = Department.get_or_none(Department.code == m.get("department_code")) if m.get("department_code") else None
        person = Person.get_or_none(Person.staff_no == m.get("person_staff_no")) if m.get("person_staff_no") else None
        q = q.where(PhoneNumber.department == (dept.id if dept else None)) if dept else q.where(PhoneNumber.department.is_null())
        q = q.where(PhoneNumber.person == (person.id if person else None)) if person else q.where(PhoneNumber.person.is_null())
        return q.order_by(PhoneNumber.active.desc(), PhoneNumber.id).first()
    return None


def _validate(model, obj):
    if model == "department":
        if not obj.code:
            raise OpError("部署コードは必須です")
        if not obj.name:
            raise OpError("部署名は必須です")
        p, seen = obj.parent, set()
        while p is not None:
            if p.id == obj.id or p.id in seen:
                raise OpError(f"上位部署が循環しています（{obj.name}）")
            seen.add(p.id)
            p = p.parent
    elif model == "person":
        if not obj.staff_no:
            raise OpError("職員番号は必須です")
        if not obj.name:
            raise OpError("氏名は必須です")
    elif model == "number":
        if not obj.number_norm:
            raise OpError(f"番号が空、または数字を含みません（{obj.number!r}）")
        if obj.kind not in settings.DEFAULT_KINDS:
            raise OpError(f"種別「{obj.kind}」は使えません")
        if obj.visibility not in settings.VISIBILITY:
            raise OpError(f"公開範囲「{obj.visibility}」は使えません")
        if not obj.department_id and not obj.person_id and not obj.label:
            raise OpError(f"番号 {obj.number} に部署・個人・用途のいずれかが必要です")


def _apply_op(op):
    """1操作を適用し差分を返す。失敗時は OpError"""
    model = op.get("model")
    if model not in MODELS:
        raise OpError(f"不明な対象: {model}")
    kind = op.get("op", "upsert")
    key = op.get("key") or {}
    obj = find_object(model, key)

    if kind == "deactivate":
        if obj is None:
            raise OpError(f"{MODEL_LABELS[model]}が見つかりません: {key}")
        if not obj.active:
            return None
        obj.active = False
        obj.updated_at = now()
        obj.save()
        return {"model": model, "id": obj.id, "op": "deactivate",
                "label": obj_label(model, obj), "changes": [["有効", "はい", "いいえ"]]}

    if kind != "upsert":
        raise OpError(f"不明な操作: {kind}")

    fields = {k: _coerce(k, v) for k, v in (op.get("fields") or {}).items() if k in FIELDS[model]}
    creating = obj is None
    if creating:
        if key.get("id"):
            raise OpError(f"{MODEL_LABELS[model]} ID {key['id']} が見つかりません")
        obj = MODELS[model]()
        if model == "department" and "code" not in fields:
            fields["code"] = key.get("code", "")
        if model == "person" and "staff_no" not in fields:
            fields["staff_no"] = key.get("staff_no", "")
        if model == "number":
            for k in ("number", "kind", "department_code", "person_staff_no"):
                if k not in fields and (key.get("match") or {}).get(k) is not None:
                    fields[k] = _coerce(k, key["match"][k])
            fields.setdefault("kind", "ext")
            fields.setdefault("visibility", "internal")
        fields.setdefault("active", True)

    changes = []
    for f, v in fields.items():
        old = None if creating else _current_value(obj, f)
        if not creating and old == v:
            continue
        _assign(obj, f, v)
        if not (creating and v in ("", None) and f not in BOOL_FIELDS):
            changes.append([FIELD_LABELS.get(f, f), _display(f, old) if not creating else "", _display(f, v)])
    if not changes and not creating:
        return None
    _validate(model, obj)
    obj.updated_at = now()
    obj.save()
    return {"model": model, "id": obj.id, "op": "create" if creating else "update",
            "label": obj_label(model, obj), "changes": changes}


def run_ops(ops):
    """操作リストを順に適用。呼び出し側でトランザクションを張ること。
    戻り値: (diffs, errors)"""
    diffs, errors = [], []
    for i, op in enumerate(ops, 1):
        try:
            d = _apply_op(op)
            if d:
                diffs.append(d)
        except OpError as e:
            errors.append(f"{i}件目: {e}")
        except Exception as e:  # noqa: BLE001  一意制約違反など
            errors.append(f"{i}件目: {type(e).__name__}: {e}")
    return diffs, errors


def dry_run(ops):
    """適用せずに差分とエラーだけを得る（CSV 取込プレビュー等）"""
    with db.atomic() as txn:
        diffs, errors = run_ops(ops)
        txn.rollback()
    return diffs, errors


# ------------------------------------------------------------------ ChangeSet
def submit(title, ops, effective_date, user=None, source="manual", note="", needs_approval=False):
    """変更を登録する。今日以前の適用日なら即時適用する。"""
    cs = ChangeSet.create(
        title=title, ops=json.dumps(ops, ensure_ascii=False), effective_date=effective_date,
        status="requested" if needs_approval else "scheduled",
        source=source, created_by=user, note=note,
    )
    if not needs_approval and effective_date <= today():
        apply_changeset(cs)
    return ChangeSet.get_by_id(cs.id)


def approve(cs, user):
    if cs.status != "requested":
        return cs
    cs.status = "scheduled"
    cs.approved_by = user
    cs.approved_at = now()
    cs.save()
    if cs.effective_date <= today():
        apply_changeset(cs)
    return ChangeSet.get_by_id(cs.id)


def apply_changeset(cs):
    """scheduled の ChangeSet を適用（全件成功で確定・1件でも失敗なら全体を戻して failed）"""
    claimed = (ChangeSet.update(status="applying")
               .where(ChangeSet.id == cs.id, ChangeSet.status == "scheduled").execute())
    if not claimed:
        return False
    try:
        with db.atomic() as txn:
            diffs, errors = run_ops(cs.ops_list)
            if errors:
                txn.rollback()
    except Exception as e:  # noqa: BLE001
        diffs, errors = [], [f"{type(e).__name__}: {e}"]
    if errors:
        ChangeSet.update(status="failed", errors="\n".join(errors), applied_at=now()).where(
            ChangeSet.id == cs.id).execute()
        return False
    ChangeSet.update(status="applied", diffs=json.dumps(diffs, ensure_ascii=False),
                     applied_at=now(), errors="").where(ChangeSet.id == cs.id).execute()
    data_changed()
    return True


def apply_due(force=False):
    """適用日が来た予定変更を適用。1日1回（または force）"""
    t = today()
    if not force and settings.get("last_apply_date") == t.isoformat():
        return 0
    n = 0
    with _lock:
        due = (ChangeSet.select()
               .where(ChangeSet.status == "scheduled", ChangeSet.effective_date <= t)
               .order_by(ChangeSet.effective_date, ChangeSet.id))
        for cs in list(due):
            if apply_changeset(cs):
                n += 1
        settings.set("last_apply_date", t.isoformat())
        if not Snapshot.select().exists():
            save_snapshot()  # 初回のみ。以降は変更があった日だけ保存する
    return n


# ------------------------------------------------------------------ 電話帳データ
def current_data():
    depts = [{
        "id": d.id, "code": d.code, "name": d.name, "short_name": d.short_name, "kana": d.kana,
        "parent_id": d.parent_id, "building": d.building, "floor": d.floor, "room": d.room,
        "keywords": d.keywords, "description": d.description, "is_window": d.is_window,
        "sort_order": d.sort_order,
    } for d in Department.select().where(Department.active == True).order_by(  # noqa: E712
        Department.sort_order, Department.kana, Department.id)]
    people = [{
        "id": p.id, "staff_no": p.staff_no, "name": p.name, "kana": p.kana, "title": p.title,
        "department_id": p.department_id, "keywords": p.keywords, "note": p.note,
        "sort_order": p.sort_order,
    } for p in Person.select().where(Person.active == True).order_by(  # noqa: E712
        Person.sort_order, Person.kana, Person.id)]
    numbers = [{
        "id": n.id, "department_id": n.department_id, "person_id": n.person_id, "label": n.label,
        "kind": n.kind, "number": n.number, "number_norm": n.number_norm,
        "visibility": n.visibility, "sort_order": n.sort_order, "note": n.note,
    } for n in PhoneNumber.select().where(PhoneNumber.active == True).order_by(  # noqa: E712
        PhoneNumber.sort_order, PhoneNumber.id)]
    return {"departments": depts, "people": people, "numbers": numbers}


def save_snapshot(date=None):
    date = date or today()
    payload = json.dumps(current_data(), ensure_ascii=False, separators=(",", ":"))
    Snapshot.insert(date=date, data=payload, created_at=now()).on_conflict(
        conflict_target=[Snapshot.date],
        update={Snapshot.data: payload, Snapshot.created_at: now()}).execute()


def data_changed():
    """データ更新後に呼ぶ：スナップショット更新と検索キャッシュ無効化"""
    save_snapshot()
    settings.set("data_version", str(to_int(settings.get("data_version"), 0) + 1))


def preview_data(as_of):
    """as_of 時点の予定変更をすべて仮適用した電話帳（ロールバックするので DB は変わらない）"""
    with db.atomic() as txn:
        due = (ChangeSet.select()
               .where(ChangeSet.status == "scheduled", ChangeSet.effective_date <= as_of)
               .order_by(ChangeSet.effective_date, ChangeSet.id))
        for cs in list(due):
            with db.atomic() as sp:
                _, errors = run_ops(cs.ops_list)
                if errors:
                    sp.rollback()
        data = current_data()
        txn.rollback()
    return data


def directory_data(as_of=None):
    """as_of の電話帳データ。過去→スナップショット、未来→仮適用、今日→現在"""
    t = today()
    if as_of is None or as_of == t:
        return current_data(), "current"
    if as_of < t:
        snap = (Snapshot.select().where(Snapshot.date <= as_of)
                .order_by(Snapshot.date.desc()).first())
        if snap is None:
            return {"departments": [], "people": [], "numbers": []}, "missing"
        return json.loads(snap.data), "past"
    return preview_data(as_of), "future"


def build_rows(data, can_see=lambda n: True):
    """番号単位のフラットな行（印刷・CSV・公開用）"""
    depts = {d["id"]: d for d in data["departments"]}
    people = {p["id"]: p for p in data["people"]}
    labels = settings.kind_labels()
    rows = []
    for n in data["numbers"]:
        if not can_see(n):
            continue
        p = people.get(n["person_id"]) if n["person_id"] else None
        d = depts.get(n["department_id"]) if n["department_id"] else None
        if d is None and p is not None:
            d = depts.get(p["department_id"])
        if n["person_id"] and p is None:
            continue  # 無効化された個人の番号
        if n["department_id"] and depts.get(n["department_id"]) is None and p is None:
            continue  # 無効化された部署の番号
        parent = depts.get(d["parent_id"]) if d and d.get("parent_id") else None
        rows.append({
            "id": n["id"], "number": n["number"], "number_norm": n["number_norm"],
            "kind": n["kind"], "kind_label": labels.get(n["kind"], n["kind"]),
            "label": n["label"], "visibility": n["visibility"], "note": n["note"],
            "sort_order": n["sort_order"],
            "dept_id": d["id"] if d else None, "dept_code": d["code"] if d else "",
            "dept_name": d["name"] if d else "", "dept_short": d["short_name"] if d else "",
            "dept_kana": d["kana"] if d else "", "dept_sort": d["sort_order"] if d else 9999,
            "parent_name": parent["name"] if parent else "",
            "parent_sort": parent["sort_order"] if parent else (d["sort_order"] if d else 9999),
            "building": d["building"] if d else "", "floor": d["floor"] if d else "",
            "is_window": d["is_window"] if d else False,
            "person_id": p["id"] if p else None, "person_name": p["name"] if p else "",
            "person_kana": p["kana"] if p else "", "person_title": p["title"] if p else "",
            "person_no": p["staff_no"] if p else "", "person_sort": p["sort_order"] if p else 0,
        })
    rows.sort(key=lambda r: (r["parent_sort"], r["dept_sort"], r["dept_kana"],
                             1 if r["person_id"] else 0, r["person_sort"], r["person_kana"],
                             r["sort_order"], r["id"]))
    return rows


def date_range_of_snapshots():
    first = Snapshot.select(Snapshot.date).order_by(Snapshot.date).first()
    return first.date if first else today()


def changed_dates(limit=60):
    """変更が適用された日の一覧（履歴画面用）"""
    q = (ChangeSet.select(ChangeSet.effective_date).where(ChangeSet.status == "applied")
         .distinct().order_by(ChangeSet.effective_date.desc()).limit(limit))
    return [c.effective_date for c in q]


def parse_ops_from_form(model, obj, form_fields, deactivate=False):
    """編集フォームから操作を1件作る"""
    if deactivate:
        return {"op": "deactivate", "model": model, "key": {"id": obj.id}}
    key = {"id": obj.id} if obj else {}
    if obj is None and model == "department":
        key = {"code": form_fields.get("code")}
    if obj is None and model == "person":
        key = {"staff_no": form_fields.get("staff_no")}
    return {"op": "upsert", "model": model, "key": key, "fields": form_fields}


def next_month_first():
    t = today()
    return (t.replace(day=1) + datetime.timedelta(days=32)).replace(day=1)
