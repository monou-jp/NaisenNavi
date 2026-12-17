# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 門王 (monou.jp)
"""内線ナビ 動作テスト（外部ライブラリ不要： python -m unittest discover tests）

一時ディレクトリにデモデータを作り、WSGI を直接呼んで主要画面・権限・予定変更・CSV を確認する。
"""
import datetime
import io
import os
import re
import sys
import tempfile
import unittest
import urllib.parse
from http.cookies import SimpleCookie

TMP = tempfile.mkdtemp(prefix="naisen-test-")
os.environ["NAISEN_DATA_DIR"] = TMP
os.environ["NAISEN_DB"] = os.path.join(TMP, "test.db")
os.environ["NAISEN_BACKUP_DIR"] = os.path.join(TMP, "backups")
os.environ["NAISEN_DEMO"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from naisennavi import create_app, demo, engine, search  # noqa: E402
from naisennavi.models import ChangeSet, Department, PhoneNumber, db  # noqa: E402
from naisennavi.util import today  # noqa: E402


class Client:
    def __init__(self, app):
        self.app, self.cookies = app, {}

    def request(self, method, path, data=None, files=None, headers=None, remote="192.168.1.10"):
        path, _, qs = path.partition("?")
        qs = urllib.parse.quote(qs, safe="=&%")
        path = urllib.parse.quote(path).encode("utf-8").decode("latin1")
        body = b""
        ctype = ""
        if files:
            boundary = "----nnTEST"
            parts = []
            for k, v in (data or {}).items():
                parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
            for k, (fname, content) in files.items():
                parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{fname}"\r\n'
                             f'Content-Type: text/csv\r\n\r\n'.encode() + content + b"\r\n")
            body = b"".join(parts) + f"--{boundary}--\r\n".encode()
            ctype = f"multipart/form-data; boundary={boundary}"
        elif data is not None:
            body = urllib.parse.urlencode(data, doseq=True).encode()
            ctype = "application/x-www-form-urlencoded"
        env = {
            "REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": qs, "SERVER_NAME": "test",
            "SERVER_PORT": "80", "wsgi.input": io.BytesIO(body), "CONTENT_LENGTH": str(len(body)),
            "CONTENT_TYPE": ctype, "wsgi.url_scheme": "http", "REMOTE_ADDR": remote,
            "HTTP_COOKIE": "; ".join(f"{k}={v}" for k, v in self.cookies.items()),
            "wsgi.errors": sys.stderr, "SCRIPT_NAME": "",
        }
        for k, v in (headers or {}).items():
            env["HTTP_" + k.upper().replace("-", "_")] = v
        result = {}

        def start_response(status, hdrs, exc_info=None):
            result["status"] = int(status.split()[0])
            result["headers"] = hdrs
        out = b"".join(self.app(env, start_response))
        for k, v in result["headers"]:
            if k.lower() == "set-cookie":
                c = SimpleCookie(v)
                for name, morsel in c.items():
                    if morsel["expires"] and "1970" in morsel["expires"] or morsel["max-age"] == "-1" or morsel.value == "":
                        self.cookies.pop(name, None)
                    else:
                        self.cookies[name] = morsel.value
        result["body"] = out.decode("utf-8", errors="replace")
        result["location"] = dict((k.lower(), v) for k, v in result["headers"]).get("location", "")
        return result

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, data=None, **kw):
        return self.request("POST", path, data=data, **kw)

    def csrf(self, path="/"):
        m = re.search(r'name="_csrf" value="([^"]+)"', self.get(path)["body"])
        return m.group(1) if m else ""

    def login(self, user, pw):
        self.cookies.clear()
        r = self.post("/login", {"username": user, "password": pw, "next": "/"})
        assert r["status"] in (302, 303), r["body"][:500]
        return r


