# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""CSV インポート／エクスポート

電話帳CSVは「1行＝1番号」の Excel 内線表に近い形。番号を持たない部署・個人も1行で表せる。
文字コードは UTF-8(BOM付)／Shift_JIS(CP932) を自動判別して読み込む。
"""
import csv
import io
import re

from . import settings
from .models import Department, Person, PhoneNumber
from .util import norm_number, norm_text, parse_date, split_keywords, to_int, truthy

DIRECTORY_COLUMNS = [
    "ID", "区分", "部署コード", "部署名", "部署略称", "部署ふりがな", "上位部署コード", "建物", "フロア",
    "場所補足", "部署キーワード", "外部窓口", "部署並び順", "職員番号", "氏名", "氏名ふりがな", "役職",
    "個人キーワード", "用途", "種別", "番号", "公開範囲", "並び順", "備考", "削除",
]

KIND_ALIASES = {
    "内線": "ext", "ext": "ext", "phs": "phs", "ピッチ": "phs", "pーちゃん": "phs",
    "院内スマホ": "smart", "スマホ": "smart", "院内携帯": "smart", "smart": "smart", "iphone": "smart",
    "直通": "direct", "直通外線": "direct", "外線": "direct", "direct": "direct",
    "fax": "fax", "ファックス": "fax", "ファクス": "fax",
    "代表": "rep", "rep": "rep", "業務携帯": "mobile", "携帯": "mobile", "mobile": "mobile",
    "その他": "other", "other": "other",
}
VIS_ALIASES = {
    "外部案内可": "public", "外部": "public", "公開": "public", "public": "public",
    "院内": "internal", "院内限定": "internal", "internal": "internal", "": "internal",
    "限定": "restricted", "非公開": "restricted", "restricted": "restricted", "制限": "restricted",
}


def decode(raw):
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


# Excel 等で数式として解釈される先頭文字（CSVインジェクション対策）
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_PHONE_LIKE = re.compile(r"^[+\-]?[\d\-\s()#*]+$")


def _cell_out(v):
    """出力用：数式として実行されうる値の先頭に ' を付ける（電話番号・負の数はそのまま）"""
    if v is None:
        return ""
    if isinstance(v, str) and v.startswith(_FORMULA_START) and not _PHONE_LIKE.match(v):
        return "'" + v
    return v


def _cell_in(v):
    """入力用：_cell_out で付けた ' を外す（往復で値が変わらないように）"""
    v = (v or "").strip()
    if v.startswith("'") and v[1:].startswith(_FORMULA_START):
        return v[1:]
    return v


def read_rows(raw):
    text = decode(raw)
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    for r in reader:
        rows.append({(k or "").strip(): _cell_in(v) for k, v in r.items() if k})
    return rows, [h.strip() for h in (reader.fieldnames or [])]


def to_csv_bytes(header, rows, encoding="utf-8-sig"):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    for r in rows:
        w.writerow([_cell_out(v) for v in r])
    return buf.getvalue().encode(encoding, errors="replace")


def kind_code(v):
    key = norm_text(v)
    labels = {norm_text(lbl): code for code, lbl in settings.kind_labels().items()}
    if key in labels:
        return labels[key]
    for alias, code in KIND_ALIASES.items():
        if norm_text(alias) == key:
            return code
    return v or "ext"


def vis_code(v):
    key = (v or "").strip()
    if key in VIS_ALIASES:
        return VIS_ALIASES[key]
    for code, lbl in settings.VISIBILITY.items():
        if lbl == key:
            return code
    return key


# ------------------------------------------------------------------ 電話帳CSV
def export_directory(include_inactive=False):
    labels = settings.kind_labels()
    out = []
    q = PhoneNumber.select()
    if not include_inactive:
        q = q.where(PhoneNumber.active == True)  # noqa: E712
    used_depts, used_people = set(), set()
    for n in q.order_by(PhoneNumber.sort_order, PhoneNumber.id):
        p = n.person if n.person_id else None
        d = n.department if n.department_id else (p.department if p and p.department_id else None)
        if p:
            used_people.add(p.id)
        elif d:
            used_depts.add(d.id)
        out.append(_dir_row(n, d, p, labels))
    for d in Department.select().where(Department.active == True):  # noqa: E712
        if d.id not in used_depts:
            out.append(_dir_row(None, d, None, labels))
    for p in Person.select().where(Person.active == True):  # noqa: E712
        if p.id not in used_people:
            out.append(_dir_row(None, p.department if p.department_id else None, p, labels))

    def sk(r):
        return (to_int(r[12], 999), r[2], 0 if r[1] == "部署" else 1, r[13], to_int(r[22], 999))
    out.sort(key=sk)
    return to_csv_bytes(DIRECTORY_COLUMNS, out)


def _dir_row(n, d, p, labels):
    kind = "個人" if p else ("部署" if d else "その他")
    return [
        n.id if n else "", kind,
        d.code if d else "", d.name if d else "", d.short_name if d else "", d.kana if d else "",
        d.parent.code if d and d.parent_id else "", d.building if d else "", d.floor if d else "",
        d.room if d else "", d.keywords.replace("\n", "、") if d else "",
        "1" if d and d.is_window else "", d.sort_order if d else "",
        p.staff_no if p else "", p.name if p else "", p.kana if p else "", p.title if p else "",
        p.keywords.replace("\n", "、") if p else "",
        n.label if n else "", labels.get(n.kind, n.kind) if n else "", n.number if n else "",
        settings.VISIBILITY.get(n.visibility, n.visibility) if n else "",
        n.sort_order if n else "", n.note if n else "",
        "" if (n is None or n.active) else "1",
    ]


