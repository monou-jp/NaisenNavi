# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""編集・管理系の画面"""
import datetime
import ipaddress
import json
import os
import re
import secrets
import time

import bottle
from bottle import request, response

from . import auth, backup, config, csvio, demo, engine, search, settings
from .models import (
    ApiToken, AuditLog, ChangeSet, ContactEntry, ContactGroup, Department, Device, DeviceEvent,
    DutyAssignment, DutyType, Holiday, Person, PhoneNumber, PrintLayout, Snapshot, Synonym, User,
)
from .util import norm_number, now, parse_date, to_int, today, truthy
from .web import (
    GROUPS, PAPERS, PRINT_FIELDS, SCOPES, SORTS, app, audit, client_ip, f, flash, need_role, q,
    query, render, url, viewer,
)

ADMIN = ("admin",)
EDITORS = ("editor", "admin")


def opts_departments(blank="（なし）"):
    out = [("", blank)] if blank is not None else []
    for d in Department.select().where(Department.active == True).order_by(  # noqa: E712
            Department.sort_order, Department.kana):
        out.append((d.code, d.name))
    return out


def opts_people(dept_id=None):
    out = [("", "（選択）")]
    qs = Person.select().where(Person.active == True)  # noqa: E712
    if dept_id:
        qs = qs.where(Person.department == dept_id)
    for p in qs.order_by(Person.kana):
        out.append((p.staff_no, f"{p.name}（{p.title or ''} {p.department.short_name if p.department_id else ''}）"))
    return out


# ================================================================== 部署・個人・番号の編集
def effective_field(default=None):
    return {"name": "effective_date", "label": "適用日", "type": "date",
            "value": (default or today()).isoformat(),
            "help": "今日なら即時反映。未来の日付なら、その日に自動で切り替わります。"}


def note_field():
    return {"name": "change_note", "label": "変更理由・メモ", "type": "text", "value": "",
            "help": "変更履歴に残ります（例：4月人事異動、移転工事に伴う変更）"}


def dept_fields(d, v):
    is_admin = v.is_admin
    return [
        {"name": "code", "label": "部署コード", "type": "text", "value": d.code if d else "",
         "required": True, "readonly": bool(d) and not is_admin,
         "help": "CSV連携のキー。英数字推奨（例: W3, IJI）"},
        {"name": "name", "label": "部署名（正式名）", "type": "text", "value": d.name if d else "", "required": True},
        {"name": "short_name", "label": "略称", "type": "text", "value": d.short_name if d else "",
         "help": "検索や名札裏の内線表で使う短い名前（例: 3病棟）"},
        {"name": "kana", "label": "ふりがな", "type": "text", "value": d.kana if d else ""},
        {"name": "parent_code", "label": "上位部署", "type": "select", "options": opts_departments(),
         "value": d.parent.code if d and d.parent_id else "", "readonly": not is_admin},
        {"name": "building", "label": "建物", "type": "text", "value": d.building if d else "", "half": True},
        {"name": "floor", "label": "フロア", "type": "text", "value": d.floor if d else "", "half": True},
        {"name": "room", "label": "場所の補足", "type": "text", "value": d.room if d else ""},
        {"name": "keywords", "label": "担当業務キーワード", "type": "textarea", "value": d.keywords if d else "",
         "help": "「〇〇の件はどこ？」で引けるように、1行に1つ（または読点区切り）で登録"},
        {"name": "description", "label": "業務内容", "type": "textarea", "value": d.description if d else ""},
        {"name": "is_window", "label": "外部向け窓口", "type": "bool", "value": d.is_window if d else False,
         "help": "外部に案内する窓口として扱う（外部公開用一覧の並びで先頭に出ます）"},
        {"name": "sort_order", "label": "並び順", "type": "int", "value": d.sort_order if d else 100},
    ]


def person_fields(p, v):
    dept_opts = opts_departments() if v.is_admin else [
        (v.user.department.code, v.user.department.name)] if v.user.department_id else []
    return [
        {"name": "staff_no", "label": "職員番号", "type": "text", "value": p.staff_no if p else "",
         "required": True, "readonly": bool(p) and not v.is_admin, "help": "CSV連携のキー"},
        {"name": "name", "label": "氏名", "type": "text", "value": p.name if p else "", "required": True},
        {"name": "kana", "label": "ふりがな", "type": "text", "value": p.kana if p else ""},
        {"name": "title", "label": "役職", "type": "text", "value": p.title if p else ""},
        {"name": "department_code", "label": "所属", "type": "select", "options": dept_opts,
         "value": p.department.code if p and p.department_id else (dept_opts[0][0] if dept_opts and not v.is_admin else "")},
        {"name": "keywords", "label": "担当業務キーワード", "type": "textarea", "value": p.keywords if p else ""},
        {"name": "note", "label": "備考", "type": "textarea", "value": p.note if p else ""},
        {"name": "sort_order", "label": "並び順", "type": "int", "value": p.sort_order if p else 100},
    ]


def number_fields(n, v, dept=None, person=None):
    if n:
        dept = n.department if n.department_id else None
        person = n.person if n.person_id else None
    dept_opts = opts_departments("（部署なし）") if v.is_admin else [
        (v.user.department.code, v.user.department.name)] if v.user.department_id else []
    people_opts = opts_people(None if v.is_admin else v.user.department_id)
    return [
        {"name": "department_code", "label": "部署の番号として登録", "type": "select", "options": dept_opts,
         "value": dept.code if dept else ""},
        {"name": "person_staff_no", "label": "個人の番号として登録", "type": "select", "options": people_opts,
         "value": person.staff_no if person else "", "help": "個人を選ぶと個人の番号になります（部署より優先）"},
        {"name": "label", "label": "用途", "type": "text", "value": n.label if n else "",
         "help": "例：ナースステーション、師長室、受付、リーダーPHS"},
        {"name": "kind", "label": "種別", "type": "select", "options": list(settings.kind_labels().items()),
         "value": n.kind if n else "ext"},
        {"name": "number", "label": "番号", "type": "text", "value": n.number if n else "", "required": True,
         "inputmode": "tel"},
        {"name": "visibility", "label": "公開範囲", "type": "select",
         "options": [("public", "外部案内可（ホームページ等に掲載してよい）"), ("internal", "院内（全職員に表示）"),
                     ("restricted", "限定（交換台・管理者など権限のある人だけ）")],
         "value": n.visibility if n else "internal"},
        {"name": "sort_order", "label": "並び順", "type": "int", "value": n.sort_order if n else 100},
        {"name": "note", "label": "備考", "type": "text", "value": n.note if n else ""},
    ]


EDIT_MODELS = {
    "dept": ("department", Department, dept_fields, "部署"),
    "person": ("person", Person, person_fields, "個人"),
    "number": ("number", PhoneNumber, number_fields, "番号"),
}


def _owner_dept_id(model, obj, fields=None):
    if model == "department":
        return obj.id if obj else None
    if model == "person":
        if fields and fields.get("department_code"):
            d = Department.get_or_none(Department.code == fields["department_code"])
            return d.id if d else None
        return obj.department_id if obj else None
    if fields is not None:
        if fields.get("person_staff_no"):
            p = Person.get_or_none(Person.staff_no == fields["person_staff_no"])
            return p.department_id if p else None
        if fields.get("department_code"):
            d = Department.get_or_none(Department.code == fields["department_code"])
            return d.id if d else None
    if obj:
        if obj.person_id:
            return obj.person.department_id
        return obj.department_id
    return None


