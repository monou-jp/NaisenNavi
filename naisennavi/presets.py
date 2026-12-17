# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""初期データ（印刷レイアウト・同義語・休日サンプル）

休日はサンプルです。祝日は法改正・政令で変わることがあるため、
導入時・年度ごとに内閣府の公表内容で確認し、休日マスタで修正してください。
"""
import datetime
import json

from .models import Holiday, PrintLayout, Synonym

PRINT_LAYOUTS = [
    dict(name="A4 内線表（部署・2段組）", paper="A4P", columns=2, font_size="9", group_by="department",
         sort_by="order", fields=["label", "kind", "number"], kinds=["ext", "phs", "direct", "fax"],
         scope="dept", max_visibility="internal", title="内線表", sort_order=10),
    dict(name="A3 内線・PHS 一覧（建物別・4段組）", paper="A3L", columns=4, font_size="8.5",
         group_by="building", sort_by="order", fields=["dept", "label", "person", "kind", "number"],
         kinds=[], scope="all", max_visibility="internal", title="内線・PHS 一覧", sort_order=20),
    dict(name="医師・管理職 院内携帯一覧（限定）", paper="A4P", columns=2, font_size="9",
         group_by="department", sort_by="order", fields=["person", "title", "kind", "number"],
         kinds=["smart", "phs", "mobile"], scope="people", max_visibility="restricted",
         title="院内携帯・PHS 一覧（取扱注意）", sort_order=30),
    dict(name="ポケット内線表（名札裏 86×54mm）", paper="pocket", columns=2, font_size="5.5",
         group_by="none", sort_by="order", fields=["dept_short", "number"], kinds=["ext", "phs"],
         scope="dept", max_visibility="internal", title="内線", pocket_w_mm=86, pocket_h_mm=54,
         sort_order=40),
    dict(name="五十音順 部署索引（A4・3段組）", paper="A4P", columns=3, font_size="8.5", group_by="none",
         sort_by="kana", fields=["dept", "place", "number"], kinds=["ext"], scope="dept",
         max_visibility="internal", title="部署索引（五十音順）", sort_order=50),
    dict(name="外部向け 窓口一覧", paper="A4P", columns=1, font_size="11", group_by="none",
         sort_by="order", fields=["dept", "label", "kind", "number"], kinds=[], scope="dept",
         max_visibility="public", title="電話番号のご案内", sort_order=60),
]

SYNONYMS = [
    "給与,給料,賞与,ボーナス,源泉徴収,年末調整",
    "診断書,文書,証明書,意見書,保険会社の書類",
    "駐車場,パーキング,駐車券,駐車料金",
    "忘れ物,落とし物,遺失物",
    "パソコン,PC,電子カルテ,ネットワーク,システム,プリンタ,ログイン",
    "支払い,会計,請求書,領収書,未収金",
    "面会,お見舞い,面会受付",
    "入院,入院受付,入院案内,ベッドコントロール",
    "退院,転院,地域連携,紹介状",
    "食事,給食,栄養,配膳",
    "シーツ,リネン,寝具,清掃",
    "故障,修理,営繕,施設,電気,水漏れ,空調",
    "苦情,ご意見,相談窓口,患者相談",
]

# 祝日サンプル（要確認）。年末年始は病院独自の休診日の例
HOLIDAYS_SAMPLE = [
    ("2026-01-01", "元日"), ("2026-01-12", "成人の日"), ("2026-02-11", "建国記念の日"),
    ("2026-02-23", "天皇誕生日"), ("2026-03-20", "春分の日"), ("2026-04-29", "昭和の日"),
    ("2026-05-03", "憲法記念日"), ("2026-05-04", "みどりの日"), ("2026-05-05", "こどもの日"),
    ("2026-05-06", "振替休日"), ("2026-07-20", "海の日"), ("2026-08-11", "山の日"),
    ("2026-09-21", "敬老の日"), ("2026-09-22", "国民の休日"), ("2026-09-23", "秋分の日"),
    ("2026-10-12", "スポーツの日"), ("2026-11-03", "文化の日"), ("2026-11-23", "勤労感謝の日"),
    ("2027-01-01", "元日"), ("2027-01-11", "成人の日"), ("2027-02-11", "建国記念の日"),
    ("2027-02-23", "天皇誕生日"), ("2027-03-21", "春分の日"), ("2027-03-22", "振替休日"),
    ("2027-04-29", "昭和の日"), ("2027-05-03", "憲法記念日"), ("2027-05-04", "みどりの日"),
    ("2027-05-05", "こどもの日"), ("2027-07-19", "海の日"), ("2027-08-11", "山の日"),
    ("2027-09-20", "敬老の日"), ("2027-09-23", "秋分の日"), ("2027-10-11", "スポーツの日"),
    ("2027-11-03", "文化の日"), ("2027-11-23", "勤労感謝の日"),
]
HOSPITAL_HOLIDAYS_SAMPLE = [
    ("2026-12-29", "年末休診"), ("2026-12-30", "年末休診"), ("2026-12-31", "年末休診"),
    ("2027-01-02", "年始休診"), ("2027-01-03", "年始休診"),
]


def install_defaults():
    if not PrintLayout.select().exists():
        for p in PRINT_LAYOUTS:
            p = dict(p)
            p["fields"] = json.dumps(p["fields"])
            p["kinds"] = json.dumps(p["kinds"])
            PrintLayout.create(**p)
    if not Synonym.select().exists():
        for s in SYNONYMS:
            Synonym.create(words=s, note="初期値（サンプル）")
    if not Holiday.select().exists():
        for d, name in HOLIDAYS_SAMPLE:
            Holiday.create(date=datetime.date.fromisoformat(d), name=name, kind="national")
        for d, name in HOSPITAL_HOLIDAYS_SAMPLE:
            Holiday.create(date=datetime.date.fromisoformat(d), name=name, kind="hospital")