def directory_ops(raw, replace_numbers=False, replace_people=False):
    """電話帳CSV → 操作リスト。(ops, warnings, row_count)"""
    rows, header = read_rows(raw)
    warnings = []
    if "番号" not in header and "部署コード" not in header and "職員番号" not in header:
        return [], ["電話帳CSVの見出し行が見つかりません（「部署コード」「番号」などの列が必要です）"], 0
    has = set(header).__contains__

    dept_fields, dept_parent, dept_order = {}, {}, []
    person_ops, number_ops = {}, []
    seen_numbers, seen_people = set(), set()
    auto_people = {}
    next_auto = _next_auto_staff_no()

    for i, r in enumerate(rows, 2):
        code = r.get("部署コード", "")
        if code and r.get("部署名") and code not in dept_fields:
            f = {"name": r["部署名"]}
            for col, key in [("部署略称", "short_name"), ("部署ふりがな", "kana"), ("建物", "building"),
                             ("フロア", "floor"), ("場所補足", "room"), ("部署キーワード", "keywords")]:
                if has(col):
                    f[key] = r.get(col, "")
            if "keywords" in f:
                f["keywords"] = "\n".join(split_keywords(f["keywords"]))
            if has("外部窓口"):
                f["is_window"] = truthy(r.get("外部窓口"))
            if has("部署並び順") and r.get("部署並び順"):
                f["sort_order"] = to_int(r["部署並び順"], 100)
            f["active"] = True
            dept_fields[code] = f
            dept_order.append(code)
            if has("上位部署コード"):
                dept_parent[code] = r.get("上位部署コード", "")
        elif code and code not in dept_fields and not Department.get_or_none(Department.code == code):
            warnings.append(f"{i}行目: 部署コード「{code}」が未登録で部署名もありません")

        staff_no = r.get("職員番号", "")
        name = r.get("氏名", "")
        if name and not staff_no:
            key = (code, name)
            if key in auto_people:
                staff_no = auto_people[key]
            else:
                existing = Person.select().where(Person.name == name)
                if code:
                    dept = Department.get_or_none(Department.code == code)
                    existing = existing.where(Person.department == dept) if dept else existing.where(False)
                ex = existing.first()
                if ex:
                    staff_no = ex.staff_no
                else:
                    staff_no = f"P{next_auto:05d}"
                    next_auto += 1
                    warnings.append(f"{i}行目: 職員番号が空のため「{staff_no}」を自動採番しました（{name}）")
                auto_people[key] = staff_no
        if staff_no and staff_no not in person_ops and (name or Person.get_or_none(Person.staff_no == staff_no)):
            f = {}
            if name:
                f["name"] = name
            for col, key in [("氏名ふりがな", "kana"), ("役職", "title"), ("個人キーワード", "keywords")]:
                if has(col):
                    f[key] = r.get(col, "")
            if "keywords" in f:
                f["keywords"] = "\n".join(split_keywords(f["keywords"]))
            if has("部署コード"):
                f["department_code"] = code
            f["active"] = True
            person_ops[staff_no] = f
            seen_people.add(staff_no)

        number = r.get("番号", "")
        delete = truthy(r.get("削除", ""))
        if not number:
            continue
        kind = kind_code(r.get("種別", ""))
        if kind not in settings.DEFAULT_KINDS:
            warnings.append(f"{i}行目: 種別「{r.get('種別')}」を判別できません")
        vis = vis_code(r.get("公開範囲", ""))
        owner = {"department_code": "" if staff_no else code, "person_staff_no": staff_no}
        fields = {"number": number, "kind": kind, "visibility": vis, "label": r.get("用途", ""),
                  **owner}
        if has("並び順") and r.get("並び順"):
            fields["sort_order"] = to_int(r["並び順"], 100)
        if has("備考"):
            fields["note"] = r.get("備考", "")
        rid = to_int(r.get("ID"), 0)
        key = {"id": rid} if rid else {"match": {"number": number, "kind": kind, **owner}}
        if delete:
            number_ops.append({"op": "deactivate", "model": "number", "key": key})
        else:
            fields["active"] = True
            number_ops.append({"op": "upsert", "model": "number", "key": key, "fields": fields})
            if rid:
                seen_numbers.add(rid)
            else:
                seen_numbers.add(("m", norm_number(number), kind, owner["department_code"], owner["person_staff_no"]))

    ops = []
    for code in dept_order:
        ops.append({"op": "upsert", "model": "department", "key": {"code": code}, "fields": dept_fields[code]})
    for code, parent in dept_parent.items():
        ops.append({"op": "upsert", "model": "department", "key": {"code": code},
                    "fields": {"parent_code": parent}})
    for no, f in person_ops.items():
        ops.append({"op": "upsert", "model": "person", "key": {"staff_no": no}, "fields": f})
    ops.extend(number_ops)

    if replace_numbers:
        for n in PhoneNumber.select().where(PhoneNumber.active == True):  # noqa: E712
            mkey = ("m", n.number_norm, n.kind,
                    "" if n.person_id else (n.department.code if n.department_id else ""),
                    n.person.staff_no if n.person_id else "")
            if n.id not in seen_numbers and mkey not in seen_numbers:
                ops.append({"op": "deactivate", "model": "number", "key": {"id": n.id}})
    if replace_people:
        for p in Person.select().where(Person.active == True):  # noqa: E712
            if p.staff_no not in seen_people:
                ops.append({"op": "deactivate", "model": "person", "key": {"id": p.id}})
    return ops, warnings, len(rows)


def _next_auto_staff_no():
    mx = 0
    for p in Person.select(Person.staff_no).where(Person.staff_no.startswith("P")):
        mx = max(mx, to_int(p.staff_no[1:], 0))
    return mx + 1


def parse_date_cell(v):
    return parse_date(v)