def submit_change(title, ops, eff, note=""):
    v = viewer()
    needs = v.role == "editor" and settings.get_bool("editor_needs_approval")
    cs = engine.submit(title, ops, eff, user=v.user, source="request" if needs else "manual",
                       note=note, needs_approval=needs)
    audit("change_request" if needs else "change_submit", f"changeset:{cs.id}", {"title": title})
    if cs.status == "failed":
        flash("変更を適用できませんでした: " + cs.errors, "danger")
    elif needs:
        flash(f"変更依頼を提出しました（{eff:%Y/%m/%d} 適用希望）。管理者の承認後に反映されます。", "info")
    elif cs.status == "applied":
        flash("登録しました（即時反映）。")
    else:
        flash(f"{eff:%Y/%m/%d} に適用する予定変更として登録しました。", "info")
    return cs


@app.route("/edit/<kind>/new", method=["GET", "POST"])
@app.route("/edit/<kind>/<oid:int>", method=["GET", "POST"])
@need_role(*EDITORS)
def edit_entity(kind, oid=None):
    if kind not in EDIT_MODELS:
        bottle.abort(404)
    model, M, fields_fn, label = EDIT_MODELS[kind]
    v = viewer()
    obj = M.get_or_none(M.id == oid) if oid else None
    if oid and obj is None:
        bottle.abort(404)
    if kind == "dept" and obj is None and not v.is_admin:
        bottle.abort(403, "部署の新規作成は管理者が行います。")
    if obj is not None and not v.can_edit_dept(_owner_dept_id(model, obj)):
        bottle.abort(403, "自部署以外は編集できません。")
    dept = Department.get_or_none(Department.id == to_int(q("dept"))) if q("dept") else None
    person = Person.get_or_none(Person.id == to_int(q("person"))) if q("person") else None
    fields = fields_fn(obj, v, dept, person) if kind == "number" else fields_fn(obj, v)
    errors = []
    if request.method == "POST":
        data = {}
        for fd in fields:
            if fd.get("readonly"):
                continue
            if fd["type"] == "bool":
                data[fd["name"]] = truthy(f(fd["name"], "0"))
            else:
                data[fd["name"]] = f(fd["name"])
            fd["value"] = data[fd["name"]]
        if kind == "number" and data.get("person_staff_no"):
            data["department_code"] = ""
        if kind == "number":
            data["number"] = data.get("number", "").strip()
        eff = parse_date(f("effective_date"), today())
        if eff < today():
            errors.append("適用日に過去の日付は指定できません")
        if obj is None and not v.can_edit_dept(_owner_dept_id(model, None, data)):
            errors.append("自部署の番号・職員だけ登録できます")
        if obj is not None and not v.is_admin and not v.can_edit_dept(_owner_dept_id(model, None, data) or _owner_dept_id(model, obj)):
            errors.append("所属を自部署以外に変更することはできません")
        op = engine.parse_ops_from_form(model, obj, data)
        if not errors:
            _, errs = engine.dry_run([op])
            errors.extend(e.split(": ", 1)[-1] for e in errs)
        if not errors:
            title = f"{label}{'の新規登録' if obj is None else 'の変更'}：{data.get('name') or data.get('label') or (obj and engine.obj_label(model, obj)) or data.get('number', '')}"
            submit_change(title, [op], eff, f("change_note"))
            back = _back_url(model, obj, data)
            bottle.redirect(back)
    return render("edit_form.html", kind=kind, label=label, obj=obj, fields=fields,
                  extra=[effective_field(), note_field()], errors=errors,
                  can_deactivate=obj is not None and obj.active,
                  upcoming=_upcoming(model, obj))


def _upcoming(model, obj):
    if obj is None:
        return []
    from .web import upcoming_changes_for
    return upcoming_changes_for(model, obj.id)


def _back_url(model, obj, data):
    if model == "department":
        d = obj or Department.get_or_none(Department.code == data.get("code"))
        return url(f"/dept/{d.id}") if d and d.active else url("/dept")
    if model == "person":
        p = obj or Person.get_or_none(Person.staff_no == data.get("staff_no"))
        return url(f"/person/{p.id}") if p and p.active else url("/dept")
    if data.get("person_staff_no"):
        p = Person.get_or_none(Person.staff_no == data["person_staff_no"])
        if p:
            return url(f"/person/{p.id}")
    if data.get("department_code"):
        d = Department.get_or_none(Department.code == data["department_code"])
        if d:
            return url(f"/dept/{d.id}")
    return url("/changes")


@app.post("/edit/<kind>/<oid:int>/deactivate")
@need_role(*EDITORS)
def deactivate_entity(kind, oid):
    if kind not in EDIT_MODELS:
        bottle.abort(404)
    model, M, _, label = EDIT_MODELS[kind]
    v = viewer()
    obj = M.get_or_none(M.id == oid)
    if obj is None:
        bottle.abort(404)
    if not v.can_edit_dept(_owner_dept_id(model, obj)) or (kind == "dept" and not v.is_admin):
        bottle.abort(403)
    eff = max(parse_date(f("effective_date"), today()), today())
    submit_change(f"{label}の削除（無効化）：{engine.obj_label(model, obj)}",
                  [{"op": "deactivate", "model": model, "key": {"id": obj.id}}], eff, f("change_note"))
    bottle.redirect(url("/dept") if kind != "number" else _back_url(model, obj, {
        "department_code": obj.department.code if obj.department_id else "",
        "person_staff_no": obj.person.staff_no if obj.person_id else ""}))


# ================================================================== 予定変更・承認
@app.get("/changes")
@need_role(*EDITORS)
def changes():
    v = viewer()
    status = q("status", "pending")
    qs = ChangeSet.select()
    if status == "pending":
        qs = qs.where(ChangeSet.status.in_(["requested", "scheduled"]))
    elif status in ("requested", "scheduled", "failed", "rejected", "cancelled", "applied"):
        qs = qs.where(ChangeSet.status == status)
    if not v.is_admin:
        qs = qs.where(ChangeSet.created_by == v.user)
    items = list(qs.order_by(ChangeSet.effective_date, ChangeSet.id).limit(300))
    return render("changes.html", items=items, status=status)


@app.post("/changes/<cid:int>/<action>")
@need_role(*EDITORS)
def change_action(cid, action):
    v = viewer()
    cs = ChangeSet.get_or_none(ChangeSet.id == cid)
    if cs is None:
        bottle.abort(404)
    own = cs.created_by_id == v.user.id
    if action == "approve" and v.is_admin and cs.status == "requested":
        cs = engine.approve(cs, v.user)
        audit("change_approve", f"changeset:{cs.id}")
        flash("承認しました。" + ("反映済みです。" if cs.status == "applied" else
                               f"{cs.effective_date:%Y/%m/%d} に反映されます。"))
    elif action == "reject" and v.is_admin and cs.status == "requested":
        cs.status = "rejected"
        cs.note = (cs.note + "\n【却下理由】" + f("reason")).strip()
        cs.approved_by = v.user
        cs.approved_at = now()
        cs.save()
        audit("change_reject", f"changeset:{cs.id}", {"reason": f("reason")})
        flash("却下しました。", "warning")
    elif action == "cancel" and cs.status in ("requested", "scheduled") and (v.is_admin or own):
        cs.status = "cancelled"
        cs.save()
        audit("change_cancel", f"changeset:{cs.id}")
        flash("取り消しました。", "warning")
    elif action == "apply_now" and v.is_admin and cs.status == "scheduled":
        cs.effective_date = today()
        cs.save()
        ok = engine.apply_changeset(cs)
        audit("change_apply", f"changeset:{cs.id}")
        flash("適用しました。" if ok else "適用に失敗しました。詳細を確認してください。", "success" if ok else "danger")
    elif action == "reschedule" and v.is_admin and cs.status in ("scheduled", "requested"):
        d = parse_date(f("effective_date"))
        if d and d >= today():
            cs.effective_date = d
            cs.save()
            if cs.status == "scheduled" and d == today():
                engine.apply_changeset(cs)
            audit("change_submit", f"changeset:{cs.id}", {"reschedule": str(d)})
            flash("適用日を変更しました。")
    elif action == "retry" and v.is_admin and cs.status == "failed":
        cs.status = "scheduled"
        cs.save()
        ok = engine.apply_changeset(cs)
        flash("再適用しました。" if ok else "再適用に失敗しました。", "success" if ok else "danger")
    else:
        bottle.abort(403, "この操作はできません。")
    bottle.redirect(url(f"/history/{cs.id}"))


