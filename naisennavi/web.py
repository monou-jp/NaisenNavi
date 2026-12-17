# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""Web アプリ本体（共通処理・閲覧系の画面）"""
import datetime
import functools
import html
import ipaddress
import json
import math
import os
import urllib.parse

import bottle
import jinja2
from bottle import request, response

from . import auth, backup, config, demo, engine, search, settings, timeslot
from .models import (
    ChangeSet, ContactGroup, Department, Device, DutyAssignment, DutyType, Favorite, Person,
    PhoneNumber, PrintLayout, Snapshot, User, db, init_db,
)
from .util import (
    fmt_date_ja, looks_like_number, norm_number, now, parse_date, to_int, today, wareki,
)

app = bottle.Bottle()
bottle.BaseRequest.MEMFILE_MAX = 20 * 1024 * 1024

TEMPLATE_DIR = os.path.join(config.PKG_DIR, "templates")
STATIC_DIR = os.path.join(config.PKG_DIR, "static")
env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATE_DIR),
                         autoescape=jinja2.select_autoescape(["html"]),
                         trim_blocks=True, lstrip_blocks=True)


# ------------------------------------------------------------------ URL・フォーム
def base_path():
    if config.BASE_PATH:
        return config.BASE_PATH
    return request.script_name.rstrip("/")


def url(path, **query):
    q = {k: v for k, v in query.items() if v not in (None, "")}
    return base_path() + path + ("?" + urllib.parse.urlencode(q) if q else "")


def form():
    if "nn.form" not in request.environ:
        request.environ["nn.form"] = request.forms.decode()
    return request.environ["nn.form"]


def query():
    if "nn.query" not in request.environ:
        request.environ["nn.query"] = request.query.decode()
    return request.environ["nn.query"]


def f(name, default=""):
    v = form().get(name)
    return default if v is None else v.strip()


def q(name, default=""):
    v = query().get(name)
    return default if v is None else v.strip()


def _trusted_proxy(ip):
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for net in config.TRUSTED_PROXIES:
        try:
            if addr in ipaddress.ip_network(net, strict=False):
                return True
        except ValueError:
            continue
    return False


def client_ip():
    """接続元IP。X-Forwarded-For は NAISEN_TRUSTED_PROXIES に登録したプロキシ経由の場合だけ信用する
    （そうしないとヘッダーの偽装でログインなし閲覧のIP制限を回避できてしまうため）。"""
    remote = (request.environ.get("REMOTE_ADDR") or "").strip()
    if not config.TRUSTED_PROXIES or not _trusted_proxy(remote):
        return remote
    chain = [x.strip() for x in request.environ.get("HTTP_X_FORWARDED_FOR", "").split(",") if x.strip()]
    for ip in reversed(chain):
        if not _trusted_proxy(ip):
            return ip
    return chain[0] if chain else remote


def safe_next(nxt):
    """ログイン後の戻り先。自サイト内の相対パスだけを許可する（オープンリダイレクト対策）"""
    nxt = nxt or ""
    if (not nxt.startswith("/") or nxt.startswith("//") or "\\" in nxt or "/login" in nxt
            or any(ord(c) < 32 for c in nxt)):
        return url("/")
    return nxt


def frame_ancestors():
    """iframe 埋め込みを許可する親サイト（設定 embed_origins）"""
    return [o for o in settings.get("embed_origins").replace(",", " ").split() if o]


# ------------------------------------------------------------------ 表示
def tel_href(number, kind):
    if not settings.get_bool("tel_links"):
        return None
    digits = norm_number(number)
    if not digits:
        return None
    if kind in settings.external_kinds() and settings.get("tel_prefix_external"):
        digits = settings.get("tel_prefix_external") + digits
    return "tel:" + digits


def flash(msg, level="success"):
    response.set_cookie("nn_flash", urllib.parse.quote(f"{level}|{msg}"), path=base_path() or "/",
                        httponly=True, samesite="lax")


def pop_flash():
    raw = request.get_cookie("nn_flash")
    if not raw:
        return None
    response.delete_cookie("nn_flash", path=base_path() or "/")
    level, _, msg = urllib.parse.unquote(raw).partition("|")
    return {"level": level, "msg": msg}


