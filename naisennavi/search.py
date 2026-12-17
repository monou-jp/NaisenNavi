# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""検索・逆引き

小規模〜中規模病院の電話帳（数千件以内）を想定し、有効データをメモリに索引化して
Python 側で部分一致・かな正規化・同義語展開を行う。データ更新で自動的に作り直す。
"""
import json
import threading

from . import settings
from .engine import current_data
from .models import ContactEntry, ContactGroup, Device, DutyType, Snapshot, Synonym
from .util import looks_like_number, norm_number, norm_text, split_keywords

_cache = {"version": None, "index": None}
_lock = threading.Lock()

# 項目ごとの重み（完全一致, 前方一致, 部分一致）
WEIGHTS = {
    "name": (100, 70, 40),
    "short_name": (90, 60, 35),
    "kana": (80, 55, 30),
    "keyword": (75, 50, 30),
    "title": (40, 30, 20),
    "label": (40, 30, 20),
    "code": (60, 30, 0),
    "dept": (20, 15, 10),
    "place": (15, 10, 8),
    "description": (15, 12, 10),
}
REASON = {
    "keyword": "担当業務", "description": "業務内容", "title": "役職", "label": "用途",
    "place": "場所", "dept": "所属",
}


def _entity(kind, obj, fields):
    norm = {}
    for f, vals in fields.items():
        if isinstance(vals, str):
            vals = [vals]
        norm[f] = [(v, norm_text(v)) for v in vals if v]
    return {"type": kind, "obj": obj, "fields": norm}


def build_index():
    data = current_data()
    depts = {d["id"]: d for d in data["departments"]}
    people = {p["id"]: p for p in data["people"]}
    nums_by_dept, nums_by_person = {}, {}
    for n in data["numbers"]:
        if n["person_id"]:
            if n["person_id"] in people:
                nums_by_person.setdefault(n["person_id"], []).append(n)
        elif n["department_id"] in depts:
            nums_by_dept.setdefault(n["department_id"], []).append(n)
    others = [n for n in data["numbers"] if not n["person_id"] and not n["department_id"]]

    entities = []
    for d in depts.values():
        parent = depts.get(d["parent_id"]) if d["parent_id"] else None
        d["parent_name"] = parent["name"] if parent else ""
        d["numbers"] = nums_by_dept.get(d["id"], [])
        entities.append(_entity("dept", d, {
            "name": d["name"], "short_name": d["short_name"], "kana": d["kana"], "code": d["code"],
            "keyword": split_keywords(d["keywords"]), "description": d["description"],
            "place": [f"{d['building']}{d['floor']}", d["room"]],
            "label": [n["label"] for n in d["numbers"]],
        }))
    for p in people.values():
        d = depts.get(p["department_id"]) if p["department_id"] else None
        p["dept"] = d
        p["numbers"] = nums_by_person.get(p["id"], [])
        entities.append(_entity("person", p, {
            "name": p["name"], "kana": p["kana"], "title": p["title"],
            "keyword": split_keywords(p["keywords"]),
            "dept": [d["name"], d["short_name"]] if d else [],
            "label": [n["label"] for n in p["numbers"]],
        }))
    for n in others:
        entities.append(_entity("number", {"numbers": [n], **n}, {"name": n["label"], "label": n["note"]}))
    for t in DutyType.select().where(DutyType.active == True):  # noqa: E712
        entities.append(_entity("duty", t, {"name": t.name, "label": t.time_note}))
    for e in (ContactEntry.select(ContactEntry, ContactGroup).join(ContactGroup)
              .where(ContactGroup.active == True)):  # noqa: E712
        entities.append(_entity("contact", e, {"name": [e.name, e.role], "label": e.note}))

    synonyms = []
    for s in Synonym.select():
        words = {norm_text(w) for w in split_keywords(s.words)}
        if len(words) > 1:
            synonyms.append(words)

    return {"entities": entities, "data": data, "depts": depts, "people": people,
            "synonyms": synonyms}


def get_index():
    v = settings.get("data_version") + "|" + settings.get("index_extra_version")
    with _lock:
        if _cache["version"] != v or _cache["index"] is None:
            _cache["index"] = build_index()
            _cache["version"] = v
        return _cache["index"]


def invalidate():
    settings.set("index_extra_version", str(int(settings.get("index_extra_version") or 0) + 1))


def expand(token, synonyms):
    t = norm_text(token)
    out = {t}
    for group in synonyms:
        if t in group or (len(t) >= 2 and any(t in w for w in group)):
            out |= group
    return out


def _score_token(entity, variants):
    best, reason = 0, None
    for field, vals in entity["fields"].items():
        w_exact, w_prefix, w_part = WEIGHTS.get(field, (10, 8, 5))
        for raw, nv in vals:
            for v in variants:
                if not v or not nv:
                    continue
                if nv == v:
                    s = w_exact
                elif nv.startswith(v):
                    s = w_prefix
                elif v in nv:
                    s = w_part
                else:
                    continue
                if s > best:
                    best, reason = s, (field, raw)
    return best, reason


def search(q, can_see, limit=60):
    q = (q or "").strip()
    if not q:
        return []
    idx = get_index()
    results = []
    if looks_like_number(q):
        nq = norm_number(q)
        for e in idx["entities"]:
            o = e["obj"]
            nums = o["numbers"] if isinstance(o, dict) else []
            # 表示権限のない番号は照合に使わない（限定番号の持ち主が番号検索で分かってしまうのを防ぐ）
            hit = [n for n in nums if nq in n["number_norm"] and can_see(n)]
            extra = None
            if (e["type"] == "duty" and nq in norm_number(o.shared_number)
                    and can_see({"visibility": o.visibility})):
                extra = o.shared_number
            if (e["type"] == "contact" and (nq in norm_number(o.number) or nq in norm_number(o.number2))
                    and can_see({"visibility": o.group.visibility})):
                extra = o.number
            if hit or extra:
                exact = any(n["number_norm"] == nq for n in hit)
                results.append(_result(e, 200 if exact else 100, [("番号", q)], can_see,
                                       highlight={n["id"] for n in hit}))
    else:
        tokens = [t for t in q.replace("　", " ").split(" ") if t]
        variants = [expand(t, idx["synonyms"]) for t in tokens]
        for e in idx["entities"]:
            total, reasons = 0, []
            for vs in variants:
                s, r = _score_token(e, vs)
                if not s:
                    total = 0
                    break
                total += s
                if r and r[0] in REASON:
                    reasons.append((REASON[r[0]], r[1]))
            if total:
                results.append(_result(e, total, reasons, can_see))
    results.sort(key=lambda r: (-r["score"], r["sort"]))
    return results[:limit]


def _result(entity, score, reasons, can_see, highlight=()):
    o = entity["obj"]
    kind = entity["type"]
    if kind in ("dept", "person", "number"):
        visible = [n for n in o["numbers"] if can_see(n)]
        hidden = len(o["numbers"]) - len(visible)
        sort = (o.get("kana") or o.get("name") or "")
    else:
        visible, hidden = [], 0
        sort = getattr(o, "name", "")
    seen, uniq = set(), []
    for r in reasons:
        if r not in seen:
            seen.add(r)
            uniq.append(r)
    return {"type": kind, "obj": o, "score": score, "numbers": visible, "hidden": hidden,
            "reasons": uniq, "highlight": set(highlight), "sort": sort}


def lookup(number, can_see, include_devices=False):
    """番号から逆引き。完全一致→末尾一致→過去の使用 の順で返す"""
    nq = norm_number(number)
    out = {"exact": [], "partial": [], "duty": [], "contact": [], "devices": [], "past": []}
    if len(nq) < 2:
        return out
    idx = get_index()
    depts, people = idx["depts"], idx["people"]

    def owner(n):
        p = people.get(n["person_id"]) if n["person_id"] else None
        d = depts.get(n["department_id"]) if n["department_id"] else (p.get("dept") if p else None)
        return {"number": n, "person": p, "dept": d}

    current_ids = set()
    for n in idx["data"]["numbers"]:
        if not can_see(n):
            continue
        nn = n["number_norm"]
        current_ids.add(nn)
        if nn == nq:
            out["exact"].append(owner(n))
        elif len(nq) >= 3 and len(nn) >= 3 and (nn.endswith(nq) or nq.endswith(nn)):
            out["partial"].append(owner(n))
    for t in DutyType.select().where(DutyType.active == True):  # noqa: E712
        if t.shared_number and norm_number(t.shared_number) == nq and can_see({"visibility": t.visibility}):
            out["duty"].append(t)
    for e in (ContactEntry.select(ContactEntry, ContactGroup).join(ContactGroup)
              .where(ContactGroup.active == True)):  # noqa: E712
        if nq in (norm_number(e.number), norm_number(e.number2)) and can_see({"visibility": e.group.visibility}):
            out["contact"].append(e)
    if include_devices:
        out["devices"] = [d for d in Device.select() if norm_number(d.number) == nq]
    if not out["exact"] and not out["duty"]:
        # 過去のスナップショットで使われていた番号か（番号変更・廃止後の問い合わせ対策）
        for snap in Snapshot.select().order_by(Snapshot.date.desc()).limit(24):
            data = json.loads(snap.data)
            sd = {d["id"]: d for d in data["departments"]}
            sp = {p["id"]: p for p in data["people"]}
            for n in data["numbers"]:
                if n["number_norm"] == nq and can_see(n):
                    p = sp.get(n["person_id"]) if n["person_id"] else None
                    d = sd.get(n["department_id"]) if n["department_id"] else (
                        sd.get(p["department_id"]) if p else None)
                    who = " ".join(x for x in [d["name"] if d else "", p["name"] if p else "", n["label"]] if x)
                    if not any(x["who"] == who for x in out["past"]):
                        out["past"].append({"date": snap.date, "who": who})
            if out["past"]:
                break
    return out