class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        db.connect(reuse_if_open=True)
        demo.reset()
        db.close()

    def setUp(self):
        self.c = Client(self.app)

    def test_login_required_and_pages(self):
        r = self.c.get("/")
        self.assertIn(r["status"], (302, 303))
        self.c.login("staff", "demo-staff1")
        for path in ["/", "/search?q=駐車場", "/search?q=1201", "/lookup?n=0000-00-1200", "/dept",
                     "/dept?by=place", "/emergency", "/print", "/favorites", "/history"]:
            r = self.c.get(path)
            self.assertEqual(r["status"], 200, path + r["body"][:300])
        self.assertIn("警備室", self.c.get("/search?q=駐車場")["body"])
        self.assertIn("総務課", self.c.get("/search?q=給料")["body"])  # 同義語

    def test_restricted_visibility(self):
        self.c.login("staff", "demo-staff1")
        body = self.c.get("/search?q=桜井")["body"]
        self.assertNotIn("8001", body)
        self.assertIn("表示権限のない番号", body)
        self.c.login("operator", "demo-oper1")
        body = self.c.get("/search?q=桜井")["body"]
        self.assertIn("8001", body)

    def test_print_layouts(self):
        self.c.login("admin", "demo-admin1")
        from naisennavi.models import PrintLayout
        db.connect(reuse_if_open=True)
        ids = [p.id for p in PrintLayout.select()]
        for i in ids:
            r = self.c.get(f"/print/render?layout={i}")
            self.assertEqual(r["status"], 200)
        nm = engine.next_month_first()
        db.connect(reuse_if_open=True)
        r = self.c.get(f"/print/render?layout={ids[0]}&as_of={nm.isoformat()}")
        self.assertIn("2201", r["body"])  # 予定変更（連携室 1201→2201）が未来の内線表に反映
        r = self.c.get(f"/print/render?layout={ids[0]}")
        self.assertIn("1201", r["body"])
        past = today() - datetime.timedelta(days=60)
        r = self.c.get(f"/print/render?layout={ids[0]}&as_of={past.isoformat()}")
        self.assertNotIn("1801", r["body"])  # 30日前に新設した健診番号は60日前にはない

    def test_edit_and_schedule(self):
        self.c.login("admin", "demo-admin1")
        db.connect(reuse_if_open=True)
        n = PhoneNumber.get(PhoneNumber.number == "1901")
        tomorrow = today() + datetime.timedelta(days=1)
        token = self.c.csrf(f"/edit/number/{n.id}")
        r = self.c.post(f"/edit/number/{n.id}", {
            "_csrf": token, "department_code": "BAITEN", "person_staff_no": "", "label": "売店",
            "kind": "ext", "number": "1909", "visibility": "internal", "sort_order": "10", "note": "",
            "effective_date": tomorrow.isoformat(), "change_note": "テスト"})
        self.assertIn(r["status"], (302, 303), r["body"][:500])
        db.connect(reuse_if_open=True)
        self.assertEqual(PhoneNumber.get_by_id(n.id).number, "1901")
        cs = ChangeSet.select().order_by(ChangeSet.id.desc()).first()
        self.assertEqual(cs.status, "scheduled")
        # 適用日を過ぎた扱いで自動適用
        ChangeSet.update(effective_date=today()).where(ChangeSet.id == cs.id).execute()
        engine.apply_due(force=True)
        self.assertEqual(PhoneNumber.get_by_id(n.id).number, "1909")
        r = self.c.get("/lookup?n=1901")
        self.assertIn("以前この番号", r["body"])

    def test_editor_request_and_approve(self):
        self.c.login("editor", "demo-edit1")
        db.connect(reuse_if_open=True)
        w3 = Department.get(Department.code == "W3")
        token = self.c.csrf(f"/edit/dept/{w3.id}")
        r = self.c.post(f"/edit/dept/{w3.id}", {
            "_csrf": token, "name": w3.name, "short_name": "3病棟", "kana": w3.kana, "building": "南館",
            "floor": "3F", "room": "", "keywords": "面会\n入院案内", "description": "", "is_window": "0",
            "sort_order": "31", "effective_date": today().isoformat(), "change_note": ""})
        self.assertIn(r["status"], (302, 303), r["body"][:800])
        db.connect(reuse_if_open=True)
        cs = ChangeSet.select().order_by(ChangeSet.id.desc()).first()
        self.assertEqual(cs.status, "requested")
        # 他部署は編集不可
        w4 = Department.get(Department.code == "W4")
        self.assertEqual(self.c.get(f"/edit/dept/{w4.id}")["status"], 403)
        # 管理者が承認
        self.c.login("admin", "demo-admin1")
        token = self.c.csrf("/changes")
        r = self.c.post(f"/changes/{cs.id}/approve", {"_csrf": token})
        self.assertIn(r["status"], (302, 303))
        db.connect(reuse_if_open=True)
        self.assertEqual(ChangeSet.get_by_id(cs.id).status, "applied")
        self.assertIn("入院案内", Department.get_by_id(w3.id).keywords)

    def test_csv_roundtrip(self):
        self.c.login("admin", "demo-admin1")
        r = self.c.get("/admin/export/directory.csv")
        self.assertEqual(r["status"], 200)
        csv_text = r["body"].replace("\r\n", "\n")
        # 番号を1件書き換え・1件新規を追加して取り込む
        csv_text = csv_text.replace(",手術室,内線,3210,", ",手術室,内線,3219,")
        csv_text += ",部署,NEWDEPT,医師事務作業補助室,医師事務,いしじむ,,本館,3F,,診断書作成補助,,55,,,,,,医師事務,内線,2899,院内,,,\n"
        token = self.c.csrf("/admin/import")
        r = self.c.request("POST", "/admin/import", data={"_csrf": token, "effective_date": today().isoformat()},
                           files={"file": ("dir.csv", csv_text.encode("utf-8-sig"))})
        self.assertEqual(r["status"], 200)
        self.assertNotIn("エラーがあるため", r["body"])
        m = re.search(r'name="token" value="([0-9a-f]+)"', r["body"])
        r = self.c.post("/admin/import/confirm", {"_csrf": token, "token": m.group(1), "effective_date": today().isoformat(),
                                                  "title": "CSVテスト", "replace_numbers": "0", "replace_people": "0"})
        self.assertIn(r["status"], (302, 303))
        db.connect(reuse_if_open=True)
        self.assertTrue(PhoneNumber.select().where(PhoneNumber.number == "3219").exists())
        self.assertTrue(Department.select().where(Department.code == "NEWDEPT").exists())
        self.assertIn("医師事務", self.c.get("/search?q=診断書作成")["body"])

    def test_api(self):
        self.c.login("admin", "demo-admin1")
        token = self.c.csrf("/admin/tokens")
        r = self.c.post("/admin/tokens", {"_csrf": token, "action": "create", "name": "test", "scope": "duty_write"})
        api = re.search(r'value="(nn_[^"]+)"', r["body"]).group(1)
        c2 = Client(self.app)
        r = c2.get("/api/v1/search?q=駐車場", headers={"Authorization": f"Bearer {api}"})
        self.assertEqual(r["status"], 200)
        self.assertIn("警備室", r["body"])
        r = c2.get("/api/v1/directory", headers={"Authorization": "Bearer wrong"})
        self.assertEqual(r["status"], 401)
        self.assertIn('"error"', r["body"])  # API のエラーは JSON
        csv_body = f"日付,当番コード,当番名,職員番号,氏名,連絡先,備考\n{today().isoformat()},NAI,,D008,,,\n".encode()
        r = c2.request("POST", "/api/v1/duty/import", files={"file": ("d.csv", csv_body)},
                       headers={"Authorization": f"Bearer {api}"})
        self.assertEqual(r["status"], 200, r["body"])
        r = c2.get(f"/api/v1/duty?date={today().isoformat()}", headers={"Authorization": f"Bearer {api}"})
        self.assertIn("原田", r["body"])

    def test_admin_pages(self):
        self.c.login("admin", "demo-admin1")
        for path in ["/admin", "/admin/import", "/admin/duty", "/admin/devices", "/admin/devices/1", "/admin/public",
                     "/admin/users", "/admin/users/new", "/admin/tokens", "/admin/settings", "/admin/audit",
                     "/admin/backup", "/changes", "/changes?status=requested", "/admin/m/duty-types",
                     "/admin/m/contact-groups", "/admin/m/contact-entries", "/admin/m/contact-entries/1",
                     "/admin/m/layouts", "/admin/m/layouts/1", "/admin/m/holidays", "/admin/m/synonyms",
                     "/admin/m/devices-edit/1", "/edit/dept/new", "/edit/person/new", "/edit/number/new?dept=1",
                     "/history/1", "/admin/public/export?fmt=html", "/admin/duty/export.csv",
                     "/admin/devices/export.csv", "/admin/audit/export.csv"]:
            r = self.c.get(path)
            self.assertEqual(r["status"], 200, path + " " + r["body"][:400])
        self.assertIn(Client(self.app).get("/admin")["status"], (302, 303))
        self.c.login("staff", "demo-staff1")
        self.assertEqual(self.c.get("/admin")["status"], 403)

    def test_csrf(self):
        self.c.login("admin", "demo-admin1")
        r = self.c.post("/admin/backup/now", {"_csrf": "bad"})
        self.assertEqual(r["status"], 403)

    def test_backup(self):
        self.c.login("admin", "demo-admin1")
        token = self.c.csrf("/admin/backup")
        r = self.c.post("/admin/backup/now", {"_csrf": token})
        self.assertIn(r["status"], (302, 303))
        self.assertTrue(os.listdir(os.path.join(TMP, "backups")))

    def test_search_engine(self):
        db.connect(reuse_if_open=True)
        res = search.search("ちいき", lambda n: True)
        self.assertEqual(res[0]["obj"]["code"], "RENKEI")
        res = search.search("ｲｼﾞ", lambda n: True)  # 半角カナ
        self.assertTrue(any(r["obj"].get("code") == "IJI" for r in res if isinstance(r["obj"], dict)))
        res = search.search("3階 師長", lambda n: True)
        self.assertTrue(any("西村" in (r["obj"].get("name") or "") for r in res if isinstance(r["obj"], dict)))

    # ------------------------------------------------------------ セキュリティ
    def test_demo_mode_is_off_by_default(self):
        import importlib
        from naisennavi import config
        saved = os.environ.pop("NAISEN_DEMO", None)
        try:
            self.assertFalse(importlib.reload(config).DEMO_MODE)
        finally:
            os.environ["NAISEN_DEMO"] = saved if saved is not None else "0"
            importlib.reload(config)

    def test_demo_mode_refuses_to_wipe_real_data(self):
        from naisennavi import config, settings
        db.connect(reuse_if_open=True)
        saved = settings.get("last_demo_reset")
        settings.set("last_demo_reset", "")  # デモで初期化していない（本番の可能性がある）DB
        config.DEMO_MODE = True
        try:
            r = self.c.get("/login")
            self.assertEqual(r["status"], 503)
            db.connect(reuse_if_open=True)
            self.assertTrue(Department.select().exists())  # データは消えていない
        finally:
            config.DEMO_MODE = False
            db.connect(reuse_if_open=True)
            settings.set("last_demo_reset", saved)

    def test_guest_ip_not_spoofable_by_xff(self):
        from naisennavi import settings
        db.connect(reuse_if_open=True)
        settings.set("guest_access", "1")
        settings.set("guest_networks", "10.0.0.0/8")
        try:
            r = self.c.get("/search?q=駐車場", remote="10.1.2.3")
            self.assertEqual(r["status"], 200)
            r = self.c.get("/search?q=駐車場", remote="203.0.113.5", headers={"X-Forwarded-For": "10.1.2.3"})
            self.assertIn(r["status"], (302, 303))
        finally:
            db.connect(reuse_if_open=True)
            settings.set("guest_access", "0")

    def test_restricted_number_owner_not_revealed_by_number_search(self):
        self.c.login("staff", "demo-staff1")
        body = self.c.get("/search?q=8001")["body"]
        self.assertNotIn("桜井", body)
        body = self.c.get("/api/v1/search?q=8001")["body"]
        self.assertNotIn("桜井", body)
        self.c.login("operator", "demo-oper1")
        self.assertIn("桜井", self.c.get("/search?q=8001")["body"])

    def test_history_redacts_restricted_numbers(self):
        self.c.login("staff", "demo-staff1")
        db.connect(reuse_if_open=True)
        first = ChangeSet.select().order_by(ChangeSet.id).first()
        body = self.c.get(f"/history/{first.id}")["body"]
        self.assertNotIn("8001", body)
        self.assertIn("表示権限のない番号", body)
        self.c.login("admin", "demo-admin1")
        self.assertIn("8001", self.c.get(f"/history/{first.id}")["body"])

    def test_login_next_open_redirect(self):
        for bad in ("//evil.example", "/\\evil.example", "https://evil.example"):
            self.c.cookies.clear()
            r = self.c.post("/login", {"username": "staff", "password": "demo-staff1", "next": bad})
            self.assertNotIn("evil", r["location"])

    def test_must_change_password_no_redirect_loop(self):
        from naisennavi import auth
        from naisennavi.models import User
        db.connect(reuse_if_open=True)
        User.create(username="newbie", display_name="新人", role="viewer", must_change_password=True,
                    password_hash=auth.hash_password("first-pass1"))
        self.c.login("newbie", "first-pass1")
        r = self.c.get("/")
        self.assertIn("/account/password", r["location"])
        r = self.c.get("/account/password")
        self.assertEqual(r["status"], 200)
        token = re.search(r'name="_csrf" value="([^"]+)"', r["body"]).group(1)
        r = self.c.post("/account/password", {"_csrf": token, "current": "first-pass1",
                                              "new": "second-pass2", "new2": "second-pass2"})
        self.assertIn(r["status"], (302, 303))
        self.assertEqual(self.c.get("/")["status"], 200)

    def test_security_headers_and_frame(self):
        r = self.c.get("/login")
        h = {k.lower(): v for k, v in r["headers"]}
        self.assertEqual(h.get("x-frame-options"), "SAMEORIGIN")
        self.assertIn("frame-ancestors 'self'", h.get("content-security-policy", ""))
        r = self.c.get("/login?embed=1")
        h = {k.lower(): v for k, v in r["headers"]}
        self.assertEqual(h.get("x-frame-options"), "SAMEORIGIN")  # ?embed=1 でも他サイトからは埋め込めない

    def test_csv_formula_injection(self):
        from naisennavi import csvio
        out = csvio.to_csv_bytes(["a", "b", "c"], [["=HYPERLINK(\"x\")", "+81-3-0000-0000", "-1"]]).decode("utf-8-sig")
        self.assertIn("'=HYPERLINK", out)
        self.assertIn(",+81-3-0000-0000,", out)
        rows, _ = csvio.read_rows(out.encode())
        self.assertEqual(rows[0]["a"], '=HYPERLINK("x")')

    def test_print_render_invalid_params(self):
        self.c.login("staff", "demo-staff1")
        r = self.c.get("/print/render?custom=1&paper=XX&font_size=inf&columns=999&group_by=zzz")
        self.assertEqual(r["status"], 200)

    def test_migrate_adds_missing_column(self):
        from naisennavi.models import migrate_columns
        db.connect(reuse_if_open=True)
        db.execute_sql("ALTER TABLE device DROP COLUMN note")
        migrate_columns()
        self.assertIn("note", [c.name for c in db.get_columns("device")])


if __name__ == "__main__":
    unittest.main()