def render(tpl, **ctx):
    v = viewer()
    sess = request.environ.get("nn.session")
    base = {
        "url": url, "v": v, "csrf": sess.csrf if sess else "", "S": settings,
        "hospital": settings.get("hospital_name"), "app_name": config.APP_NAME,
        "version": config.VERSION, "source_url": config.SOURCE_URL, "demo": config.DEMO_MODE, "kinds": settings.kind_labels(),
        "VIS": settings.VISIBILITY, "ROLES": settings.ROLES, "tel_href": tel_href,
        "fmt_date": fmt_date_ja, "wareki": wareki, "today": today(), "now": now(),
        "flash_msg": pop_flash(), "embed": q("embed") == "1" or request.get_cookie("nn_embed") == "1",
        "request_path": request.path, "fav_ids": fav_ids(), "pending_requests": pending_count(),
        "demo_users": demo.DEMO_USERS if config.DEMO_MODE else [],
    }
    base.update(ctx)
    return env.get_template(tpl).render(**base)


env.filters["date_ja"] = fmt_date_ja
env.filters["dt"] = lambda d: d.strftime("%Y/%m/%d %H:%M") if d else ""
env.filters["kw"] = lambda s: [w for w in (s or "").replace("、", "\n").replace(",", "\n").split("\n") if w.strip()]


def fav_ids():
    v = viewer()
    if not v.logged_in:
        return set()
    if "nn.favs" not in request.environ:
        request.environ["nn.favs"] = {x.number_id for x in Favorite.select(Favorite.number).where(
            Favorite.user == v.user)}
    return request.environ["nn.favs"]


def pending_count():
    v = viewer()
    if not v.is_admin:
        return 0
    return ChangeSet.select().where(ChangeSet.status == "requested").count()


# ------------------------------------------------------------------ リクエスト前後
_initialized = {"done": False}


def ensure_db():
    if not _initialized["done"]:
        init_db(config.DB_PATH)
        _initialized["done"] = True
    db.connect(reuse_if_open=True)


@app.hook("before_request")
def _before():
    request.environ["nn.viewer"] = auth.Viewer()
    if request.path.startswith("/static/"):
        return
    ensure_db()
    settings.clear_cache()
    request.environ["nn.frame"] = frame_ancestors()
    if config.DEMO_MODE:
        try:
            demo.maybe_auto_reset(config.DEMO_RESET_HOURS)
        except demo.NotDemoDatabase:
            bottle.abort(503, "デモモード（NAISEN_DEMO=1）が有効ですが、このデータベースにはデモ以外のデータがあるため"
                              "初期化を中止しました。本番運用では NAISEN_DEMO を設定しないでください。")
    if settings.get_bool("setup_done"):
        engine.apply_due()
        if not config.DEMO_MODE:
            backup.auto_backup_if_due()
    sess = auth.load_session(request.get_cookie("nn_session"))
    if sess:
        request.environ["nn.session"] = sess
        request.environ["nn.viewer"] = auth.Viewer(user=sess.user)
    elif auth.guest_allowed(client_ip()):
        request.environ["nn.viewer"] = auth.Viewer(guest=True)
    if q("embed") == "1":
        response.set_cookie("nn_embed", "1", path=base_path() or "/", samesite="lax")
    elif q("embed") == "0":
        response.delete_cookie("nn_embed", path=base_path() or "/")


@app.hook("after_request")
def _after():
    response.set_header("X-Content-Type-Options", "nosniff")
    response.set_header("Referrer-Policy", "same-origin")
    # クリックジャッキング対策：埋め込みは同一オリジンと設定で許可した親サイトだけ
    origins = request.environ.get("nn.frame") or []
    response.set_header("Content-Security-Policy",
                        "frame-ancestors " + " ".join(["'self'"] + origins) + "; base-uri 'self'; object-src 'none'")
    if not origins:
        response.set_header("X-Frame-Options", "SAMEORIGIN")
    if not request.path.startswith("/static/"):
        response.set_header("Cache-Control", "no-store")
    if not db.is_closed():
        db.close()


def viewer():
    return request.environ.get("nn.viewer") or auth.Viewer()


def audit(action, target="", detail=None):
    auth.log(viewer().user, action, target, detail, ip=client_ip())