# ================================================================== 管理トップ
@app.get("/admin")
@need_role(*ADMIN)
def admin_index():
    stats = {
        "depts": Department.select().where(Department.active == True).count(),  # noqa: E712
        "people": Person.select().where(Person.active == True).count(),  # noqa: E712
        "numbers": PhoneNumber.select().where(PhoneNumber.active == True).count(),  # noqa: E712
        "requested": ChangeSet.select().where(ChangeSet.status == "requested").count(),
        "scheduled": ChangeSet.select().where(ChangeSet.status == "scheduled").count(),
        "failed": ChangeSet.select().where(ChangeSet.status == "failed").count(),
        "users": User.select().where(User.active == True).count(),  # noqa: E712
        "devices_repair": Device.select().where(Device.status == "repair").count(),
    }
    upcoming = list(ChangeSet.select().where(ChangeSet.status.in_(["scheduled", "requested"])).order_by(
        ChangeSet.effective_date).limit(8))
    recent = list(AuditLog.select().order_by(AuditLog.id.desc()).limit(10))
    backups = backup.list_backups()[:1]
    # 番号の重複チェック（同じ番号が複数箇所に登録されている）
    dup = {}
    for n in PhoneNumber.select().where(PhoneNumber.active == True):  # noqa: E712
        dup.setdefault((n.number_norm, n.kind), []).append(n)
    dups = [v for v in dup.values() if len(v) > 1]
    no_number = [d for d in Department.select().where(Department.active == True)  # noqa: E712
                 if not d.numbers.where(PhoneNumber.active == True).exists() and  # noqa: E712
                 not d.children.where(Department.active == True).exists()]  # noqa: E712
    return render("admin/index.html", stats=stats, upcoming=upcoming, recent=recent,
                  backups=backups, dups=dups, no_number=no_number,
                  actions=auth.AUDIT_ACTIONS)


# ================================================================== CSV 取込・出力
TMP_MAX_AGE = 24 * 3600  # 取込プレビュー等の一時ファイルの保持時間（秒）


def _tmp_dir():
    d = os.path.join(config.DATA_DIR, "tmp")
    os.makedirs(d, exist_ok=True)
    # 確定されずに残った一時ファイル（個人情報を含みうる）を掃除する
    limit = time.time() - TMP_MAX_AGE
    for name in os.listdir(d):
        path = os.path.join(d, name)
        try:
            if os.path.isfile(path) and os.path.getmtime(path) < limit:
                os.remove(path)
        except OSError:
            pass
    return d


@app.get("/admin/import")
@need_role(*ADMIN)
def import_form():
    return render("admin/import.html", next_month=engine.next_month_first())


@app.post("/admin/import")
@need_role(*ADMIN)
def import_preview():
    up = request.files.get("file")
    if up is None:
        flash("CSVファイルを選択してください", "danger")
        bottle.redirect(url("/admin/import"))
    raw = up.file.read()
    token = secrets.token_hex(12)
    with open(os.path.join(_tmp_dir(), f"import-{token}.csv"), "wb") as fp:
        fp.write(raw)
    opts = {"replace_numbers": truthy(f("replace_numbers", "0")), "replace_people": truthy(f("replace_people", "0"))}
    ops, warnings, nrows = csvio.directory_ops(raw, **opts)
    diffs, errors = engine.dry_run(ops) if ops else ([], [])
    eff = parse_date(f("effective_date"), today())
    return render("admin/import_preview.html", token=token, diffs=diffs, errors=errors,
                  warnings=warnings, nrows=nrows, opts=opts, eff=max(eff, today()),
                  title=f("title") or f"CSV一括更新（{up.raw_filename}）", nops=len(ops))


@app.post("/admin/import/confirm")
@need_role(*ADMIN)
def import_confirm():
    token = f("token")
    if not token.isalnum():
        bottle.abort(400)
    path = os.path.join(_tmp_dir(), f"import-{token}.csv")
    if not os.path.exists(path):
        flash("取込ファイルの有効期限が切れました。もう一度アップロードしてください", "danger")
        bottle.redirect(url("/admin/import"))
    with open(path, "rb") as fp:
        raw = fp.read()
    os.remove(path)
    ops, warnings, nrows = csvio.directory_ops(raw, replace_numbers=truthy(f("replace_numbers", "0")),
                                               replace_people=truthy(f("replace_people", "0")))
    eff = max(parse_date(f("effective_date"), today()), today())
    cs = engine.submit(f("title") or "CSV一括更新", ops, eff, user=viewer().user, source="csv",
                       note=f("change_note"))
    audit("csv_import", f"changeset:{cs.id}", {"rows": nrows, "ops": len(ops), "status": cs.status})
    if cs.status == "applied":
        flash(f"CSVを取り込みました（{len(cs.diff_list)}件の変更を反映）。")
    elif cs.status == "scheduled":
        flash(f"{eff:%Y/%m/%d} に適用する予定変更として登録しました（{len(ops)}操作）。", "info")
    else:
        flash("取り込みに失敗しました。エラー内容を確認してください。", "danger")
    bottle.redirect(url(f"/history/{cs.id}"))


def send_csv(data, name):
    response.content_type = "text/csv; charset=utf-8"
    response.set_header("Content-Disposition", f"attachment; filename*=UTF-8''{name}")
    return data


@app.get("/admin/export/directory.csv")
@need_role(*ADMIN)
def export_directory():
    audit("csv_export", "directory")
    data = csvio.export_directory(include_inactive=q("inactive") == "1")
    if q("enc") == "sjis":
        data = data.decode("utf-8-sig").encode("cp932", errors="replace")
    return send_csv(data, f"naisen-directory-{today():%Y%m%d}.csv")


@app.get("/admin/export/template.csv")
@need_role(*ADMIN)
def export_template():
    sample = [["", "部署", "W3", "3階病棟（内科）", "3病棟", "さんかいびょうとう", "NURSE", "南館", "3F", "", "面会、入院",
               "", "31", "", "", "", "", "", "ナースステーション", "内線", "3301", "院内", "10", "", ""],
              ["", "個人", "MEDIC", "医局", "医局", "いきょく", "", "本館", "3F", "", "", "", "50", "D001", "山田 太郎",
               "やまだ たろう", "内科部長", "", "院内スマホ", "院内スマホ", "8001", "限定", "", "", ""]]
    return send_csv(csvio.to_csv_bytes(csvio.DIRECTORY_COLUMNS, sample), "naisen-template.csv")


# ================================================================== 当直・オンコール
@app.get("/admin/duty")
@need_role(*ADMIN)
def duty_admin():
    month = q("month") or today().strftime("%Y-%m")
    try:
        first = datetime.date.fromisoformat(month + "-01")
    except ValueError:
        first = today().replace(day=1)
    last = (first + datetime.timedelta(days=32)).replace(day=1) - datetime.timedelta(days=1)
    types = list(DutyType.select().order_by(DutyType.sort_order, DutyType.id))
    grid = {}
    for a in DutyAssignment.select().where(DutyAssignment.date.between(first, last)):
        grid.setdefault((a.date, a.duty_type_id), []).append(a)
    days = [first + datetime.timedelta(days=i) for i in range((last - first).days + 1)]
    holidays = {h.date: h.name for h in Holiday.select().where(Holiday.date.between(first, last))}
    prev_m = (first - datetime.timedelta(days=1)).strftime("%Y-%m")
    next_m = (last + datetime.timedelta(days=1)).strftime("%Y-%m")
    return render("admin/duty.html", types=types, grid=grid, days=days, month=first, prev_m=prev_m,
                  next_m=next_m, holidays=holidays, people=opts_people())


