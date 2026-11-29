import http.client
import json
import re
import struct
import unittest
import zlib
from pathlib import Path

import test_server
from test_server import PNG, Base

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


def read(rel):
    return (STATIC / rel).read_text(encoding="utf-8")


def make_png(w, h, pad=0):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
    raw = b"".join(b"\x00" + b"\x10\x20\x30" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"") + b"\x00" * pad)


class IconBase(Base):
    def create(self, **cfg):
        r, data = self.upload(config=cfg)
        self.assertEqual(r.status, 201)
        info = json.loads(data)
        return info["id"], info["icon_token"]

    def put_icon(self, gid, size, token, body=None, ctype="image/png", query=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Content-Type": ctype}
        if token is not None:
            headers["X-Icon-Token"] = token
        body = make_png(size, size) if body is None else body
        c.request("POST", "/api/globes/%s/icon?size=%s" % (gid, query or size), body=body, headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def meta_path(self, gid):
        return Path(self.tmp.name) / (gid + ".json")


class TestIconUpload(IconBase):
    def test_create_returns_token(self):
        gid, token = self.create()
        self.assertGreaterEqual(len(token), 20)
        meta = self.meta_path(gid).read_text()
        self.assertNotIn(token, meta)  # only a hash is stored

    def test_upload_and_serve(self):
        gid, token = self.create()
        for size in (192, 512):
            self.assertEqual(self.put_icon(gid, size, token)[0], 201)
            r, data = self.req("GET", "/api/globes/%s/icon?size=%d" % (gid, size))
            self.assertEqual((r.status, r.getheader("Content-Type")), (200, "image/png"))
            self.assertEqual(data, make_png(size, size))
            self.assertIn("immutable", r.getheader("Cache-Control"))

    def test_token_dies_after_both_sizes(self):
        gid, token = self.create()
        self.assertEqual(self.put_icon(gid, 192, token)[0], 201)
        self.assertEqual(self.put_icon(gid, 192, token)[0], 409)
        self.assertEqual(self.put_icon(gid, 512, token)[0], 201)
        self.assertEqual(self.put_icon(gid, 512, token)[0], 403)
        meta = json.loads(self.meta_path(gid).read_text())
        self.assertNotIn("icon_token", meta)
        self.assertEqual(meta["icons"], [192, 512])

    def test_expired_token(self):
        gid, token = self.create()
        p = self.meta_path(gid)
        meta = json.loads(p.read_text())
        meta["icon_exp"] = 1
        p.write_text(json.dumps(meta))
        self.assertEqual(self.put_icon(gid, 192, token)[0], 403)
        self.assertNotIn("icon_token", json.loads(p.read_text()))

    def test_bad_token(self):
        gid, token = self.create()
        other, other_token = self.create()
        for bad in (None, "", "x" * len(token), other_token):
            self.assertEqual(self.put_icon(gid, 192, bad)[0], 403, bad)
        self.assertEqual(self.put_icon("A" * 22, 192, token)[0], 403)
        self.assertEqual(self.put_icon(gid, 192, token)[0], 201)  # token still good

    def test_rejections_keep_token(self):
        gid, token = self.create()
        self.assertEqual(self.put_icon(gid, 192, token, query="256")[0], 400)
        self.assertEqual(self.put_icon(gid, 192, token, query="x")[0], 400)
        self.assertEqual(self.put_icon(gid, 192, token, body=b"not a png")[0], 400)
        self.assertEqual(self.put_icon(gid, 192, token, body=make_png(100, 100))[0], 400)
        self.assertEqual(self.put_icon(gid, 192, token, body=make_png(512, 512))[0], 400)
        self.assertEqual(self.put_icon(gid, 192, token, ctype="image/jpeg")[0], 415)
        self.assertEqual(self.put_icon(gid, 192, token)[0], 201)

    def test_size_limit_same_as_photo(self):
        gid, token = self.create()
        self.srv.max_upload = 4096
        self.assertEqual(self.put_icon(gid, 192, token, body=make_png(192, 192, pad=8192))[0], 413)
        self.srv.max_upload = 1024 * 1024
        self.assertEqual(self.put_icon(gid, 192, token)[0], 201)

    def test_old_globe_has_no_icons(self):
        gid, _ = self.create()
        r, _ = self.req("GET", "/api/globes/%s/icon?size=192" % gid)
        self.assertEqual(r.status, 404)
        p = self.meta_path(gid)
        meta = json.loads(p.read_text())
        for k in ("icons", "icon_token", "icon_exp"):
            meta.pop(k, None)
        p.write_text(json.dumps(meta))
        self.assertEqual(self.req("GET", "/api/globes/%s/icon?size=512" % gid)[0].status, 404)
        self.assertEqual(self.put_icon(gid, 192, "anything")[0], 403)
        m = json.loads(self.req("GET", "/g/%s/manifest.webmanifest" % gid)[1])
        self.assertEqual([i["src"] for i in m["icons"]], ["/static/icon-192.png", "/static/icon-512.png"])
        html = self.req("GET", "/g/" + gid)[1].decode()
        self.assertIn('rel="apple-touch-icon" href="/static/icon-180.png"', html)


class TestGlobeManifest(IconBase):
    def manifest(self, gid):
        r, data = self.req("GET", "/g/%s/manifest.webmanifest" % gid)
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("Content-Type"), "application/manifest+json")
        return json.loads(data)

    def test_scope_and_icons(self):
        gid, token = self.create(**{"from": "Μαρία"})
        self.put_icon(gid, 192, token)
        self.put_icon(gid, 512, token)
        m = self.manifest(gid)
        self.assertEqual(m["start_url"], "/g/" + gid)
        self.assertEqual(m["scope"], "/g/" + gid)
        self.assertEqual(m["name"], "Χιονόμπαλα από Μαρία")
        self.assertEqual({i["sizes"]: i["src"] for i in m["icons"]},
                         {"192x192": "/api/globes/%s/icon?size=192" % gid,
                          "512x512": "/api/globes/%s/icon?size=512" % gid})
        html = self.req("GET", "/g/" + gid)[1].decode()
        self.assertIn('<link rel="manifest" href="/g/%s/manifest.webmanifest">' % gid, html)
        self.assertIn('rel="apple-touch-icon" href="/api/globes/%s/icon?size=512"' % gid, html)

    def test_anonymous_name(self):
        gid, _ = self.create()
        self.assertEqual(self.manifest(gid)["name"], "Χιονόμπαλα")

    def test_markup_in_sender_is_data(self):
        gid, _ = self.create(**{"from": '"},"x":<script>&\\'})
        m = self.manifest(gid)
        self.assertEqual(m["name"], 'Χιονόμπαλα από "},"x":<script>&\\')
        self.assertEqual(set(m), {"name", "short_name", "id", "start_url", "scope", "display",
                                  "background_color", "theme_color", "icons"})

    def test_unknown_globe(self):
        self.assertEqual(self.req("GET", "/g/%s/manifest.webmanifest" % ("A" * 22))[0].status, 404)
        self.assertEqual(self.req("GET", "/g/..%2f/manifest.webmanifest")[0].status, 404)

    def test_generic_icons(self):
        for size in (180, 192, 512):
            r, data = self.req("GET", "/static/icon-%d.png" % size)
            self.assertEqual((r.status, r.getheader("Content-Type")), (200, "image/png"))
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", data[16:24]), (size, size))
        gm = json.loads(self.req("GET", "/manifest.webmanifest")[1])
        sizes = {(i["sizes"], i["type"]) for i in gm["icons"]}
        self.assertIn(("192x192", "image/png"), sizes)
        self.assertIn(("512x512", "image/png"), sizes)
        html = self.req("GET", "/")[1].decode()
        self.assertIn('rel="apple-touch-icon" href="/static/icon-180.png"', html)
        self.assertIn('rel="manifest" href="/manifest.webmanifest"', html)


class TestGlobeManifestBasePath(IconBase):
    opts = {"base_path": "/snow"}

    def test_paths(self):
        r, data = self.req("POST", "/snow/api/globes", PNG, "image/png")
        gid = json.loads(data)["id"]
        c = self.req("POST", "/snow/api/globes/%s/icon?size=192" % gid, make_png(192, 192), "image/png")
        self.assertEqual(c[0].status, 403)  # no token header
        m = json.loads(self.req("GET", "/snow/g/%s/manifest.webmanifest" % gid)[1])
        self.assertEqual((m["start_url"], m["scope"]), ("/snow/g/" + gid, "/snow/g/" + gid))
        self.assertTrue(all(i["src"].startswith("/snow/static/icon-") for i in m["icons"]))
        html = self.req("GET", "/snow/g/" + gid)[1].decode()
        self.assertIn('href="/snow/g/%s/manifest.webmanifest"' % gid, html)


class TestIconClient(unittest.TestCase):
    """Source-level checks: there is no JS runtime in the tests."""

    def test_i18n_keys(self):
        txt = read("i18n.js")
        el, en = txt[txt.index("  el: {"):txt.index("  en: {")], txt[txt.index("  en: {"):]
        for k in ("addHome", "addHomeIos", "iconFailed"):
            self.assertIn(k, set(re.findall(r"^\s{4}(\w+):", el, re.M)))
            self.assertIn(k, set(re.findall(r"^\s{4}(\w+):", en, re.M)))
        self.assertIn("Βάλε την στην οθόνη του κινητού", el)

    def test_button_hidden_until_revealed(self):
        self.assertRegex(read("index.html"), r'<button id="a2hs"[^>]*\bhidden\b')
        js = read("app.js")
        revealed = js[js.index("const revealed = () => {"):js.index('$("save").addEventListener')]
        self.assertIn("initAddHome()", revealed)
        for word in ("display-mode: standalone", "navigator.standalone", "beforeinstallprompt", "appinstalled",
                     ".prompt()"):
            self.assertIn(word, js)

    def test_icons_uploaded_after_link_shown(self):
        js = read("app.js")
        shown = js.index('$("result").hidden = false')
        self.assertLess(shown, js.index("uploadIcons(id, iconToken)"))
        self.assertIn("X-Icon-Token", js)
        self.assertIn("ICON_SIZES = [192, 512]", js)
        self.assertIn("iconFailed", js)
        self.assertIn("renderer.render(globe.scene, globe.camera)", js[js.index("function captureIcons"):])

    def test_sw_and_frost(self):
        sw = read("sw.js")
        for f in ("icon-180.png", "icon-192.png", "icon-512.png"):
            self.assertIn("/static/" + f, sw)
        self.assertNotIn("a2hs", read("frost.js"))


if __name__ == "__main__":
    unittest.main()