# ------------------------------------------------------------------ アクセス制御
def check_csrf():
    sess = request.environ.get("nn.session")
    token = f("_csrf") or request.get_header("X-CSRF-Token", "")
    if not sess or token != sess.csrf:
        bottle.abort(403, "フォームの有効期限が切れました。画面を再読み込みしてやり直してください。")


def need_view(fn):
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        if not settings.get_bool("setup_done"):
            bottle.redirect(url("/setup"))
        v = viewer()
        if not (v.logged_in or v.guest):
            bottle.redirect(url("/login", next=request.fullpath))
        if v.logged_in and v.user.must_change_password and request.path != "/account/password":
            bottle.redirect(url("/account/password"))
        if request.method == "POST":
            check_csrf()
        return fn(*a, **kw)
    return wrapper


def need_role(*roles):
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            v = viewer()
            if not v.logged_in:
                bottle.redirect(url("/login", next=request.fullpath))
            if v.role not in roles:
                bottle.abort(403, "この操作を行う権限がありません。")
            if v.user.must_change_password and request.path != "/account/password":
                bottle.redirect(url("/account/password"))
            if request.method == "POST":
                check_csrf()
            return fn(*a, **kw)
        return wrapper
    return deco


@app.error(400)
@app.error(401)
@app.error(403)
@app.error(404)
@app.error(405)
@app.error(500)
@app.error(503)
def _error(err):
    if request.path.startswith("/api/"):
        response.content_type = "application/json; charset=utf-8"
        msg = "サーバー内部でエラーが発生しました" if err.status_code == 500 else str(err.body or err.status_line)
        return json.dumps({"error": msg, "status": err.status_code}, ensure_ascii=False)
    try:
        ensure_db()
        if err.status_code == 503:
            return f"<h1>503</h1><p>{html.escape(str(err.body))}</p>"
        return render("error.html", code=err.status_code, message=err.body if err.status_code != 500 else
                      "サーバー内部でエラーが発生しました。管理者に連絡してください。")
    except Exception:  # noqa: BLE001
        return f"<h1>{err.status_code}</h1>"


# ------------------------------------------------------------------ 静的ファイル
@app.get("/static/<path:path>")
def static(path):
    resp = bottle.static_file(path, root=STATIC_DIR)
    resp.set_header("Cache-Control", "public, max-age=86400")
    return resp


@app.get("/healthz")
def healthz():
    return {"status": "ok", "app": config.APP_NAME_EN, "version": config.VERSION}


# ------------------------------------------------------------------ 閲覧：ホーム・検索
def log_restricted(numbers, context):
    ids = [n["id"] if isinstance(n, dict) else n.id for n in numbers
           if (n["visibility"] if isinstance(n, dict) else n.visibility) == "restricted"]
    if ids and viewer().logged_in:
        audit("view_restricted", context, {"number_ids": ids[:50], "count": len(ids)})


@app.get("/")
@need_view
def home():
    v = viewer()
    slot, slot_label = timeslot.current_slot()
    duty = timeslot.todays_duty(can_see=v.can_see) if slot != "day" else []
    after = []
    if slot != "day":
        after = list(ContactGroup.select().where(ContactGroup.category == "after_hours",
                                                 ContactGroup.active == True).order_by(  # noqa: E712
            ContactGroup.sort_order))
    favs = favorites_rows() if v.logged_in else []
    log_restricted(favs, "home:favorites")
    return render("home.html", slot=slot, slot_label=slot_label, duty=duty, after=after,
                  favs=favs, duty_date=timeslot.duty_date(), duty_contact=duty_contact)


@app.get("/search")
@need_view
def search_page():
    v = viewer()
    qs = q("q")
    results = search.search(qs, v.can_see) if qs else []
    shown = [n for r in results for n in r["numbers"]]
    log_restricted(shown, f"search:{qs}")
    duty_today = {}
    for r in results:
        if r["type"] == "duty":
            duty_today[r["obj"].id] = list(DutyAssignment.select().where(
                DutyAssignment.duty_type == r["obj"], DutyAssignment.date == timeslot.duty_date()))
    ctx = dict(qs=qs, results=results, is_number=looks_like_number(qs), duty_today=duty_today,
               duty_contact=duty_contact)
    if request.get_header("HX-Request"):
        return render("partials/results.html", **ctx)
    return render("search.html", **ctx)