@app.post("/admin/duty/assign")
@need_role(*ADMIN)
def duty_assign():
    t = DutyType.get_or_none(DutyType.id == to_int(f("duty_type")))
    d = parse_date(f("date"))
    if t is None or d is None:
        flash("当番種別と日付を指定してください", "danger")
    else:
        if truthy(f("replace", "1")):
            DutyAssignment.delete().where(DutyAssignment.duty_type == t, DutyAssignment.date == d).execute()
        person = Person.get_or_none(Person.staff_no == f("staff_no")) if f("staff_no") else None
        if person or f("person_name"):
            DutyAssignment.create(duty_type=t, date=d, person=person, person_name=f("person_name"),
                                  number=f("number"), note=f("note"))
        audit("master_update", f"duty:{t.code}:{d}", {"staff_no": f("staff_no"), "name": f("person_name")})
        flash(f"{d:%m/%d} {t.name} を登録しました")
    bottle.redirect(url("/admin/duty", month=(d or today()).strftime("%Y-%m")))


@app.post("/admin/duty/<aid:int>/delete")
@need_role(*ADMIN)
def duty_delete(aid):
    a = DutyAssignment.get_or_none(DutyAssignment.id == aid)
    if a:
        month = a.date.strftime("%Y-%m")
        audit("master_update", f"duty_delete:{a.duty_type.code}:{a.date}")
        a.delete_instance()
        bottle.redirect(url("/admin/duty", month=month))
    bottle.redirect(url("/admin/duty"))


DUTY_COLUMNS = ["日付", "当番コード", "当番名", "職員番号", "氏名", "連絡先", "備考"]


def import_duty_csv(raw, source="csv"):
    """当番表CSV（シフト管理システム等からの出力）を取り込む。同じ日・同じ当番は置き換え"""
    rows, header = csvio.read_rows(raw)
    if "日付" not in header:
        return 0, ["見出し行に「日付」列が必要です"]
    errors, cleared, n = [], set(), 0
    types_by_code = {t.code: t for t in DutyType.select()}
    types_by_name = {t.name: t for t in DutyType.select()}
    for i, r in enumerate(rows, 2):
        d = parse_date(r.get("日付"))
        t = types_by_code.get(r.get("当番コード", "")) or types_by_name.get(r.get("当番名", ""))
        if d is None or t is None:
            errors.append(f"{i}行目: 日付または当番（コード/名称）を判別できません")
            continue
        if (d, t.id) not in cleared:
            DutyAssignment.delete().where(DutyAssignment.duty_type == t, DutyAssignment.date == d).execute()
            cleared.add((d, t.id))
        person = Person.get_or_none(Person.staff_no == r.get("職員番号")) if r.get("職員番号") else None
        name = r.get("氏名", "")
        if person is None and not name:
            continue  # 空欄＝その日の当番なし
        DutyAssignment.create(duty_type=t, date=d, person=person, person_name="" if person else name,
                              number=r.get("連絡先", ""), note=r.get("備考", ""), source=source)
        n += 1
    return n, errors


@app.post("/admin/duty/import")
@need_role(*ADMIN)
def duty_import():
    up = request.files.get("file")
    if up is None:
        bottle.redirect(url("/admin/duty"))
    n, errors = import_duty_csv(up.file.read())
    audit("duty_import", up.raw_filename, {"rows": n, "errors": errors[:20]})
    flash(f"当番表を {n} 件取り込みました。" + (" エラー: " + " / ".join(errors[:5]) if errors else ""),
          "warning" if errors else "success")
    bottle.redirect(url("/admin/duty", month=q("month")))


@app.get("/admin/duty/export.csv")
@need_role(*ADMIN)
def duty_export():
    month = q("month") or today().strftime("%Y-%m")
    first = parse_date(month + "-01", today().replace(day=1))
    last = (first + datetime.timedelta(days=32)).replace(day=1) - datetime.timedelta(days=1)
    rows = []
    for a in (DutyAssignment.select().where(DutyAssignment.date.between(first, last))
              .order_by(DutyAssignment.date, DutyAssignment.duty_type)):
        rows.append([a.date.isoformat(), a.duty_type.code, a.duty_type.name,
                     a.person.staff_no if a.person_id else "", a.person.name if a.person_id else a.person_name,
                     a.number, a.note])
    if q("blank") == "1":
        rows = [[(first + datetime.timedelta(days=i)).isoformat(), t.code, t.name, "", "", "", ""]
                for i in range((last - first).days + 1) for t in DutyType.select().where(DutyType.active == True)]  # noqa: E712
    audit("csv_export", f"duty:{month}")
    return send_csv(csvio.to_csv_bytes(DUTY_COLUMNS, rows), f"duty-{month}.csv")


# ================================================================== 端末台帳
DEVICE_STATUS = {"in_use": "使用中", "spare": "予備", "repair": "修理中", "retired": "廃棄", "lost": "紛失"}
DEVICE_KINDS = {"phs": "PHS", "smart": "院内スマホ", "other": "その他"}
EVENT_KINDS = {"lend": "貸与", "return": "返却", "failure": "故障", "repair_out": "修理依頼",
               "repair_in": "修理完了", "replace": "交換", "retire": "廃棄", "other": "その他"}


@app.get("/admin/devices")
@need_role("admin", "operator")
def devices():
    qs = Device.select()
    if q("status"):
        qs = qs.where(Device.status == q("status"))
    if q("kind"):
        qs = qs.where(Device.kind == q("kind"))
    kw = q("q")
    items = list(qs.order_by(Device.asset_no))
    if kw:
        nk = norm_number(kw)
        items = [d for d in items if kw in d.asset_no or kw in d.model or kw in d.serial or
                 (nk and nk in norm_number(d.number)) or
                 (d.assigned_person_id and kw in d.assigned_person.name) or
                 (d.assigned_department_id and kw in d.assigned_department.name) or kw in d.assigned_note]
    audit("view_devices", "list")
    return render("admin/devices.html", items=items, STATUS=DEVICE_STATUS, KINDS=DEVICE_KINDS,
                  q=kw, request_q_status=q("status"))


@app.get("/admin/devices/<did:int>")
@need_role("admin", "operator")
def device_detail(did):
    d = Device.get_or_none(Device.id == did)
    if d is None:
        bottle.abort(404)
    events = list(d.events.order_by(DeviceEvent.date.desc(), DeviceEvent.id.desc()))
    return render("admin/device.html", d=d, events=events, STATUS=DEVICE_STATUS, KINDS=DEVICE_KINDS,
                  EVENTS=EVENT_KINDS)


@app.post("/admin/devices/<did:int>/event")
@need_role("admin", "operator")
def device_event(did):
    d = Device.get_or_none(Device.id == did)
    if d is None:
        bottle.abort(404)
    kind = f("kind") if f("kind") in EVENT_KINDS else "other"
    DeviceEvent.create(device=d, date=parse_date(f("date"), today()), kind=kind, note=f("note"),
                       user=viewer().user)
    new_status = f("status")
    if new_status in DEVICE_STATUS and new_status != d.status:
        d.status = new_status
    if kind in ("lend",):
        person = Person.get_or_none(Person.staff_no == f("staff_no")) if f("staff_no") else None
        dept = Department.get_or_none(Department.code == f("dept_code")) if f("dept_code") else None
        d.assigned_person, d.assigned_department = person, dept
        d.assigned_note = f("assigned_note")
        d.status = "in_use"
    if kind == "return":
        d.assigned_person = d.assigned_department = None
        d.assigned_note = ""
        d.status = "spare"
    d.updated_at = now()
    d.save()
    audit("device_update", f"device:{d.asset_no}", {"event": kind, "note": f("note")})
    flash("記録しました")
    bottle.redirect(url(f"/admin/devices/{d.id}"))


