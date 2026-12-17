# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""デモ用ダミーデータ（架空の『さくら台総合病院』）

番号・人物・病院名はすべて架空です。外線番号は実在しない 0000- から始まる形式にしています。
"""
import datetime
import json
import random

from . import engine, settings
from .auth import hash_password
from .models import (
    ALL_MODELS, ChangeSet, ContactEntry, ContactGroup, Department, Device, DeviceEvent,
    DutyAssignment, DutyType, Person, User, db,
)
from .presets import install_defaults
from .util import now, today

DEMO_USERS = [
    ("admin", "総務課 井上（管理者）", "admin", None, "demo-admin1"),
    ("operator", "総合案内 交換台", "operator", None, "demo-oper1"),
    ("editor", "3階病棟 西村（更新担当）", "editor", "W3", "demo-edit1"),
    ("staff", "一般職員", "viewer", None, "demo-staff1"),
]

# code, name, short, kana, parent, building, floor, room, keywords, description, window, sort
DEPTS = [
    ("INFO", "総合案内・代表", "代表", "そうごうあんない", "", "本館", "1F", "正面玄関", "代表電話,初診,受診案内,診療時間,道案内", "代表電話の受付・院内案内", True, 1),
    ("IJI", "医事課", "医事", "いじか", "ADM", "本館", "1F", "受付・会計窓口", "会計,診療費,保険証,マイナ保険証,診断書,文書料,未収金,公費,診療明細", "受付・会計・文書受付", True, 10),
    ("RENKEI", "地域医療連携室", "連携室", "ちいきいりょうれんけいしつ", "", "本館", "1F", "患者支援センター内", "紹介,逆紹介,紹介状,転院,退院支援,医療相談,返書,介護保険", "医療機関からの紹介受付・退院支援", True, 11),
    ("SOUDAN", "患者相談窓口", "相談窓口", "かんじゃそうだんまどぐち", "", "本館", "1F", "患者支援センター内", "苦情,ご意見,医療安全相談,セカンドオピニオン", "", True, 12),
    ("KENSHIN", "健診センター", "健診", "けんしんせんたー", "", "南館", "1F", "", "健康診断,人間ドック,健診予約,特定健診,企業健診", "", True, 13),
    ("GAIRAI", "外来", "外来", "がいらい", "", "本館", "1F", "", "", "", False, 20),
    ("G-NAI", "内科外来", "内科外来", "ないかがいらい", "GAIRAI", "本館", "1F", "Aブロック", "", "", False, 21),
    ("G-GE", "外科外来", "外科外来", "げかがいらい", "GAIRAI", "本館", "1F", "Bブロック", "", "", False, 22),
    ("G-SEI", "整形外科外来", "整形外来", "せいけいげかがいらい", "GAIRAI", "本館", "1F", "Bブロック", "ギプス,装具", "", False, 23),
    ("G-SHO", "小児科外来", "小児外来", "しょうにかがいらい", "GAIRAI", "本館", "1F", "Cブロック", "予防接種,乳幼児健診", "", False, 24),
    ("ER", "救急外来", "救急", "きゅうきゅうがいらい", "GAIRAI", "本館", "1F", "救急入口", "救急,時間外受診,救急車,夜間受付,ホットライン", "時間外の受付も担当", False, 25),
    ("NURSE", "看護部", "看護部", "かんごぶ", "", "本館", "2F", "看護部長室", "看護師採用,実習,看護助手", "", False, 30),
    ("W3", "3階病棟（内科）", "3病棟", "さんかいびょうとう", "NURSE", "南館", "3F", "", "", "一般病棟 48床", False, 31),
    ("W4", "4階病棟（外科・整形外科）", "4病棟", "よんかいびょうとう", "NURSE", "南館", "4F", "", "", "一般病棟 48床", False, 32),
    ("W5", "5階病棟（地域包括ケア）", "5病棟", "ごかいびょうとう", "NURSE", "南館", "5F", "", "", "地域包括ケア病棟 40床", False, 33),
    ("HCU", "HCU", "HCU", "えいちしーゆー", "NURSE", "南館", "2F", "", "", "高度治療室 8床", False, 34),
    ("OPE", "手術室", "手術室", "しゅじゅつしつ", "NURSE", "南館", "2F", "", "手術予定,中材,滅菌", "", False, 35),
    ("KENSA", "臨床検査科", "検査", "りんしょうけんさか", "", "本館", "1F", "", "採血,検査結果,輸血,心電図,エコー", "", False, 40),
    ("HOSHA", "放射線科", "放射線", "ほうしゃせんか", "", "本館", "B1", "", "レントゲン,CT,MRI,画像CD,読影", "", False, 41),
    ("YAKU", "薬剤部", "薬局", "やくざいぶ", "", "本館", "1F", "", "薬の問い合わせ,持参薬,疑義照会,麻薬,院外処方", "", False, 42),
    ("REHA", "リハビリテーション科", "リハ", "りはびりてーしょんか", "", "南館", "1F", "", "理学療法,作業療法,言語療法,装具", "", False, 43),
    ("EIYO", "栄養管理科", "栄養", "えいようかんりか", "", "南館", "B1", "厨房", "食事,給食,配膳,禁食,食事変更,栄養指導,アレルギー食", "", False, 44),
    ("MEDIC", "医局", "医局", "いきょく", "", "本館", "3F", "", "医師への連絡,医師事務,カンファレンス", "", False, 50),
    ("INCHO", "院長室", "院長室", "いんちょうしつ", "", "本館", "3F", "", "秘書,取材,来客", "", False, 51),
    ("ADM", "事務部", "事務部", "じむぶ", "", "本館", "2F", "", "", "", False, 60),
    ("SOUMU", "総務課", "総務", "そうむか", "ADM", "本館", "2F", "", "給与,勤怠,職員証,職員駐車場,郵便,慶弔,院内電話帳,内線表,採用", "職員の勤怠・給与・庶務全般。内線表の管理担当", False, 61),
    ("KEIRI", "経理課", "経理", "けいりか", "ADM", "本館", "2F", "", "支払い,請求書,業者支払,物品購入,見積", "", False, 62),
    ("JOSYS", "情報システム課", "情シス", "じょうほうしすてむか", "ADM", "本館", "2F", "サーバ室隣", "電子カルテ,パソコン,PHS故障,院内スマホ,プリンタ,ネットワーク,パスワード,ID発行", "", False, 63),
    ("SHISETSU", "施設管理課", "施設", "しせつかんりか", "ADM", "南館", "B1", "中央監視室", "営繕,電気,空調,水漏れ,エレベーター,ゴミ,鍵,来客用駐車場", "", False, 64),
    ("KEIBI", "警備室", "警備", "けいびしつ", "", "本館", "1F", "夜間通用口", "夜間出入口,忘れ物,鍵の貸出,駐車場ゲート,不審者", "24時間常駐（委託）", False, 70),
    ("KANSEN", "感染対策室", "感染", "かんせんたいさくしつ", "", "本館", "2F", "", "感染,針刺し,ワクチン,職員の発熱", "", False, 80),
    ("ANZEN", "医療安全管理室", "医療安全", "いりょうあんぜんかんりしつ", "", "本館", "2F", "", "インシデント,医療事故,転倒", "", False, 81),
    ("BAITEN", "売店（委託）", "売店", "ばいてん", "", "本館", "1F", "", "おむつ,日用品,お弁当", "営業 7:30〜19:00", False, 90),
]

# 部署の番号: code, label, kind, number, visibility
DEPT_NUMBERS = [
    ("INFO", "代表電話", "rep", "0000-00-1000", "public"), ("INFO", "代表FAX", "fax", "0000-00-2000", "public"),
    ("INFO", "総合案内", "ext", "1000", "internal"),
    ("IJI", "受付", "ext", "1101", "internal"), ("IJI", "会計", "ext", "1102", "internal"),
    ("IJI", "文書窓口（診断書）", "ext", "1103", "internal"), ("IJI", "医事課 直通", "direct", "0000-00-1100", "public"),
    ("RENKEI", "連携室", "ext", "1201", "internal"), ("RENKEI", "連携室 直通（医療機関専用）", "direct", "0000-00-1200", "public"),
    ("RENKEI", "連携室 FAX", "fax", "0000-00-2200", "public"),
    ("SOUDAN", "相談窓口", "ext", "1210", "internal"),
    ("GAIRAI", "外来受付（共通）", "ext", "1300", "internal"),
    ("G-NAI", "内科外来", "ext", "1301", "internal"), ("G-GE", "外科外来", "ext", "1311", "internal"),
    ("G-SEI", "整形外科外来", "ext", "1321", "internal"), ("G-SHO", "小児科外来", "ext", "1331", "internal"),
    ("ER", "救急外来", "ext", "1341", "internal"), ("ER", "救急隊ホットライン", "direct", "0000-00-1999", "restricted"),
    ("ER", "救急外来 PHS", "phs", "7342", "internal"),
    ("NURSE", "看護部", "ext", "2501", "internal"),
    ("W3", "ナースステーション", "ext", "3301", "internal"), ("W3", "師長室", "ext", "3302", "internal"),
    ("W3", "リーダーPHS", "phs", "7330", "internal"),
    ("W4", "ナースステーション", "ext", "3401", "internal"), ("W4", "師長室", "ext", "3402", "internal"),
    ("W4", "リーダーPHS", "phs", "7340", "internal"),
    ("W5", "ナースステーション", "ext", "3501", "internal"), ("W5", "リーダーPHS", "phs", "7350", "internal"),
    ("HCU", "HCU", "ext", "3201", "internal"), ("HCU", "リーダーPHS", "phs", "7320", "internal"),
    ("OPE", "手術室", "ext", "3210", "internal"), ("OPE", "中央材料室", "ext", "3211", "internal"),
    ("KENSA", "検査室", "ext", "1401", "internal"), ("KENSA", "採血室", "ext", "1402", "internal"),
    ("KENSA", "輸血・夜間検査 PHS", "phs", "7401", "internal"),
    ("HOSHA", "受付", "ext", "1501", "internal"), ("HOSHA", "CT室", "ext", "1502", "internal"),
    ("HOSHA", "MRI室", "ext", "1503", "internal"),
    ("YAKU", "調剤室", "ext", "1601", "internal"), ("YAKU", "DI室（医薬品情報）", "ext", "1602", "internal"),
    ("REHA", "リハビリ室", "ext", "1701", "internal"),
    ("EIYO", "栄養管理科", "ext", "2701", "internal"), ("EIYO", "厨房", "ext", "2702", "internal"),
    ("MEDIC", "医局", "ext", "2801", "internal"), ("MEDIC", "医師事務作業補助室", "ext", "2802", "internal"),
    ("INCHO", "院長秘書", "ext", "2001", "internal"),
    ("ADM", "事務部長室", "ext", "2100", "internal"),
    ("SOUMU", "総務課", "ext", "2101", "internal"), ("SOUMU", "給与・勤怠担当", "ext", "2102", "internal"),
    ("SOUMU", "総務課 FAX", "fax", "0000-00-2100", "internal"),
    ("KEIRI", "経理課", "ext", "2111", "internal"),
    ("JOSYS", "情報システム課", "ext", "2301", "internal"), ("JOSYS", "障害受付 PHS", "phs", "7300", "internal"),
    ("SHISETSU", "施設管理課", "ext", "2401", "internal"), ("SHISETSU", "中央監視室", "ext", "2499", "internal"),
    ("KEIBI", "警備室", "ext", "1999", "internal"), ("KEIBI", "警備 PHS", "phs", "7999", "internal"),
    ("KANSEN", "感染対策室", "ext", "2601", "internal"), ("ANZEN", "医療安全管理室", "ext", "2602", "internal"),
    ("BAITEN", "売店", "ext", "1901", "internal"),
]

# staff_no, name, kana, title, dept, keywords, [(label, kind, number, visibility)]
PEOPLE = [
    ("D001", "桜井 健一", "さくらい けんいち", "院長", "INCHO", "", [("院内スマホ", "smart", "8001", "restricted")]),
    ("D002", "高田 美和", "たかだ みわ", "副院長・内科部長", "MEDIC", "", [("院内スマホ", "smart", "8002", "restricted")]),
    ("D003", "森本 拓也", "もりもと たくや", "外科部長", "MEDIC", "", [("院内スマホ", "smart", "8003", "restricted")]),
    ("D004", "吉川 直樹", "よしかわ なおき", "整形外科部長", "MEDIC", "", [("院内スマホ", "smart", "8004", "restricted")]),
    ("D005", "中野 彩", "なかの あや", "小児科医長", "MEDIC", "", [("院内スマホ", "smart", "8005", "restricted")]),
    ("D006", "松井 亮", "まつい りょう", "内科医員", "MEDIC", "", [("院内PHS", "phs", "7006", "internal")]),
    ("D007", "石田 恵", "いしだ めぐみ", "麻酔科医長", "MEDIC", "", [("院内スマホ", "smart", "8007", "restricted")]),
    ("D008", "原田 誠", "はらだ まこと", "放射線科医長", "MEDIC", "読影", [("院内PHS", "phs", "7008", "internal")]),
    ("N001", "岡本 由美子", "おかもと ゆみこ", "看護部長", "NURSE", "", [("院内スマホ", "smart", "8101", "restricted")]),
    ("N002", "西村 香織", "にしむら かおり", "看護師長", "W3", "", [("師長PHS", "phs", "7331", "internal")]),
    ("N003", "小林 智子", "こばやし ともこ", "看護師長", "W4", "", [("師長PHS", "phs", "7341", "internal")]),
    ("N004", "山口 真理", "やまぐち まり", "看護師長", "W5", "", [("師長PHS", "phs", "7351", "internal")]),
    ("N005", "藤田 舞", "ふじた まい", "看護師長", "HCU", "", [("師長PHS", "phs", "7321", "internal")]),
    ("A001", "田中 浩二", "たなか こうじ", "事務部長", "ADM", "", [("院内スマホ", "smart", "8201", "restricted")]),
    ("A002", "井上 さやか", "いのうえ さやか", "総務課長", "SOUMU", "院内電話帳,内線表", [("院内スマホ", "smart", "8202", "restricted")]),
    ("A003", "加藤 大輔", "かとう だいすけ", "医事課長", "IJI", "", [("院内PHS", "phs", "7103", "internal")]),
    ("A004", "村上 翔", "むらかみ しょう", "主任", "JOSYS", "電子カルテ障害,サーバ", [("院内PHS", "phs", "7302", "internal")]),
    ("A005", "清水 隆", "しみず たかし", "施設管理課長", "SHISETSU", "", [("院内PHS", "phs", "7402", "internal")]),
    ("P001", "山本 純一", "やまもと じゅんいち", "薬剤部長", "YAKU", "", [("院内PHS", "phs", "7601", "internal")]),
    ("S001", "佐々木 健", "ささき けん", "室長（医療ソーシャルワーカー）", "RENKEI", "医療費の相談,生活保護", [("院内PHS", "phs", "7201", "internal")]),
]

# code, name, category, shared_number, time_note, visibility, 担当者候補
DUTIES = [
    ("NAI", "内科当直", "night", "7001", "17:15〜翌8:30（休日は8:30〜翌8:30）", "internal", ["D002", "D006", "D008"]),
    ("GE", "外科当直", "night", "7002", "17:15〜翌8:30", "internal", ["D003", "D004", "D007"]),
    ("SEI", "整形外科オンコール", "oncall", "", "夜間・休日", "restricted", ["D004"]),
    ("SHO", "小児科オンコール", "oncall", "", "夜間・休日", "restricted", ["D005"]),
    ("KANRI", "看護管理当直（当直師長）", "night", "7010", "17:00〜翌9:00", "internal", ["N002", "N003", "N004", "N005"]),
    ("JIMU", "事務当直", "night", "7020", "17:15〜翌8:30", "internal", ["@委託 守口", "@委託 平野", "@委託 大西"]),
    ("SYS", "電子カルテ障害当番", "oncall", "7300", "夜間・休日（電話のみ）", "internal", ["A004", "@情シス 岡田"]),
]


def reset(seed=True):
    db.connect(reuse_if_open=True)
    db.drop_tables(ALL_MODELS, safe=True)
    db.create_tables(ALL_MODELS, safe=True)
    settings.clear_cache()
    if seed:
        populate()
    settings.set("last_demo_reset", now().isoformat())


def populate():
    random.seed(20261020)
    settings.set("setup_done", "1")
    settings.set("hospital_name", "さくら台総合病院（デモ）")
    settings.set("hospital_short", "さくら台病院")
    settings.set("guest_access", "0")
    settings.set("print_footer", "番号の変更は総務課（内線 2101）まで")
    settings.set("public_note", "受付時間：平日 8:30〜17:15（土日祝・年末年始を除く）。救急の方は代表電話へ。")
    install_defaults()

    t = today()
    # ---------------- 基本データ（90日前に登録したことにする）
    ops = []
    for (code, name, short, kana, parent, bld, fl, room, kw, desc, win, sort) in DEPTS:
        ops.append({"op": "upsert", "model": "department", "key": {"code": code}, "fields": {
            "name": name, "short_name": short, "kana": kana, "building": bld, "floor": fl, "room": room,
            "keywords": kw.replace(",", "\n"), "description": desc, "is_window": win, "sort_order": sort}})
    for (code, *_rest) in DEPTS:
        parent = _rest[3]
        if parent:
            ops.append({"op": "upsert", "model": "department", "key": {"code": code},
                        "fields": {"parent_code": parent}})
    for i, (code, label, kind, number, vis) in enumerate(DEPT_NUMBERS):
        ops.append({"op": "upsert", "model": "number", "key": {}, "fields": {
            "department_code": code, "label": label, "kind": kind, "number": number,
            "visibility": vis, "sort_order": 10 + i}})
    for i, (no, name, kana, title, dept, kw, nums) in enumerate(PEOPLE):
        ops.append({"op": "upsert", "model": "person", "key": {"staff_no": no}, "fields": {
            "name": name, "kana": kana, "title": title, "department_code": dept,
            "keywords": kw.replace(",", "\n"), "sort_order": 10 + i}})
        for label, kind, number, vis in nums:
            ops.append({"op": "upsert", "model": "number", "key": {}, "fields": {
                "person_staff_no": no, "label": label, "kind": kind, "number": number, "visibility": vis}})
    # 部署にも個人にも属さない番号
    ops.append({"op": "upsert", "model": "number", "key": {}, "fields": {
        "label": "院内一斉放送", "kind": "ext", "number": "9000", "visibility": "internal",
        "note": "放送後に用件を話す"}})

    admin = None
    cs = engine.submit("初期データ登録（Excel内線表から移行）", ops, t - datetime.timedelta(days=90),
                       source="csv")
    _backdate(cs, t - datetime.timedelta(days=90))
    engine.save_snapshot(t - datetime.timedelta(days=90))

    # ---------------- ユーザー
    for username, display, role, dept_code, pw in DEMO_USERS:
        u = User.create(username=username, display_name=display, role=role,
                        password_hash=hash_password(pw),
                        department=Department.get(Department.code == dept_code) if dept_code else None)
        if role == "admin":
            admin = u
    editor = User.get(User.username == "editor")

    # ---------------- 過去の変更（30日前に適用済み）
    past = t - datetime.timedelta(days=30)
    cs = engine.submit("健診センター 予約専用ダイヤル新設", [
        {"op": "upsert", "model": "number", "key": {}, "fields": {
            "department_code": "KENSHIN", "label": "健診予約（直通）", "kind": "direct",
            "number": "0000-00-1800", "visibility": "public", "sort_order": 1}},
        {"op": "upsert", "model": "number", "key": {}, "fields": {
            "department_code": "KENSHIN", "label": "健診センター", "kind": "ext",
            "number": "1801", "visibility": "internal", "sort_order": 2}},
    ], past, user=admin)
    _backdate(cs, past)
    engine.save_snapshot(past)

    # ---------------- 予定変更（来月1日）
    nm = engine.next_month_first()
    renkei_ext = Department.get(Department.code == "RENKEI").numbers.where(
        engine.PhoneNumber.number == "1201").get()
    engine.submit("地域医療連携室 2階へ移転・内線変更", [
        {"op": "upsert", "model": "department", "key": {"code": "RENKEI"},
         "fields": {"floor": "2F", "room": "旧会議室A"}},
        {"op": "upsert", "model": "number", "key": {"id": renkei_ext.id}, "fields": {"number": "2201"}},
    ], nm, user=admin, note="移転工事完了後に切替。旧番号1201は1か月間転送")
    matsui = Person.get(Person.staff_no == "D006")
    engine.submit("人事異動（医師の着任・退職）", [
        {"op": "deactivate", "model": "person", "key": {"id": matsui.id}},
        {"op": "upsert", "model": "person", "key": {"staff_no": "D009"}, "fields": {
            "name": "新井 悠斗", "kana": "あらい ゆうと", "title": "内科医員", "department_code": "MEDIC",
            "sort_order": 16}},
        {"op": "upsert", "model": "number", "key": {}, "fields": {
            "person_staff_no": "D009", "label": "院内PHS", "kind": "phs", "number": "7006",
            "visibility": "internal"}},
    ], nm, user=admin, source="csv")
    engine.submit("4階病棟 診療科追加に伴う名称変更", [
        {"op": "upsert", "model": "department", "key": {"code": "W4"},
         "fields": {"name": "4階病棟（外科・整形外科・泌尿器科）"}},
    ], nm + datetime.timedelta(days=14), user=admin)
    leader = Department.get(Department.code == "W3").numbers.where(engine.PhoneNumber.number == "7330").get()
    engine.submit("3階病棟 リーダーPHSの番号変更（端末交換のため）", [
        {"op": "upsert", "model": "number", "key": {"id": leader.id}, "fields": {"number": "7333"}},
    ], nm, user=editor, source="request", needs_approval=True, note="故障端末の交換で番号が変わります")

    # ---------------- 当直・オンコール
    for i, (code, name, cat, shared, tnote, vis, cands) in enumerate(DUTIES):
        dt = DutyType.create(code=code, name=name, category=cat, shared_number=shared,
                             time_note=tnote, visibility=vis, sort_order=10 + i)
        for k, delta in enumerate(range(-14, 32)):
            c = cands[(k + i) % len(cands)]
            d = t + datetime.timedelta(days=delta)
            if c.startswith("@"):
                DutyAssignment.create(duty_type=dt, date=d, person_name=c[1:], source="csv")
            else:
                DutyAssignment.create(duty_type=dt, date=d, person=Person.get(Person.staff_no == c),
                                      source="csv")

    # ---------------- 夜間・休日／緊急コード／災害連絡網／外部機関
    g = ContactGroup.create(category="after_hours", name="夜間・休日の窓口", sort_order=10,
                            note="平日 17:15〜翌8:30、土日祝・年末年始")
    for i, (role, name, num, tn, note) in enumerate([
        ("患者・家族からの電話", "救急外来受付", "1341", "夜間・休日", "代表電話は夜間この番号に転送"),
        ("夜間出入口・鍵・駐車場", "警備室", "1999", "24時間", "PHS 7999"),
        ("看護体制・ベッド調整", "看護管理当直（当直師長）", "7010", "17:00〜翌9:00", ""),
        ("会計・入退院手続き", "事務当直", "7020", "17:15〜翌8:30", ""),
        ("電子カルテ・PC障害", "電子カルテ障害当番", "7300", "夜間・休日", "つながらない場合は当直師長へ"),
        ("停電・空調・水漏れ", "中央監視室（設備委託）", "2499", "24時間", ""),
    ]):
        ContactEntry.create(group=g, role=role, name=name, number=num, time_note=tn, note=note, sort_order=i)

    g = ContactGroup.create(category="emergency_code", name="院内緊急コード", sort_order=20,
                            note="院内一斉放送で使用。訓練時は「訓練」と付けて放送")
    for i, (role, name, num, note) in enumerate([
        ("コードブルー", "心肺停止・急変（全館）", "9000", "一斉放送で場所を2回繰り返す"),
        ("コードレッド", "火災", "1999", "警備室→消防へ通報。防火扉の確認"),
        ("コードホワイト", "暴力・暴言・不審者", "1999", "警備室へ。複数名で対応"),
        ("コードイエロー", "多数傷病者の受け入れ", "7010", "当直師長が院長・事務部長へ連絡"),
    ]):
        ContactEntry.create(group=g, role=role, name=name, number=num, note=note, sort_order=i)

    g = ContactGroup.create(category="disaster", name="災害時緊急連絡網（第1報）", sort_order=30,
                            visibility="restricted",
                            note="震度5弱以上または院長指示で発動。つながらない場合は次の人へ飛ばして連絡し、後で報告")
    top = ContactEntry.create(group=g, role="災害対策本部長", name="院長 桜井 健一", number="8001", sort_order=0)
    a = ContactEntry.create(group=g, parent=top, role="事務部門", name="事務部長 田中 浩二", number="8201", sort_order=1)
    ContactEntry.create(group=g, parent=a, role="総務・職員安否", name="総務課長 井上 さやか", number="8202", sort_order=1)
    ContactEntry.create(group=g, parent=a, role="ライフライン", name="施設管理課長 清水 隆", number="7402", sort_order=2)
    ContactEntry.create(group=g, parent=a, role="システム", name="情報システム課 村上 翔", number="7302", sort_order=3)
    n = ContactEntry.create(group=g, parent=top, role="看護部門", name="看護部長 岡本 由美子", number="8101", sort_order=2)
    for i, (role, nm_, num) in enumerate([("3階病棟", "西村 香織", "7331"), ("4階病棟", "小林 智子", "7341"),
                                          ("5階病棟", "山口 真理", "7351"), ("HCU", "藤田 舞", "7321")]):
        ContactEntry.create(group=g, parent=n, role=role, name=nm_, number=num, sort_order=i)
    m = ContactEntry.create(group=g, parent=top, role="診療部門", name="副院長 高田 美和", number="8002", sort_order=3)
    ContactEntry.create(group=g, parent=m, role="外科系", name="外科部長 森本 拓也", number="8003", sort_order=1)
    ContactEntry.create(group=g, parent=m, role="薬剤", name="薬剤部長 山本 純一", number="7601", sort_order=2)

    g = ContactGroup.create(category="other", name="外部機関（よく使う番号）", sort_order=40)
    for i, (role, name, num, note) in enumerate([
        ("緊急", "消防（救急・火災）", "119", "外線発信が必要"),
        ("緊急", "警察", "110", ""),
        ("行政", "○○保健所（サンプル）", "0000-11-1111", "感染症の届出"),
        ("保守", "電子カルテ保守窓口（サンプル）", "0000-22-2222", "契約番号は情シスに確認"),
        ("保守", "エレベーター保守（サンプル）", "0000-33-3333", "閉じ込め時は警備室経由"),
        ("保守", "PHS交換機 保守（サンプル）", "0000-44-4444", ""),
    ]):
        ContactEntry.create(group=g, role=role, name=name, number=num, note=note, sort_order=i)

    # ---------------- 端末台帳
    phs_numbers = [("7330", "W3", None), ("7340", "W4", None), ("7350", "W5", None), ("7320", "HCU", None),
                   ("7341", None, "N003"), ("7331", None, "N002"), ("7351", None, "N004"), ("7321", None, "N005"),
                   ("7300", "JOSYS", None), ("7302", None, "A004"), ("7402", None, "A005"), ("7999", "KEIBI", None),
                   ("7001", "MEDIC", None), ("7002", "MEDIC", None), ("7010", "NURSE", None), ("7020", "IJI", None),
                   ("7342", "ER", None), ("7401", "KENSA", None)]
    for i, (num, dept, person) in enumerate(phs_numbers, 1):
        dev = Device.create(asset_no=f"PHS-{i:03d}", kind="phs", model="PHS端末 HX-200（サンプル）",
                            serial=f"SN{240100 + i}", number=num, status="in_use",
                            assigned_department=Department.get(Department.code == dept) if dept else None,
                            assigned_person=Person.get(Person.staff_no == person) if person else None,
                            purchased_on=datetime.date(2022, 4, 1))
        DeviceEvent.create(device=dev, date=datetime.date(2022, 4, 1), kind="lend", note="導入時配布")
    for i in range(3):
        Device.create(asset_no=f"PHS-{20 + i:03d}", kind="phs", model="PHS端末 HX-200（サンプル）",
                      serial=f"SN{240200 + i}", status="spare", note="予備機（総務課で保管）")
    d = Device.get(Device.asset_no == "PHS-001")
    d.status = "repair"
    d.note = "液晶割れ。代替機 PHS-020 を貸出中"
    d.save()
    DeviceEvent.create(device=d, date=t - datetime.timedelta(days=5), kind="failure", note="落下により液晶割れ")
    DeviceEvent.create(device=d, date=t - datetime.timedelta(days=4), kind="repair_out", note="メーカー修理へ発送（見積待ち）")
    for i, (num, person) in enumerate([("8001", "D001"), ("8002", "D002"), ("8003", "D003"), ("8101", "N001"),
                                       ("8201", "A001"), ("8202", "A002")], 1):
        dev = Device.create(asset_no=f"SP-{i:03d}", kind="smart", model="院内スマホ（サンプル機種）",
                            number=num, status="in_use",
                            assigned_person=Person.get(Person.staff_no == person),
                            purchased_on=datetime.date(2025, 10, 1))
        DeviceEvent.create(device=dev, date=datetime.date(2025, 10, 1), kind="lend", note="院内スマホ導入")

    engine.data_changed()


def _backdate(cs, d):
    ts = datetime.datetime.combine(d, datetime.time(9, 0))
    ChangeSet.update(created_at=ts, applied_at=ts).where(ChangeSet.id == cs.id).execute()


class NotDemoDatabase(RuntimeError):
    """デモモードで、デモ用ではない（本番の可能性がある）DBを開こうとした"""


def is_demo_database():
    """デモデータで初期化したDB、または空のDBなら True"""
    return bool(settings.get("last_demo_reset")) or not User.select().exists()


def maybe_auto_reset(hours):
    """デモモードで一定時間ごとに初期化（リクエスト時に判定。CGIでも動く）。
    本番データを誤って消さないよう、デモ用ではないDBは初期化せず NotDemoDatabase を送出する。"""
    if not is_demo_database():
        raise NotDemoDatabase()
    if hours <= 0 and settings.get("last_demo_reset"):
        return False
    last = settings.get("last_demo_reset")
    try:
        last_dt = datetime.datetime.fromisoformat(last) if last else None
    except ValueError:
        last_dt = None
    if last_dt and (now() - last_dt).total_seconds() < hours * 3600:
        return False
    reset()
    return True


def dump_demo_csv(path):
    from .csvio import export_directory
    with open(path, "wb") as f:
        f.write(export_directory())
    return path


__all__ = ["reset", "populate", "maybe_auto_reset", "DEMO_USERS", "json"]