@app.get("/lookup")
@need_view
def lookup_page():
    v = viewer()
    n = q("n")
    res = search.lookup(n, v.can_see, include_devices=v.can_see_devices) if n else None
    if res:
        log_restricted([x["number"] for x in res["exact"] + res["partial"]], f"lookup:{n}")
        if res["devices"]:
            audit("view_devices", f"lookup:{n}")
    duty_now = {}
    if res:
        for t in res["duty"]:
            duty_now[t.id] = list(DutyAssignment.select().where(
                DutyAssignment.duty_type == t, DutyAssignment.date == timeslot.duty_date()))
    return render("lookup.html", n=n, res=res, duty_now=duty_now)


# ------------------------------------------------------------------ 部署・個人
@app.get("/dept")
@need_view
def dept_list():
    idx = search.get_index()
    depts = idx["depts"]
    roots = [d for d in depts.values() if not d["parent_id"] or d["parent_id"] not in depts]
    children = {}
    for d in depts.values():
        if d["parent_id"] in depts:
            children.setdefault(d["parent_id"], []).append(d)
    for lst in children.values():
        lst.sort(key=lambda d: (d["sort_order"], d["kana"]))
    roots.sort(key=lambda d: (d["sort_order"], d["kana"]))
    mode = q("by", "tree")
    buildings = {}
    for d in sorted(depts.values(), key=lambda d: (d["building"], d["floor"], d["sort_order"])):
        buildings.setdefault(d["building"] or "（建物未設定）", {}).setdefault(d["floor"] or "-", []).append(d)
    return render("dept_list.html", roots=roots, children=children, mode=mode, buildings=buildings,
                  v=viewer())


@app.get("/dept/<did:int>")
@need_view
def dept_detail(did):
    v = viewer()
    d = Department.get_or_none(Department.id == did)
    if d is None:
        bottle.abort(404, "部署が見つかりません")
    numbers = [n for n in d.numbers.where(PhoneNumber.active == True).order_by(  # noqa: E712
        PhoneNumber.sort_order, PhoneNumber.id)]
    visible = [n for n in numbers if v.can_see(n)]
    hidden = len(numbers) - len(visible)
    people = list(d.people.where(Person.active == True).order_by(Person.sort_order, Person.kana))  # noqa: E712
    people_nums = {p.id: [n for n in p.numbers.where(PhoneNumber.active == True) if v.can_see(n)]  # noqa: E712
                   for p in people}
    children = list(d.children.where(Department.active == True).order_by(Department.sort_order))  # noqa: E712
    upcoming = upcoming_changes_for("department", d.id) if v.logged_in else []
    log_restricted(visible + [n for ns in people_nums.values() for n in ns], f"dept:{d.id}")
    return render("dept.html", d=d, numbers=visible, hidden=hidden, people=people,
                  people_nums=people_nums, children=children, upcoming=upcoming,
                  can_edit=v.can_edit_dept(d.id))


@app.get("/person/<pid:int>")
@need_view
def person_detail(pid):
    v = viewer()
    p = Person.get_or_none(Person.id == pid)
    if p is None:
        bottle.abort(404, "見つかりません")
    numbers = list(p.numbers.where(PhoneNumber.active == True).order_by(PhoneNumber.sort_order))  # noqa: E712
    visible = [n for n in numbers if v.can_see(n)]
    if v.logged_in:
        audit("view_person", f"person:{p.id}")
    log_restricted(visible, f"person:{p.id}")
    duties = list(DutyAssignment.select(DutyAssignment, DutyType).join(DutyType).where(
        DutyAssignment.person == p, DutyAssignment.date >= timeslot.duty_date(),
        DutyAssignment.date <= timeslot.duty_date() + datetime.timedelta(days=14)).order_by(
        DutyAssignment.date)) if v.logged_in else []
    duties = [a for a in duties if v.can_see({"visibility": a.duty_type.visibility})]
    return render("person.html", p=p, numbers=visible, hidden=len(numbers) - len(visible),
                  duties=duties, upcoming=upcoming_changes_for("person", p.id) if v.logged_in else [],
                  can_edit=v.can_edit_dept(p.department_id))