DEVICE_COLUMNS = ["管理番号", "種別", "機種", "製造番号", "番号", "状態", "貸与部署コード", "貸与先職員番号",
                  "貸与先メモ", "購入日", "備考"]


@app.get("/admin/devices/export.csv")
@need_role("admin", "operator")
def devices_export():
    rows = [[d.asset_no, DEVICE_KINDS.get(d.kind, d.kind), d.model, d.serial, d.number,
             DEVICE_STATUS.get(d.status, d.status),
             d.assigned_department.code if d.assigned_department_id else "",
             d.assigned_person.staff_no if d.assigned_person_id else "", d.assigned_note,
             d.purchased_on.isoformat() if d.purchased_on else "", d.note]
            for d in Device.select().order_by(Device.asset_no)]
    audit("csv_export", "devices")
    return send_csv(csvio.to_csv_bytes(DEVICE_COLUMNS, rows), f"devices-{today():%Y%m%d}.csv")


@app.post("/admin/devices/import")
@need_role(*ADMIN)
def devices_import():
    up = request.files.get("file")
    if up is None:
        bottle.redirect(url("/admin/devices"))
    rows, _ = csvio.read_rows(up.file.read())
    rk = {v: k for k, v in DEVICE_KINDS.items()}
    rs = {v: k for k, v in DEVICE_STATUS.items()}
    n, errors = 0, []
    for i, r in enumerate(rows, 2):
        asset = r.get("管理番号")
        if not asset:
            errors.append(f"{i}行目: 管理番号がありません")
            continue
        d = Device.get_or_none(Device.asset_no == asset) or Device(asset_no=asset)
        d.kind = rk.get(r.get("種別"), r.get("種別") if r.get("種別") in DEVICE_KINDS else "phs")
        d.model, d.serial, d.number = r.get("機種", ""), r.get("製造番号", ""), r.get("番号", "")
        d.status = rs.get(r.get("状態"), r.get("状態") if r.get("状態") in DEVICE_STATUS else "in_use")
        d.assigned_department = Department.get_or_none(Department.code == r.get("貸与部署コード")) if r.get("貸与部署コード") else None
        d.assigned_person = Person.get_or_none(Person.staff_no == r.get("貸与先職員番号")) if r.get("貸与先職員番号") else None
        d.assigned_note = r.get("貸与先メモ", "")
        d.purchased_on = parse_date(r.get("購入日"))
        d.note = r.get("備考", "")
        d.updated_at = now()
        d.save()
        n += 1
    audit("device_update", "csv_import", {"rows": n})
    flash(f"端末台帳を {n} 件取り込みました。" + (" " + " / ".join(errors[:5]) if errors else ""))
    bottle.redirect(url("/admin/devices"))


# ================================================================== 外部公開用の番号一覧
def public_rows():
    data = engine.current_data()
    rows = engine.build_rows(data, lambda n: n["visibility"] == "public")
    rows.sort(key=lambda r: (0 if r["kind"] == "rep" else 1, 0 if r["is_window"] else 1, r["dept_sort"],
                             r["sort_order"]))
    return rows


def public_html(rows, standalone=False):
    tpl = "admin/public_standalone.html" if standalone else "admin/public_snippet.html"
    from .web import env
    return env.get_template(tpl).render(rows=rows, title=settings.get("public_title"),
                                        note=settings.get("public_note"),
                                        hospital=settings.get("hospital_name"), updated=today())


@app.get("/admin/public")
@need_role(*ADMIN)
def public_admin():
    rows = public_rows()
    return render("admin/public.html", rows=rows, snippet=public_html(rows))


@app.get("/admin/public/export")
@need_role(*ADMIN)
def public_export():
    fmt = q("fmt", "html")
    rows = public_rows()
    audit("public_export", fmt, {"rows": len(rows)})
    if fmt == "csv":
        return send_csv(csvio.to_csv_bytes(["部署・窓口", "用途", "種別", "番号", "備考"], [
            [r["dept_name"], r["label"], r["kind_label"], r["number"], r["note"]] for r in rows]),
            "public-numbers.csv")
    if fmt == "json":
        response.content_type = "application/json; charset=utf-8"
        response.set_header("Content-Disposition", "attachment; filename=public-numbers.json")
        return json.dumps({"hospital": settings.get("hospital_name"), "updated": today().isoformat(),
                           "numbers": [{"department": r["dept_name"], "label": r["label"],
                                        "kind": r["kind_label"], "number": r["number"], "note": r["note"]}
                                       for r in rows]}, ensure_ascii=False, indent=2)
    body = public_html(rows, standalone=fmt == "html")
    response.content_type = "text/html; charset=utf-8"
    response.set_header("Content-Disposition", "attachment; filename=public-numbers.html" if fmt == "html"
                        else "attachment; filename=public-numbers-snippet.html")
    return body


# ================================================================== ユーザー・APIトークン
@app.get("/admin/users")
@need_role(*ADMIN)
def users():
    items = list(User.select().order_by(User.active.desc(), User.role, User.username))
    return render("admin/users.html", items=items)


@app.route("/admin/users/new", method=["GET", "POST"])
@app.route("/admin/users/<uid:int>", method=["GET", "POST"])
@need_role(*ADMIN)
def user_edit(uid=None):
    u = User.get_or_none(User.id == uid) if uid else None
    error = None
    if request.method == "POST":
        username = f("username")
        if not username:
            error = "ユーザー名は必須です"
        elif User.select().where(User.username == username, User.id != (u.id if u else 0)).exists():
            error = "そのユーザー名は既に使われています"
        pw = f("password")
        if not error and (pw or u is None):
            error = auth.password_problem(pw)
        role = f("role") if f("role") in settings.ROLES else "viewer"
        if not error and u is not None and u.id == viewer().user.id and (role != "admin" or not truthy(f("active", "0"))):
            error = "自分自身の管理者権限・有効状態は変更できません"
        if not error and config.DEMO_MODE and u is not None and u.username in [x[0] for x in demo.DEMO_USERS]:
            error = "デモ用アカウントは変更できません"
        if not error:
            u = u or User(password_hash="")
            u.username = username
            u.display_name = f("display_name") or username
            u.role = role
            u.department = Department.get_or_none(Department.code == f("department_code")) if f("department_code") else None
            u.active = truthy(f("active", "0"))
            if pw:
                u.password_hash = auth.hash_password(pw)
                u.must_change_password = truthy(f("must_change", "0"))
            if truthy(f("unlock", "0")):
                u.locked_until = None
                u.failed_count = 0
            created = u.id is None
            u.save()
            if not created and (not u.active or pw):
                # 無効化・パスワード再設定時は既存のログインを切る（自分自身は今のセッションを残す）
                me = viewer().user.id == u.id
                auth.revoke_sessions(u, keep=request.environ["nn.session"].token if me else None)
            audit("user_create" if created else "user_update", f"user:{u.username}",
                  {"role": u.role, "active": u.active, "password_reset": bool(pw)})
            flash("保存しました")
            bottle.redirect(url("/admin/users"))
    return render("admin/user_form.html", u=u, error=error, depts=opts_departments())


