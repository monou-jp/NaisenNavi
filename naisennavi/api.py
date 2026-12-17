# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""JSON API（グループウェア・他システム連携用）

認証: `Authorization: Bearer <token>` または `X-API-Key: <token>`。
ログイン中のブラウザからはセッションでも呼べる（同一オリジンのグループウェア組み込み向け）。
"""
import datetime

import bottle
from bottle import request

from . import auth, engine, search, timeslot
from .admin import import_duty_csv
from .models import DutyAssignment
from .util import parse_date
from .web import app, client_ip, json_response, q, viewer


def api_viewer(write=False):
    token = request.get_header("X-API-Key") or ""
    authz = request.get_header("Authorization") or ""
    if authz.lower().startswith("bearer "):
        token = authz[7:].strip()
    if token:
        t = auth.check_api_token(token)
        if t is None:
            bottle.abort(401, "APIトークンが無効です")
        if write and t.scope != "duty_write":
            bottle.abort(403, "このトークンには書き込み権限がありません")
        auth.log(None, "api_access", f"token:{t.name}", {"path": request.path}, ip=client_ip())
        return auth.Viewer(api_scope=t.scope)
    v = viewer()
    if write or not (v.logged_in or v.guest):
        bottle.abort(401, "認証が必要です")
    return v


def row_out(r):
    return {k: r[k] for k in ("id", "number", "kind", "kind_label", "label", "visibility", "dept_code",
                              "dept_name", "dept_short", "building", "floor", "person_no",
                              "person_name", "person_title", "note")}


@app.get("/api/v1/directory")
def api_directory():
    v = api_viewer()
    as_of = parse_date(q("as_of"), None)
    data, mode = engine.directory_data(as_of)
    rows = engine.build_rows(data, v.can_see)
    return json_response({"as_of": str(as_of or datetime.date.today()), "mode": mode,
                          "count": len(rows), "numbers": [row_out(r) for r in rows]})


@app.get("/api/v1/search")
def api_search():
    v = api_viewer()
    out = []
    for r in search.search(q("q"), v.can_see, limit=30):
        o = r["obj"]
        if r["type"] in ("dept", "person", "number"):
            out.append({"type": r["type"], "name": o.get("name") or o.get("label"),
                        "title": o.get("title", ""), "reasons": [f"{a}:{b}" for a, b in r["reasons"]],
                        "numbers": [{"label": n["label"], "kind": n["kind"], "number": n["number"]}
                                    for n in r["numbers"]]})
        else:
            out.append({"type": r["type"], "name": getattr(o, "name", "")})
    return json_response({"q": q("q"), "results": out})


@app.get("/api/v1/lookup")
def api_lookup():
    v = api_viewer()
    res = search.lookup(q("number"), v.can_see)
    return json_response({
        "number": q("number"),
        "matches": [{"match": kind, "number": x["number"]["number"], "label": x["number"]["label"],
                     "department": x["dept"]["name"] if x["dept"] else "",
                     "person": x["person"]["name"] if x["person"] else ""}
                    for kind in ("exact", "partial") for x in res[kind]],
        "duty": [t.name for t in res["duty"]],
        "past": [{"date": str(p["date"]), "who": p["who"]} for p in res["past"]],
    })


@app.get("/api/v1/duty")
def api_duty():
    v = api_viewer()
    d = parse_date(q("date"), timeslot.duty_date())
    out = []
    for item in timeslot.todays_duty(d, can_see=v.can_see):
        t = item["type"]
        out.append({"code": t.code, "name": t.name, "category": t.category, "time": t.time_note,
                    "shared_number": t.shared_number,
                    "assignees": [{"name": a.person.name if a.person_id else a.person_name,
                                   "staff_no": a.person.staff_no if a.person_id else "",
                                   "number": a.number or t.shared_number, "note": a.note}
                                  for a in item["assignments"]]})
    return json_response({"date": str(d), "duty": out})


@app.post("/api/v1/duty/import")
def api_duty_import():
    """シフト管理システムから当番表CSVを受け取る（見出し: 日付,当番コード,当番名,職員番号,氏名,連絡先,備考）"""
    api_viewer(write=True)
    up = request.files.get("file")
    raw = up.file.read() if up else request.body.read()
    n, errors = import_duty_csv(raw, source="api")
    auth.log(None, "duty_import", "api", {"rows": n, "errors": errors[:20]}, ip=client_ip())
    return json_response({"imported": n, "errors": errors}, status=200 if not errors else 207)


_ = DutyAssignment