def upcoming_changes_for(model, oid):
    out = []
    for cs in ChangeSet.select().where(ChangeSet.status.in_(["scheduled", "requested"])).order_by(
            ChangeSet.effective_date):
        for op in cs.ops_list:
            key = op.get("key") or {}
            if op.get("model") == model and key.get("id") == oid:
                out.append(cs)
                break
            if model == "department" and op.get("model") == "department":
                d = Department.get_or_none(Department.id == oid)
                if d and key.get("code") == d.code:
                    out.append(cs)
                    break
            if model == "department" and op.get("model") == "number":
                n = PhoneNumber.get_or_none(PhoneNumber.id == key.get("id")) if key.get("id") else None
                if n and n.department_id == oid:
                    out.append(cs)
                    break
    return out


# ------------------------------------------------------------------ 緊急・時間外
def duty_contact(assign, dtype):
    """当番の連絡先：個別番号 > 当番種別の固定番号 > 本人の院内携帯/PHS"""
    if assign.number:
        return assign.number, "ext"
    if dtype.shared_number:
        return dtype.shared_number, "phs"
    if assign.person_id:
        for n in assign.person.numbers.where(PhoneNumber.active == True).order_by(  # noqa: E712
                PhoneNumber.sort_order):
            if viewer().can_see(n) and n.kind in ("smart", "phs", "mobile"):
                return n.number, n.kind
        return "（表示権限なし）", None
    return "", None


@app.get("/emergency")
@need_view
def emergency():
    v = viewer()
    d = parse_date(q("date"), timeslot.duty_date())
    duty = timeslot.todays_duty(d, can_see=v.can_see)
    groups = list(ContactGroup.select().where(ContactGroup.active == True).order_by(  # noqa: E712
        ContactGroup.sort_order, ContactGroup.id))
    visible_groups, hidden_groups = [], []
    for g in groups:
        (visible_groups if v.can_see({"visibility": g.visibility}) else hidden_groups).append(g)
    if any(g.visibility == "restricted" for g in visible_groups):
        audit("view_restricted", "emergency:contact_groups")
    slot, slot_label = timeslot.current_slot()
    return render("emergency.html", duty=duty, duty_date=d, groups=visible_groups,
                  hidden_groups=hidden_groups, slot=slot, slot_label=slot_label,
                  duty_contact=duty_contact, prev_day=d - datetime.timedelta(days=1),
                  next_day=d + datetime.timedelta(days=1), is_today=d == timeslot.duty_date())


# ------------------------------------------------------------------ お気に入り
def favorites_rows():
    v = viewer()
    out = []
    for fav in (Favorite.select(Favorite, PhoneNumber).join(PhoneNumber)
                .where(Favorite.user == v.user, PhoneNumber.active == True)  # noqa: E712
                .order_by(Favorite.sort_order, Favorite.id)):
        n = fav.number
        if v.can_see(n):
            out.append(n)
    return out


@app.get("/favorites")
@need_role("viewer", "operator", "editor", "admin")
def favorites():
    rows = favorites_rows()
    log_restricted(rows, "favorites")
    return render("favorites.html", rows=rows)


@app.post("/favorites/toggle")
@need_role("viewer", "operator", "editor", "admin")
def favorite_toggle():
    nid = to_int(f("number_id"))
    n = PhoneNumber.get_or_none(PhoneNumber.id == nid)
    if n is None or not viewer().can_see(n):
        bottle.abort(404)
    existing = Favorite.get_or_none(Favorite.user == viewer().user, Favorite.number == n)
    if existing:
        existing.delete_instance()
        on = False
    else:
        Favorite.create(user=viewer().user, number=n)
        on = True
    if request.get_header("HX-Request"):
        return env.get_template("partials/fav_button.html").render(
            n=n, on=on, url=url, csrf=request.environ["nn.session"].csrf)
    bottle.redirect(request.get_header("Referer") or url("/favorites"))


# ------------------------------------------------------------------ 印刷
PRINT_FIELDS = {
    "dept": "部署", "dept_short": "部署略称", "place": "建物・フロア", "label": "用途",
    "person": "氏名", "title": "役職", "kind": "種別", "number": "番号", "note": "備考",
}
PAPERS = {"A4P": "A4 縦", "A4L": "A4 横", "A3P": "A3 縦", "A3L": "A3 横", "pocket": "ポケット（カード）"}
GROUPS = {"department": "部署ごと", "building": "建物・フロアごと", "kind": "種別ごと", "none": "グループなし"}
SORTS = {"order": "登録の並び順", "kana": "五十音順", "number": "番号順"}
SCOPES = {"all": "部署と個人", "dept": "部署の番号のみ", "people": "個人の番号のみ"}


