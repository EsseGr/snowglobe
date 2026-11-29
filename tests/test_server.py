import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import server  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 64


class Base(unittest.TestCase):
    opts = {}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.srv = server.make_server(host="127.0.0.1", port=0, data_dir=self.tmp.name,
                                      quiet=True, **self.opts)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def req(self, method, path, body=None, ctype=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Content-Type": ctype} if ctype else {}
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def upload(self, body=PNG, ctype="image/png", config=None):
        q = "?config=" + quote(json.dumps(config)) if config is not None else ""
        return self.req("POST", "/api/globes" + q, body, ctype)


class TestUpload(Base):
    def test_roundtrip(self):
        cfg = {"shape": "sphere", "base": "gold", "snow": {"amount": 500, "size": 2, "color": "#AABBCC"}}
        r, data = self.upload(JPG, "image/jpeg", cfg)
        self.assertEqual(r.status, 201)
        info = json.loads(data)
        gid = info["id"]
        self.assertEqual(info["url"], "/g/" + gid)
        self.assertGreaterEqual(len(gid), 16)
        r, data = self.req("GET", "/api/globes/" + gid)
        self.assertEqual(r.status, 200)
        got = json.loads(data)["config"]
        self.assertEqual(got["base"], "gold")
        self.assertEqual(got["snow"]["color"], "#aabbcc")
        r, data = self.req("GET", "/api/globes/%s/photo" % gid)
        self.assertEqual((r.status, data, r.getheader("Content-Type")), (200, JPG, "image/jpeg"))
        r, _ = self.req("GET", "/g/" + gid)
        self.assertEqual(r.status, 200)

    def test_ids_random(self):
        ids = {json.loads(self.upload()[1])["id"] for _ in range(5)}
        self.assertEqual(len(ids), 5)

    def test_defaults(self):
        gid = json.loads(self.upload(WEBP, "image/webp")[1])["id"]
        cfg = json.loads(self.req("GET", "/api/globes/" + gid)[1])["config"]
        self.assertEqual(cfg, server.DEFAULT_CONFIG)

    def test_bad_type(self):
        self.assertEqual(self.upload(b"GIF89a....", "image/gif")[0].status, 415)
        self.assertEqual(self.upload(b"<script>", "text/html")[0].status, 415)

    def test_content_mismatch(self):
        self.assertEqual(self.upload(b"not an image at all", "image/png")[0].status, 415)
        self.assertEqual(self.upload(PNG, "image/jpeg")[0].status, 415)

    def test_bad_config(self):
        for cfg in ({"base": "../x"}, {"shape": "cube"}, {"snow": {"amount": 10**9}},
                    {"snow": {"color": "red"}}, {"snow": {"size": True}}, [1]):
            self.assertEqual(self.upload(config=cfg)[0].status, 400, cfg)
        r, _ = self.req("POST", "/api/globes?config=%7Bnotjson", PNG, "image/png")
        self.assertEqual(r.status, 400)

    def test_no_content_length(self):
        r, _ = self.req("POST", "/api/globes", None, "image/png")
        self.assertIn(r.status, (400, 411))


class TestSender(Base):
    def cfg(self, **extra):
        r, data = self.upload(config=dict(extra))
        if r.status != 201:
            return r.status, None
        gid = json.loads(data)["id"]
        return 201, json.loads(self.req("GET", "/api/globes/" + gid)[1])["config"]

    def test_roundtrip(self):
        status, cfg = self.cfg(**{"from": "Μαρία"})
        self.assertEqual((status, cfg["from"]), (201, "Μαρία"))

    def test_cleaned(self):
        status, cfg = self.cfg(**{"from": "  Ann\u202e \x00 \n  Lee\u200b\ttest "})
        self.assertEqual(cfg["from"], "Ann Lee test")

    def test_truncated_to_40(self):
        self.assertEqual(self.cfg(**{"from": "α" * 100})[1]["from"], "α" * 40)
        self.assertEqual(self.cfg(**{"from": "🎁" * 60})[1]["from"], "🎁" * 40)
        self.assertEqual(self.cfg(**{"from": "a" * 39 + " " + "b" * 10})[1]["from"], "a" * 39)

    def test_empty_means_absent(self):
        for v in ("", "   ", "\u200b\u202e"):
            self.assertNotIn("from", self.cfg(**{"from": v})[1], repr(v))

    def test_non_string_rejected(self):
        for v in (123, [], {}, True, 1.5):
            self.assertEqual(self.cfg(**{"from": v})[0], 400, repr(v))

    def test_markup_stays_plain_text(self):
        self.assertEqual(self.cfg(**{"from": "<script>x</script>"})[1]["from"], "<script>x</script>")

    def test_old_config_unchanged(self):
        status, cfg = self.cfg()
        self.assertEqual(cfg, server.DEFAULT_CONFIG)
        self.assertEqual(self.req("GET", "/g/" + json.loads(self.upload()[1])["id"])[0].status, 200)

    def test_shelf_page(self):
        r, data = self.req("GET", "/shelf")
        self.assertEqual(r.status, 200)
        self.assertNotIn(b"%BASE%", data)
        self.assertNotIn(b"%VIEW%", data)
        self.assertIn(b'name="sg-view" content=""', data)

    def test_new_page(self):
        r, data = self.req("GET", "/new")
        self.assertEqual(r.status, 200)
        self.assertIn(b'name="sg-view" content=""', data)

    def test_page_marker_per_route(self):
        gid = json.loads(self.upload()[1])["id"]
        for path, page in (("/", "home"), ("/new", "new"), ("/shelf", "shelf"), ("/g/" + gid, "view")):
            data = self.req("GET", path)[1]
            self.assertIn(('name="sg-page" content="%s"' % page).encode(), data, path)
            self.assertIn(('<body class="page-%s">' % page).encode(), data, path)
            self.assertNotIn(b"%PAGE%", data, path)


# Header-only RGBA PNG: enough for the server's alpha check (it never decodes the image).
ALPHA_PNG = (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
             + b"\x00" * 4 + b"\x00" * 16)
FREE = {"shape": "plaque", "base": "wood", "snow": {"amount": 3000, "size": 4, "color": "#ff0000"}}


class TestPremium(Base):
    def make(self, cfg, body=PNG):
        r, data = self.upload(body, "image/png", cfg)
        self.assertEqual(r.status, 201, cfg)
        info = json.loads(data)
        got = json.loads(self.req("GET", "/api/globes/" + info["id"])[1])
        self.assertEqual(info["premium"], got["premium"])
        return info["id"], got

    def test_free_options_are_not_premium(self):
        self.assertIs(self.make(None)[1]["premium"], False)
        self.assertIs(self.make(FREE)[1]["premium"], False)
        self.assertIs(self.make(dict(FREE, shape="sphere"))[1]["premium"], False)
        self.assertIs(self.make(dict(FREE, **{"from": "Μαρία"}))[1]["premium"], False)

    def test_premium_options(self):
        for name, cfg, body in (("gold", dict(FREE, base="gold"), PNG), ("ice", dict(FREE, base="ice"), PNG),
                                ("engraving", dict(FREE, engraving="Καλά Χριστούγεννα 2026"), PNG),
                                ("cutout", dict(FREE, shape="cutout"), ALPHA_PNG)):
            self.assertIs(self.make(cfg, body)[1]["premium"], True, name)

    def test_blank_engraving_stays_free(self):
        self.assertIs(self.make(dict(FREE, engraving=" ​ "))[1]["premium"], False)

    def test_client_cannot_claim_free(self):
        self.assertIs(self.make(dict(FREE, base="gold", premium=False))[1]["premium"], True)
        got = self.make(dict(FREE, premium=True))[1]
        self.assertIs(got["premium"], False)
        self.assertNotIn("premium", got["config"])

    def test_config_stays_clean_and_premium_is_stored(self):
        gid, got = self.make(dict(FREE, base="gold"))
        self.assertNotIn("premium", got["config"])
        meta = json.loads((Path(self.tmp.name) / (gid + ".json")).read_text())
        self.assertIs(meta["premium"], True)
        self.assertNotIn("premium", meta["config"])

    def test_old_meta_without_field(self):
        gid, _ = self.make(dict(FREE, base="ice"))
        path = Path(self.tmp.name) / (gid + ".json")
        meta = json.loads(path.read_text())
        del meta["premium"]
        path.write_text(json.dumps(meta))
        self.assertIs(json.loads(self.req("GET", "/api/globes/" + gid)[1])["premium"], True)
        meta["config"]["base"] = "wood"
        path.write_text(json.dumps(meta))
        self.assertIs(json.loads(self.req("GET", "/api/globes/" + gid)[1])["premium"], False)

    def test_is_premium_function(self):
        self.assertFalse(server.is_premium(server.validate_config(None)))
        self.assertTrue(server.is_premium({"shape": "cutout"}))
        self.assertTrue(server.is_premium({"engraving": "x"}))

    def test_options_endpoint_matches_constant(self):
        r, data = self.req("GET", "/api/options")
        self.assertEqual(r.status, 200)
        self.assertEqual(json.loads(data), {"premium": server.PREMIUM})
        self.assertEqual(server.PREMIUM["shape"], ["cutout"])
        self.assertEqual(sorted(server.PREMIUM["base"]), ["gold", "ice"])
        self.assertIs(server.PREMIUM["engraving"], True)
        for free in ("plaque", "sphere"):
            self.assertNotIn(free, server.PREMIUM["shape"])
        self.assertNotIn("wood", server.PREMIUM["base"])


class TestPremiumBasePath(Base):
    opts = {"base_path": "/snow"}

    def test_options_with_base_path(self):
        r, data = self.req("GET", "/snow/api/options")
        self.assertEqual(r.status, 200)
        self.assertEqual(json.loads(data), {"premium": server.PREMIUM})
        self.assertEqual(self.req("GET", "/api/options")[0].status, 404)


class TestEngraving(Base):
    def cfg(self, value):
        r, data = self.upload(config={"engraving": value})
        if r.status != 201:
            return r.status, None
        gid = json.loads(data)["id"]
        return 201, json.loads(self.req("GET", "/api/globes/" + gid)[1])["config"]

    def test_greek_roundtrip(self):
        self.assertEqual(self.cfg("Καλά Χριστούγεννα 2026")[1]["engraving"], "Καλά Χριστούγεννα 2026")

    def test_truncated_to_30_code_points(self):
        self.assertEqual(self.cfg("α" * 100)[1]["engraving"], "α" * 30)
        self.assertEqual(self.cfg("🎁" * 40)[1]["engraving"], "🎁" * 30)
        self.assertEqual(len(self.cfg("x" * 30)[1]["engraving"]), 30)

    def test_cleaned(self):
        self.assertEqual(self.cfg("  Ann‮ \x00 \n  Lee​\ttest ")[1]["engraving"], "Ann Lee test")

    def test_empty_means_absent(self):
        for v in ("", "   ", "​‮"):
            self.assertNotIn("engraving", self.cfg(v)[1], repr(v))

    def test_non_string_rejected(self):
        for v in (123, [], {}, True, 1.5):
            self.assertEqual(self.cfg(v)[0], 400, repr(v))

    def test_markup_stays_plain_text(self):
        self.assertEqual(self.cfg("<b>x</b>")[1]["engraving"], "<b>x</b>")

    def test_default_config_has_no_engraving(self):
        self.assertNotIn("engraving", server.DEFAULT_CONFIG)


class TestShelfBase(Base):
    opts = {"base_path": "/snow"}

    def test_shelf_with_base(self):
        r, data = self.req("GET", "/snow/shelf")
        self.assertEqual(r.status, 200)
        self.assertIn(b'content="/snow"', data)
        self.assertEqual(self.req("GET", "/shelf")[0].status, 404)

    def test_new_with_base(self):
        self.assertEqual(self.req("GET", "/snow/new")[0].status, 200)
        self.assertEqual(self.req("GET", "/new")[0].status, 404)


class TestLimits(Base):
    opts = {"max_upload_mb": 0.001}

    def test_too_large(self):
        self.assertEqual(self.upload(PNG + b"\x00" * 2000)[0].status, 413)
        self.assertEqual(self.upload()[0].status, 201)


class TestRate(Base):
    opts = {"rate_limit": 2}

    def test_rate_limit(self):
        self.assertEqual(self.upload()[0].status, 201)
        self.assertEqual(self.upload()[0].status, 201)
        self.assertEqual(self.upload()[0].status, 429)

    def test_limiter_window(self):
        rl = server.RateLimiter(1, 10)
        self.assertTrue(rl.allow("a", now=0))
        self.assertFalse(rl.allow("a", now=5))
        self.assertTrue(rl.allow("b", now=5))
        self.assertTrue(rl.allow("a", now=11))


class TestStorageCap(Base):
    opts = {"max_globes": 1}

    def test_cap(self):
        self.assertEqual(self.upload()[0].status, 201)
        self.assertEqual(self.upload()[0].status, 507)


class TestSafety(Base):
    def test_traversal(self):
        for p in ("/static/../server.py", "/static/%2e%2e/server.py", "/static/..%2fserver.py",
                  "/static/%2e%2e%2f%2e%2e%2ftests/test_server.py", "/static/..%5cserver.py",
                  "/static//etc/passwd", "/static/%00", "/api/globes/..%2f..%2fetc%2fpasswd",
                  "/api/globes/../../etc/passwd", "/g/..%2fx", "/api/globes/%2e%2e/photo"):
            r, data = self.req("GET", p)
            self.assertIn(r.status, (400, 404), p)
            self.assertNotIn(b"make_server", data, p)

    def test_unknown_id(self):
        self.assertEqual(self.req("GET", "/g/" + "A" * 16)[0].status, 404)
        self.assertEqual(self.req("GET", "/api/globes/" + "A" * 16 + "/photo")[0].status, 404)

    def test_headers(self):
        r, _ = self.req("GET", "/")
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        self.assertIn("default-src 'self'", r.getheader("Content-Security-Policy"))
        self.assertEqual(r.getheader("X-Frame-Options"), "DENY")
        self.assertNotIn("Python", r.getheader("Server", ""))

    def test_post_wrong_path(self):
        self.assertEqual(self.req("POST", "/static/app.js", b"x", "image/png")[0].status, 404)

    def test_templates_substituted(self):
        for p in ("/", "/manifest.webmanifest", "/sw.js"):
            r, data = self.req("GET", p)
            self.assertEqual(r.status, 200, p)
            self.assertNotIn(b"%BASE%", data)
            self.assertNotIn(b"%VIEW%", data)
            self.assertNotIn(b"%PAGE%", data)
            self.assertNotIn(b"%MANIFEST%", data)
            self.assertNotIn(b"%TOUCH%", data)


class TestBasePath(Base):
    opts = {"base_path": "/snow/"}

    def test_base(self):
        self.assertEqual(self.req("GET", "/snow/")[0].status, 200)
        self.assertEqual(self.req("GET", "/snow")[0].status, 200)
        self.assertEqual(self.req("GET", "/")[0].status, 404)
        r, data = self.req("POST", "/snow/api/globes", PNG, "image/png")
        self.assertEqual(r.status, 201)
        self.assertTrue(json.loads(data)["url"].startswith("/snow/g/"))
        r, data = self.req("GET", "/snow/")
        self.assertIn(b'content="/snow"', data)

    def test_invalid_base(self):
        with self.assertRaises(SystemExit):
            server.make_server(port=0, data_dir=self.tmp.name, base_path='/a"><x')


class TestSniff(unittest.TestCase):
    def test_sniff(self):
        self.assertEqual(server.sniff_image(PNG)[1], "png")
        self.assertEqual(server.sniff_image(WEBP)[1], "webp")
        self.assertIsNone(server.sniff_image(b"RIFF....WAVE"))


if __name__ == "__main__":
    unittest.main()
