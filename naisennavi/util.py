# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""共通ユーティリティ（正規化・日付・かな変換など）"""
import datetime
import re
import unicodedata

_DIGITS = re.compile(r"\d+")


def now():
    return datetime.datetime.now().replace(microsecond=0)


def today():
    return datetime.date.today()


def parse_date(value, default=None):
    """'2026-11-01' / '2026/11/1' / '20261101' を date に。失敗時は default"""
    if value is None:
        return default
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    s = unicodedata.normalize("NFKC", str(value)).strip()
    if not s:
        return default
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%Y.%m.%d"):
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return default


def parse_time(value, default=datetime.time(0, 0)):
    s = unicodedata.normalize("NFKC", str(value or "")).strip()
    m = re.match(r"^(\d{1,2}):(\d{2})$", s)
    if not m:
        return default
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        return default
    return datetime.time(h, mi)


def to_hiragana(s):
    out = []
    for ch in s:
        code = ord(ch)
        if 0x30A1 <= code <= 0x30F6:
            out.append(chr(code - 0x60))
        else:
            out.append(ch)
    return "".join(out)


def norm_text(s):
    """検索用の正規化：全角半角統一・小文字・カタカナ→ひらがな・空白除去"""
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", str(s)).lower()
    s = to_hiragana(s)
    s = re.sub(r"[\s　・･]+", "", s)
    return s


def norm_number(s):
    """番号の正規化：数字のみ残す（+81 は 0 に寄せる）"""
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", str(s)).strip()
    if s.startswith("+81"):
        s = "0" + s[3:]
    return "".join(_DIGITS.findall(s))


def looks_like_number(q):
    q = unicodedata.normalize("NFKC", q or "").strip()
    return bool(q) and bool(re.fullmatch(r"[\d\-\s()+#*]+", q)) and any(c.isdigit() for c in q)


def split_keywords(s):
    """キーワード欄（改行・読点・カンマ・スラッシュ区切り）をリストに"""
    if not s:
        return []
    parts = re.split(r"[\n\r,、，/／;；]+", unicodedata.normalize("NFKC", s))
    return [p.strip() for p in parts if p.strip()]


def wareki(d):
    """表示用の和暦（令和のみ対応。それ以前は西暦）"""
    if d >= datetime.date(2019, 5, 1):
        y = d.year - 2018
        return f"令和{'元' if y == 1 else y}年{d.month}月{d.day}日"
    return f"{d.year}年{d.month}月{d.day}日"


WEEKDAYS_JA = "月火水木金土日"


def fmt_date_ja(d):
    if not d:
        return ""
    return f"{d.year}/{d.month:02d}/{d.day:02d}({WEEKDAYS_JA[d.weekday()]})"


def to_int(v, default=0):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return default


def truthy(v):
    return str(v).strip().lower() in ("1", "true", "on", "yes", "y", "○", "〇", "はい")