@app.get("/print")
@need_view
def print_select():
    layouts = list(PrintLayout.select().order_by(PrintLayout.sort_order, PrintLayout.id))
    scheduled = list(ChangeSet.select().where(ChangeSet.status == "scheduled").order_by(
        ChangeSet.effective_date))
    return render("print_select.html", layouts=layouts, scheduled=scheduled, PAPERS=PAPERS,
                  GROUPS=GROUPS, SORTS=SORTS, FIELDS=PRINT_FIELDS, SCOPES=SCOPES)


def layout_from_request():
    lay = PrintLayout.get_or_none(PrintLayout.id == to_int(q("layout")))
    cfg = {
        "name": lay.name if lay else "カスタム", "paper": lay.paper if lay else "A4P",
        "columns": lay.columns if lay else 2, "font_size": lay.font_size if lay else "9",
        "group_by": lay.group_by if lay else "department", "sort_by": lay.sort_by if lay else "order",
        "fields": lay.field_list if lay else ["dept", "label", "kind", "number"],
        "kinds": lay.kind_list if lay else [], "scope": lay.scope if lay else "all",
        "max_visibility": lay.max_visibility if lay else "internal",
        "title": lay.title if lay else "内線表", "footer": lay.footer if lay else "",
        "pocket_w_mm": lay.pocket_w_mm if lay else 86, "pocket_h_mm": lay.pocket_h_mm if lay else 54,
    }
    qd = query()
    if q("custom") == "1":
        for k in ("paper", "group_by", "sort_by", "scope", "max_visibility", "title", "footer", "font_size"):
            if q(k):
                cfg[k] = q(k)
        for k in ("columns", "pocket_w_mm", "pocket_h_mm"):
            if q(k):
                cfg[k] = max(1, to_int(q(k), cfg[k]))
        cfg["fields"] = [x for x in qd.getall("fields") if x in PRINT_FIELDS] or cfg["fields"]
        cfg["kinds"] = [x for x in qd.getall("kinds") if x in settings.DEFAULT_KINDS]
    # 不正な値（URL の手書き・古いレイアウト）で画面が壊れないよう範囲を揃える
    for k, choices, default in (("paper", PAPERS, "A4P"), ("group_by", GROUPS, "department"),
                                ("sort_by", SORTS, "order"), ("scope", SCOPES, "all"),
                                ("max_visibility", settings.VISIBILITY, "internal")):
        if cfg[k] not in choices:
            cfg[k] = default
    try:
        fs = float(cfg["font_size"])
        cfg["font_size"] = f"{min(max(fs, 4.0), 24.0):g}" if math.isfinite(fs) else "9"
    except (TypeError, ValueError):
        cfg["font_size"] = "9"
    cfg["columns"] = min(max(to_int(cfg["columns"], 2), 1), 8)
    cfg["pocket_w_mm"] = min(max(to_int(cfg["pocket_w_mm"], 86), 30), 300)
    cfg["pocket_h_mm"] = min(max(to_int(cfg["pocket_h_mm"], 54), 20), 300)
    return cfg


def print_items(cfg, rows):
    v = viewer()
    maxrank = settings.VIS_RANK.get(cfg["max_visibility"], 1)
    rows = [r for r in rows if settings.VIS_RANK.get(r["visibility"], 1) <= maxrank]
    if cfg["kinds"]:
        rows = [r for r in rows if r["kind"] in cfg["kinds"]]
    if cfg["scope"] == "dept":
        rows = [r for r in rows if not r["person_id"]]
    elif cfg["scope"] == "people":
        rows = [r for r in rows if r["person_id"]]
    _ = v
    if cfg["sort_by"] == "kana":
        rows.sort(key=lambda r: (r["dept_kana"] or r["dept_name"], r["person_kana"], r["sort_order"]))
    elif cfg["sort_by"] == "number":
        rows.sort(key=lambda r: (len(r["number_norm"]), r["number_norm"]))

    def gkey(r):
        if cfg["group_by"] == "department":
            name = r["dept_name"] or "その他"
            if r["parent_name"]:
                name = f"{r['parent_name']} ／ {name}"
            place = f"{r['building']}{r['floor']}"
            return (name, place)
        if cfg["group_by"] == "building":
            return (f"{r['building'] or '建物未設定'} {r['floor']}".strip(), "")
        if cfg["group_by"] == "kind":
            return (r["kind_label"], "")
        return ("", "")

    groups, order = {}, []
    for r in rows:
        k = gkey(r)
        if k not in groups:
            groups[k] = []
            order.append(k)
        groups[k].append(r)
    if cfg["group_by"] == "building":
        order.sort()
    return [{"name": k[0], "place": k[1], "rows": groups[k]} for k in order], len(rows)