@app.route("/admin/tokens", method=["GET", "POST"])
@need_role(*ADMIN)
def tokens():
    new_token = None
    if request.method == "POST":
        if f("action") == "create" and f("name"):
            scope = f("scope") if f("scope") in ("read_public", "read_internal", "read_all", "duty_write") else "read_internal"
            new_token = auth.create_api_token(f("name"), scope)
            audit("api_token", "create", {"name": f("name"), "scope": scope})
        elif f("action") == "revoke":
            t = ApiToken.get_or_none(ApiToken.id == to_int(f("id")))
            if t:
                t.active = False
                t.save()
                audit("api_token", "revoke", {"name": t.name})
    items = list(ApiToken.select().order_by(ApiToken.active.desc(), ApiToken.id.desc()))
    return render("admin/tokens.html", items=items, new_token=new_token)


# ================================================================== 設定
SETTING_FIELDS = [
    ("基本", [
        ("hospital_name", "病院名", "text", None),
        ("hospital_short", "略称", "text", None),
    ]),
    ("時間帯（夜間・休日表示の切替）", [
        ("weekday_start", "平日 診療開始", "time", None),
        ("weekday_end", "平日 診療終了", "time", None),
        ("saturday_mode", "土曜日", "select", [("closed", "休診（休日扱い）"), ("half", "午前のみ診療"), ("open", "平日と同じ")]),
        ("saturday_end", "土曜 診療終了（午前のみの場合）", "time", None),
        ("duty_switch_time", "当直表の日付切替時刻", "time", None),
    ]),
    ("閲覧と権限", [
        ("guest_access", "ログインなし閲覧を許可（院内端末向け）", "bool", None),
        ("guest_networks", "ログインなし閲覧を許可するネットワーク（CIDR、カンマ区切り）", "text", None),
        ("embed_origins", "iframe 埋め込みを許可する親サイト（例: https://gw.example.local、空欄＝同じサイトのみ）",
         "text", None),
        ("editor_needs_approval", "部署更新担当の変更を管理者の承認制にする", "bool", None),
        ("login_max_fail", "ログイン失敗でロックするまでの回数", "int", None),
        ("login_lock_minutes", "ロック時間（分）", "int", None),
    ]),
    ("番号の表示", [
        ("tel_links", "番号を tel: リンクにする（院内スマホからタップ発信）", "bool", None),
        ("tel_prefix_external", "外線発信の頭番号（例: 0）", "text", None),
        ("kind_labels", "種別の表示名の上書き（JSON 例: {\"phs\": \"ピッチ\"}）", "text", None),
    ]),
    ("印刷・外部公開", [
        ("print_footer", "印刷フッターの共通文言", "text", None),
        ("public_title", "外部公開用一覧のタイトル", "text", None),
        ("public_note", "外部公開用一覧の注記", "text", None),
    ]),
    ("バックアップ", [
        ("auto_backup_daily", "1日1回 自動バックアップ（最初のアクセス時）", "bool", None),
        ("backup_keep", "自動バックアップの保持世代数", "int", None),
    ]),
]