def cell(r, field):
    if field == "dept":
        return r["dept_name"]
    if field == "dept_short":
        return r["dept_short"] or r["dept_name"]
    if field == "place":
        return f"{r['building']}{r['floor']}"
    if field == "person":
        return r["person_name"]
    if field == "title":
        return r["person_title"]
    if field == "kind":
        return r["kind_label"]
    if field == "label":
        return r["label"]
    if field == "number":
        return r["number"]
    if field == "note":
        return r["note"]
    return ""


def pocket_cards(cfg, groups):
    """ポケット版：カード1枚に入る行数で分割"""
    font_mm = float(cfg["font_size"]) * 0.3528
    line_mm = font_mm * 1.3
    usable_h = cfg["pocket_h_mm"] - 4 - line_mm * 1.6  # 余白・タイトル
    per_col = max(3, int(usable_h // line_mm))
    per_card = per_col * cfg["columns"]
    items = []
    for g in groups:
        if g["name"]:
            items.append({"head": g["name"]})
        items.extend({"row": r} for r in g["rows"])
    return [items[i:i + per_card] for i in range(0, len(items), per_card)] or [[]], per_col


@app.get("/print/render")
@need_view
def print_render():
    v = viewer()
    cfg = layout_from_request()
    as_of = parse_date(q("as_of"), None)
    data, mode = engine.directory_data(as_of)
    rows = engine.build_rows(data, v.can_see)
    groups, count = print_items(cfg, rows)
    cards, per_col = pocket_cards(cfg, groups) if cfg["paper"] == "pocket" else ([], 0)
    audit("print", cfg["name"], {"as_of": str(as_of or today()), "mode": mode, "rows": count,
                                 "max_visibility": cfg["max_visibility"]})
    return render("print/render.html", cfg=cfg, groups=groups, count=count, as_of=as_of or today(),
                  mode=mode, cell=cell, FIELDS=PRINT_FIELDS, cards=cards, per_col=per_col,
                  footer=cfg["footer"] or settings.get("print_footer"))


# ------------------------------------------------------------------ 変更履歴・過去の内線表
@app.get("/history")
@need_role("viewer", "operator", "editor", "admin")
def history():
    page = max(1, to_int(q("page"), 1))
    qs = ChangeSet.select().where(ChangeSet.status == "applied").order_by(
        ChangeSet.effective_date.desc(), ChangeSet.id.desc())
    total = qs.count()
    items = list(qs.paginate(page, 30))
    snaps = [s.date for s in Snapshot.select(Snapshot.date).order_by(Snapshot.date.desc()).limit(60)]
    return render("history.html", items=items, page=page, pages=(total + 29) // 30, snaps=snaps)


def redact_diffs(diffs, v):
    """変更差分から、閲覧者に表示権限のない番号（限定番号など）を除く。(表示する差分, 除いた件数)"""
    if v.role in ("admin", "operator"):
        return diffs, 0
    restricted = settings.VISIBILITY["restricted"]
    out, hidden = [], 0
    for d in diffs:
        if d.get("model") == "number":
            n = PhoneNumber.get_or_none(PhoneNumber.id == d.get("id"))
            touched = any(c[0] == "公開範囲" and restricted in (c[1], c[2]) for c in d.get("changes", []))
            ok = n is not None and v.can_see(n) and (
                not touched or v.can_see({"visibility": "restricted", "department_id": n.department_id}))
            if not ok:
                hidden += 1
                continue
        out.append(d)
    return out, hidden


@app.get("/history/<cid:int>")
@need_role("viewer", "operator", "editor", "admin")
def history_detail(cid):
    cs = ChangeSet.get_or_none(ChangeSet.id == cid)
    if cs is None:
        bottle.abort(404)
    v = viewer()
    if cs.status in ("requested", "rejected") and not (v.is_admin or cs.created_by_id == v.user.id):
        bottle.abort(403)
    preview = None
    diffs, hidden = redact_diffs(cs.diff_list, v)
    if cs.status in ("scheduled", "requested") and v.is_editor:
        p_diffs, p_errors = engine.dry_run(cs.ops_list)
        p_diffs, hidden = redact_diffs(p_diffs, v)
        preview = (p_diffs, p_errors)
    return render("change_detail.html", cs=cs, preview=preview, diffs=diffs, hidden_diffs=hidden)


# ------------------------------------------------------------------ ログイン・初期設定
@app.get("/login")
def login_form():
    ensure_db()
    if not settings.get_bool("setup_done"):
        bottle.redirect(url("/setup"))
    return render("login.html", error=None, next=safe_next(q("next")))


@app.post("/login")
def login_post():
    ensure_db()
    user, err = auth.authenticate(f("username"), f("password"), ip=client_ip())
    nxt = safe_next(f("next"))
    if user is None:
        return render("login.html", error=err, next=nxt)
    sess = auth.create_session(user, ip=client_ip())
    response.set_cookie("nn_session", sess.token, path=base_path() or "/", httponly=True,
                        samesite="lax", secure=config.COOKIE_SECURE,
                        max_age=config.SESSION_HOURS * 3600)
    auth.log(user, "login", f"user:{user.username}", ip=client_ip())
    bottle.redirect(nxt)


@app.post("/logout")
def logout():
    sess = request.environ.get("nn.session")
    if sess:
        check_csrf()
        audit("logout", f"user:{sess.user.username}")
        sess.delete_instance()
    response.delete_cookie("nn_session", path=base_path() or "/")
    bottle.redirect(url("/login"))


@app.route("/account/password", method=["GET", "POST"])
@need_role("viewer", "operator", "editor", "admin")
def change_password():
    v = viewer()
    error = None
    if request.method == "POST":
        if config.DEMO_MODE:
            error = "デモサイトではパスワードを変更できません"
        elif not auth.verify_password(f("current"), v.user.password_hash):
            error = "現在のパスワードが違います"
        elif f("new") != f("new2"):
            error = "新しいパスワードが一致しません"
        else:
            error = auth.password_problem(f("new"))
        if not error:
            v.user.password_hash = auth.hash_password(f("new"))
            v.user.must_change_password = False
            v.user.save()
            auth.revoke_sessions(v.user, keep=request.environ["nn.session"].token)
            audit("password_change", f"user:{v.user.username}")
            flash("パスワードを変更しました")
            bottle.redirect(url("/"))
    return render("password.html", error=error)


@app.route("/setup", method=["GET", "POST"])
def setup():
    ensure_db()
    if settings.get_bool("setup_done") or User.select().exists():
        bottle.redirect(url("/"))
    error = None
    if request.method == "POST":
        error = auth.password_problem(f("password"))
        if not f("username") or not f("hospital_name"):
            error = "病院名と管理者ユーザー名は必須です"
        if f("password") != f("password2"):
            error = "パスワードが一致しません"
        if not error:
            from .presets import install_defaults
            settings.set("hospital_name", f("hospital_name"))
            settings.set("weekday_start", f("weekday_start") or "08:30")
            settings.set("weekday_end", f("weekday_end") or "17:15")
            settings.set("saturday_mode", f("saturday_mode") or "closed")
            settings.set("duty_switch_time", f("duty_switch_time") or "08:30")
            install_defaults()
            u = User.create(username=f("username"), display_name=f("display_name") or f("username"),
                            role="admin", password_hash=auth.hash_password(f("password")))
            settings.set("setup_done", "1")
            engine.save_snapshot()
            auth.log(u, "settings_update", "setup", {"hospital_name": f("hospital_name")}, ip=client_ip())
            bottle.redirect(url("/login"))
    return render("setup.html", error=error)


def json_response(obj, status=200):
    response.content_type = "application/json; charset=utf-8"
    response.status = status
    return json.dumps(obj, ensure_ascii=False, default=str)


# 管理系・API のルートを登録
from . import admin as _admin  # noqa: E402,F401
from . import api as _api  # noqa: E402,F401

_ = (Device, User)