_ORIGIN_RE = re.compile(r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?$")


def _setting_problem(key, typ, val):
    """設定値の検証。問題があればメッセージを返す"""
    if typ == "time" and val:
        if not re.fullmatch(r"\d{1,2}:\d{2}", val) or int(val.split(":")[0]) > 23 or int(val.split(":")[1]) > 59:
            return f"時刻は HH:MM 形式で入力してください（{val}）"
    if typ == "int" and val and not re.fullmatch(r"\d{1,6}", val):
        return f"数値を入力してください（{val}）"
    if key == "kind_labels" and val:
        try:
            if not isinstance(json.loads(val), dict):
                raise ValueError
        except ValueError:
            return "種別の表示名は JSON 形式（例: {\"phs\": \"ピッチ\"}）で入力してください"
    if key == "guest_networks":
        for net in [x.strip() for x in val.split(",") if x.strip()]:
            try:
                ipaddress.ip_network(net, strict=False)
            except ValueError:
                return f"ネットワークの形式が正しくありません（{net}）。例: 192.168.10.0/24"
    if key == "embed_origins":
        for o in val.replace(",", " ").split():
            if not _ORIGIN_RE.match(o):
                return f"埋め込みを許可するサイトは https://ホスト名 の形式で入力してください（{o}）"
    return None


@app.route("/admin/settings", method=["GET", "POST"])
@need_role(*ADMIN)
def settings_page():
    error = None
    if request.method == "POST":
        changed = {}
        for _, items in SETTING_FIELDS:
            for key, _label, typ, _o in items:
                val = ("1" if truthy(f(key, "0")) else "0") if typ == "bool" else f(key)
                problem = _setting_problem(key, typ, val)
                if problem:
                    error = problem
                    continue
                if settings.get(key) != val:
                    changed[key] = val
        if not error:
            for k, val in changed.items():
                settings.set(k, val)
            audit("settings_update", "settings", changed)
            flash("設定を保存しました")
            bottle.redirect(url("/admin/settings"))
    return render("admin/settings.html", groups=SETTING_FIELDS, error=error)


# ================================================================== 監査ログ
@app.get("/admin/audit")
@need_role(*ADMIN)
def audit_page():
    qs = _audit_query()
    page = max(1, to_int(q("page"), 1))
    total = qs.count()
    items = list(qs.paginate(page, 50))
    import urllib.parse
    params = [(k, q(k)) for k in ("action", "user", "kw", "from", "to") if q(k)]
    qs_str = urllib.parse.urlencode(params)
    return render("admin/audit.html", items=items, page=page, pages=(total + 49) // 50, total=total,
                  actions=auth.AUDIT_ACTIONS, request_action=q("action"), request_qs=qs_str,
                  request_qs_nopage=qs_str)


def _audit_query():
    qs = AuditLog.select().order_by(AuditLog.id.desc())
    if q("action"):
        qs = qs.where(AuditLog.action == q("action"))
    if q("user"):
        qs = qs.where(AuditLog.username.contains(q("user")))
    if q("kw"):
        qs = qs.where(AuditLog.target.contains(q("kw")) | AuditLog.detail.contains(q("kw")))
    d1, d2 = parse_date(q("from")), parse_date(q("to"))
    if d1:
        qs = qs.where(AuditLog.at >= datetime.datetime.combine(d1, datetime.time()))
    if d2:
        qs = qs.where(AuditLog.at < datetime.datetime.combine(d2 + datetime.timedelta(days=1), datetime.time()))
    return qs


@app.get("/admin/audit/export.csv")
@need_role(*ADMIN)
def audit_export():
    rows = [[a.at.strftime("%Y-%m-%d %H:%M:%S"), a.username, a.ip, a.action,
             auth.AUDIT_ACTIONS.get(a.action, a.action), a.target, a.detail] for a in _audit_query()]
    audit("audit_export", "", {"rows": len(rows)})
    return send_csv(csvio.to_csv_bytes(["日時", "ユーザー", "IP", "操作コード", "操作", "対象", "詳細"], rows),
                    f"audit-{today():%Y%m%d}.csv")


# ================================================================== バックアップ
@app.get("/admin/backup")
@need_role(*ADMIN)
def backup_page():
    snaps = Snapshot.select().count()
    return render("admin/backup.html", items=backup.list_backups(), snaps=snaps, db_path=config.DB_PATH,
                  backup_dir=config.BACKUP_DIR)


@app.post("/admin/backup/now")
@need_role(*ADMIN)
def backup_create():
    path = backup.backup_now("manual")
    audit("backup", os.path.basename(path))
    flash("バックアップを作成しました: " + os.path.basename(path))
    bottle.redirect(url("/admin/backup"))


@app.get("/admin/backup/download/<name>")
@need_role(*ADMIN)
def backup_download(name):
    if config.DEMO_MODE:
        bottle.abort(403, "デモサイトではダウンロードできません")
    if name not in {b["name"] for b in backup.list_backups()}:
        bottle.abort(404)
    audit("backup", f"download:{name}")
    return bottle.static_file(name, root=config.BACKUP_DIR, download=name)


@app.post("/admin/backup/restore")
@need_role(*ADMIN)
def backup_restore():
    if config.DEMO_MODE:
        bottle.abort(403, "デモサイトでは復元できません")
    if f("confirm") != "復元する":
        flash("確認欄に「復元する」と入力してください", "danger")
        bottle.redirect(url("/admin/backup"))
    uploaded = False
    if f("name"):
        known = {b["name"]: b["path"] for b in backup.list_backups()}
        if f("name") not in known:
            bottle.abort(400)
        path = known[f("name")]
    else:
        up = request.files.get("file")
        if up is None:
            bottle.redirect(url("/admin/backup"))
        path = os.path.join(_tmp_dir(), f"restore-{secrets.token_hex(8)}.db")
        up.save(path)
        uploaded = True
    user = viewer().user
    err = backup.restore(path)
    if uploaded:
        try:
            os.remove(path)
        except OSError:
            pass
    from .models import db
    db.connect(reuse_if_open=True)
    if err:
        flash(err, "danger")
    else:
        auth.log(user if User.get_or_none(User.id == user.id) else None, "restore", os.path.basename(path),
                 ip=client_ip())
        flash("復元しました。復元前のデータは pre-restore として退避しています。")
    bottle.redirect(url("/admin/backup"))


@app.post("/admin/demo-reset")
@need_role(*ADMIN)
def demo_reset():
    if not config.DEMO_MODE:
        bottle.abort(403, "デモモードでのみ使えます")
    demo.reset()
    flash("デモデータを初期化しました。もう一度ログインしてください。", "info")
    bottle.redirect(url("/login"))


# ================================================================== 汎用マスタ（CRUD）
class Crud:
    def __init__(self, slug, model, title, fields, columns, order, roles=ADMIN, after=None, help_text="",
                 validate=None):
        self.slug, self.model, self.title = slug, model, title
        self.fields, self.columns, self.order = fields, columns, order
        self.roles, self.after, self.help = roles, after, help_text
        self.validate = validate
        app.route(f"/admin/m/{slug}", "GET", need_role(*roles)(self.list_view))
        app.route(f"/admin/m/{slug}/new", ["GET", "POST"], need_role(*roles)(self.edit_view))
        app.route(f"/admin/m/{slug}/<oid:int>", ["GET", "POST"], need_role(*roles)(self.edit_view))
        app.route(f"/admin/m/{slug}/<oid:int>/delete", "POST", need_role(*roles)(self.delete_view))

    def list_view(self):
        items = list(self.model.select().order_by(*self.order))
        rows = [[c(o) for _, c in self.columns] for o in items]
        return render("admin/crud_list.html", crud=self, items=items, rows=rows)

    def _value(self, obj, fd):
        if obj is None:
            return fd.get("default", "")
        v = getattr(obj, fd["name"] + ("_id" if fd["type"] == "fk" else ""))
        if fd["type"] == "multi":
            return json.loads(v or "[]")
        if fd["type"] == "date":
            return v.isoformat() if v else ""
        return v

    def edit_view(self, oid=None):
        obj = self.model.get_or_none(self.model.id == oid) if oid else None
        if oid and obj is None:
            bottle.abort(404)
        error = None
        values = {fd["name"]: self._value(obj, fd) for fd in self.fields}
        if request.method == "POST":
            obj = obj or self.model()
            form = __import__("naisennavi.web", fromlist=["form"]).form()
            for fd in self.fields:
                name, typ = fd["name"], fd["type"]
                if typ == "bool":
                    val = truthy(f(name, "0"))
                elif typ == "int":
                    val = to_int(f(name), fd.get("default", 0) or 0)
                elif typ == "date":
                    val = parse_date(f(name))
                elif typ == "multi":
                    val = json.dumps([x for x in form.getall(name)], ensure_ascii=False)
                elif typ == "fk":
                    val = to_int(f(name)) or None
                    name = name + "_id"
                else:
                    val = f(name)
                if fd.get("required") and val in ("", None):
                    error = f"{fd['label']}は必須です"
                opts = fd.get("options")
                if typ == "select" and val not in ("", None) and opts and not callable(opts) \
                        and val not in [str(k) for k, _ in opts]:
                    error = f"{fd['label']}の値が正しくありません"
                setattr(obj, name, val)
                values[fd["name"]] = json.loads(val) if typ == "multi" else val
            if not error and self.validate:
                error = self.validate(obj)
            if not error:
                try:
                    obj.save()
                except Exception as e:  # noqa: BLE001
                    error = f"保存できませんでした（{e}）"
            if not error:
                if self.after:
                    self.after(obj)
                audit("master_update", f"{self.slug}:{obj.id}")
                flash("保存しました")
                bottle.redirect(url(f"/admin/m/{self.slug}"))
        return render("admin/crud_form.html", crud=self, obj=obj, values=values, error=error,
                      fields=[dict(fd, options=fd["options"]() if callable(fd.get("options")) else fd.get("options"))
                              for fd in self.fields])

    def delete_view(self, oid):
        obj = self.model.get_or_none(self.model.id == oid)
        if obj:
            audit("master_update", f"{self.slug}:{obj.id}:delete")
            obj.delete_instance()
            if self.after:
                self.after(None)
            flash("削除しました", "warning")
        bottle.redirect(url(f"/admin/m/{self.slug}"))


def _invalidate(_obj=None):
    search.invalidate()


VIS_OPTS = [("public", "外部案内可"), ("internal", "院内"), ("restricted", "限定")]
DUTY_CATS = [("night", "当直（夜間）"), ("holiday", "日直（休日）"), ("oncall", "オンコール"), ("other", "その他")]
GROUP_CATS = [("after_hours", "夜間・休日の窓口"), ("emergency_code", "院内緊急コード"),
              ("disaster", "災害時緊急連絡網"), ("other", "その他（外部機関など）")]
_cat = dict(DUTY_CATS)
_gcat = dict(GROUP_CATS)
_vis = dict(VIS_OPTS)


def _entry_opts():
    out = [("", "（なし：最上位）")]
    for e in ContactEntry.select(ContactEntry, ContactGroup).join(ContactGroup).order_by(
            ContactGroup.sort_order, ContactEntry.sort_order):
        out.append((e.id, f"[{e.group.name}] {e.role} {e.name}"))
    return out


Crud("duty-types", DutyType, "当番種別（当直・オンコール）", [
    {"name": "code", "label": "コード", "type": "text", "required": True, "help": "当番表CSVの「当番コード」"},
    {"name": "name", "label": "名称", "type": "text", "required": True},
    {"name": "category", "label": "区分", "type": "select", "options": DUTY_CATS},
    {"name": "shared_number", "label": "固定の連絡先（当直PHS等）", "type": "text",
     "help": "空欄なら担当者本人の院内携帯・PHSを表示"},
    {"name": "time_note", "label": "時間帯の説明", "type": "text"},
    {"name": "visibility", "label": "公開範囲", "type": "select", "options": VIS_OPTS, "default": "internal"},
    {"name": "sort_order", "label": "並び順", "type": "int", "default": 100},
    {"name": "active", "label": "有効", "type": "bool", "default": True},
], [("コード", lambda o: o.code), ("名称", lambda o: o.name), ("区分", lambda o: _cat.get(o.category, o.category)),
    ("連絡先", lambda o: o.shared_number), ("公開範囲", lambda o: _vis.get(o.visibility)),
    ("有効", lambda o: "○" if o.active else "")],
    [DutyType.sort_order, DutyType.id], after=_invalidate)

Crud("contact-groups", ContactGroup, "緊急・時間外の連絡先グループ", [
    {"name": "name", "label": "グループ名", "type": "text", "required": True},
    {"name": "category", "label": "区分", "type": "select", "options": GROUP_CATS},
    {"name": "note", "label": "説明・運用ルール", "type": "textarea"},
    {"name": "visibility", "label": "公開範囲", "type": "select", "options": VIS_OPTS, "default": "internal"},
    {"name": "sort_order", "label": "並び順", "type": "int", "default": 100},
    {"name": "active", "label": "有効", "type": "bool", "default": True},
], [("グループ名", lambda o: o.name), ("区分", lambda o: _gcat.get(o.category)),
    ("公開範囲", lambda o: _vis.get(o.visibility)), ("件数", lambda o: o.entries.count()),
    ("有効", lambda o: "○" if o.active else "")],
    [ContactGroup.sort_order, ContactGroup.id], after=_invalidate)

def _validate_entry(e):
    """連絡網の上位：同じグループ内で、循環しないこと"""
    if not ContactGroup.get_or_none(ContactGroup.id == e.group_id):
        return "グループを選択してください"
    pid, seen = e.parent_id, {e.id}
    while pid:
        if pid in seen:
            return "連絡網の上位が循環しています"
        p = ContactEntry.get_or_none(ContactEntry.id == pid)
        if p is None:
            return "連絡網の上位が見つかりません"
        if p.group_id != e.group_id:
            return "連絡網の上位には同じグループの連絡先を選んでください"
        seen.add(pid)
        pid = p.parent_id
    return None


Crud("contact-entries", ContactEntry, "緊急・時間外の連絡先", [
    {"name": "group", "label": "グループ", "type": "fk", "required": True,
     "options": lambda: [(g.id, g.name) for g in ContactGroup.select().order_by(ContactGroup.sort_order)]},
    {"name": "parent", "label": "連絡網の上位（災害時連絡網のみ）", "type": "fk", "options": _entry_opts},
    {"name": "role", "label": "役割・用件", "type": "text"},
    {"name": "name", "label": "連絡先名", "type": "text", "required": True},
    {"name": "number", "label": "番号", "type": "text"},
    {"name": "number2", "label": "番号2（不通時）", "type": "text"},
    {"name": "time_note", "label": "時間帯", "type": "text"},
    {"name": "note", "label": "備考", "type": "text"},
    {"name": "sort_order", "label": "並び順", "type": "int", "default": 100},
], [("グループ", lambda o: o.group.name), ("役割", lambda o: o.role), ("連絡先", lambda o: o.name),
    ("番号", lambda o: o.number), ("上位", lambda o: o.parent.name if o.parent_id else "")],
    [ContactEntry.group, ContactEntry.sort_order, ContactEntry.id], after=_invalidate,
    validate=_validate_entry)

Crud("layouts", PrintLayout, "印刷レイアウト", [
    {"name": "name", "label": "レイアウト名", "type": "text", "required": True},
    {"name": "title", "label": "帳票タイトル", "type": "text"},
    {"name": "paper", "label": "用紙", "type": "select", "options": list(PAPERS.items())},
    {"name": "columns", "label": "段数", "type": "int", "default": 2},
    {"name": "font_size", "label": "文字サイズ（pt）", "type": "text", "default": "9"},
    {"name": "scope", "label": "対象", "type": "select", "options": list(SCOPES.items())},
    {"name": "group_by", "label": "グループ化", "type": "select", "options": list(GROUPS.items())},
    {"name": "sort_by", "label": "並び順", "type": "select", "options": list(SORTS.items())},
    {"name": "fields", "label": "印刷する項目（この順で表示）", "type": "multi", "options": list(PRINT_FIELDS.items())},
    {"name": "kinds", "label": "番号の種別（未選択＝すべて）", "type": "multi",
     "options": lambda: list(settings.kind_labels().items())},
    {"name": "max_visibility", "label": "含める公開範囲（上限）", "type": "select",
     "options": [("public", "外部案内可のみ"), ("internal", "院内まで"), ("restricted", "限定まで（取扱注意）")]},
    {"name": "footer", "label": "フッター（空欄なら共通文言）", "type": "text"},
    {"name": "pocket_w_mm", "label": "ポケット版の幅（mm）", "type": "int", "default": 86},
    {"name": "pocket_h_mm", "label": "ポケット版の高さ（mm）", "type": "int", "default": 54},
    {"name": "sort_order", "label": "表示順", "type": "int", "default": 100},
], [("名前", lambda o: o.name), ("用紙", lambda o: PAPERS.get(o.paper)), ("段数", lambda o: o.columns),
    ("項目", lambda o: "・".join(PRINT_FIELDS.get(x, x) for x in o.field_list))],
    [PrintLayout.sort_order, PrintLayout.id])

Crud("holidays", Holiday, "休日マスタ", [
    {"name": "date", "label": "日付", "type": "date", "required": True},
    {"name": "name", "label": "名称", "type": "text"},
    {"name": "kind", "label": "区分", "type": "select", "options": [("national", "祝日"), ("hospital", "病院休診日")]},
], [("日付", lambda o: o.date.isoformat()), ("名称", lambda o: o.name),
    ("区分", lambda o: "祝日" if o.kind == "national" else "病院休診日")],
    [Holiday.date.desc()],
    help_text="初期値の祝日はサンプルです。内閣府の公表内容で毎年確認し、病院独自の休診日（年末年始など）も登録してください。")

Crud("synonyms", Synonym, "検索の同義語", [
    {"name": "words", "label": "同じ意味として扱う語（カンマ区切り）", "type": "text", "required": True,
     "help": "例：給与,給料,賞与 → どれで検索しても担当部署が出ます"},
    {"name": "note", "label": "メモ", "type": "text"},
], [("語", lambda o: o.words), ("メモ", lambda o: o.note)], [Synonym.id], after=_invalidate)

Crud("devices-edit", Device, "端末台帳", [
    {"name": "asset_no", "label": "管理番号", "type": "text", "required": True},
    {"name": "kind", "label": "種別", "type": "select", "options": list(DEVICE_KINDS.items())},
    {"name": "model", "label": "機種", "type": "text"},
    {"name": "serial", "label": "製造番号・IMEI", "type": "text"},
    {"name": "number", "label": "番号", "type": "text"},
    {"name": "status", "label": "状態", "type": "select", "options": list(DEVICE_STATUS.items())},
    {"name": "assigned_department", "label": "貸与先（部署）", "type": "fk",
     "options": lambda: [("", "（なし）")] + [(d.id, d.name) for d in Department.select().where(Department.active == True).order_by(Department.sort_order)]},  # noqa: E712
    {"name": "assigned_person", "label": "貸与先（個人）", "type": "fk",
     "options": lambda: [("", "（なし）")] + [(p.id, p.name) for p in Person.select().where(Person.active == True).order_by(Person.kana)]},  # noqa: E712
    {"name": "assigned_note", "label": "貸与先メモ", "type": "text"},
    {"name": "purchased_on", "label": "購入日", "type": "date"},
    {"name": "note", "label": "備考", "type": "textarea"},
], [("管理番号", lambda o: o.asset_no), ("番号", lambda o: o.number), ("状態", lambda o: DEVICE_STATUS.get(o.status))],
    [Device.asset_no])


@app.post("/admin/m/holidays/import")
@need_role(*ADMIN)
def holidays_import():
    up = request.files.get("file")
    if up is None:
        bottle.redirect(url("/admin/m/holidays"))
    rows, _ = csvio.read_rows(up.file.read())
    n = 0
    for r in rows:
        d = parse_date(r.get("日付"))
        if not d:
            continue
        kind = "hospital" if "病院" in r.get("区分", "") or "休診" in r.get("区分", "") else "national"
        Holiday.insert(date=d, name=r.get("名称", ""), kind=kind).on_conflict_replace().execute()
        n += 1
    audit("master_update", "holidays:csv", {"rows": n})
    flash(f"休日を {n} 件取り込みました")
    bottle.redirect(url("/admin/m/holidays"))


_ = (PhoneNumber, query)
