import re
import unittest
from pathlib import Path

import test_server

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
TEXT_FILES = [*STATIC.glob("*.js"), STATIC / "vendor" / "RoomEnvironment.js",
              STATIC / "index.html", STATIC / "style.css"]


def read(rel):
    return (STATIC / rel).read_text(encoding="utf-8")


class TestStaticAssets(test_server.Base):
    def test_room_environment_served_as_javascript(self):
        r, data = self.req("GET", "/static/vendor/RoomEnvironment.js")
        self.assertEqual(r.status, 200)
        self.assertIn(r.getheader("Content-Type").split(";")[0], {"text/javascript", "application/javascript"})
        self.assertIn(b"class RoomEnvironment", data)

    def test_relative_imports_resolve_and_are_served(self):
        for f in STATIC.glob("*.js"):
            for spec in re.findall(r"""from\s+["'](\.[^"']+)["']""", f.read_text(encoding="utf-8")):
                target = (f.parent / spec).resolve()
                self.assertTrue(target.is_file(), f"{f.name} imports missing {spec}")
                rel = target.relative_to(STATIC.resolve()).as_posix()
                r, _ = self.req("GET", "/static/" + rel)
                self.assertEqual(r.status, 200, spec)

    def test_base_api_compat(self):
        for base in ("wood", "gold", "ice"):
            r, _ = self.upload(test_server.PNG, "image/png", {"shape": "sphere", "base": base,
                                                              "snow": {"amount": 50, "size": 1, "color": "#ffffff"}})
            self.assertEqual(r.status, 201, base)
        r, _ = self.upload(test_server.PNG, "image/png", {"shape": "sphere", "base": "black",
                                                          "snow": {"amount": 50, "size": 1, "color": "#ffffff"}})
        self.assertEqual(r.status, 400)


class TestStaticSources(unittest.TestCase):
    def test_no_cdn(self):
        files = TEXT_FILES + [STATIC / "sw.js"]
        for f in files:
            txt = f.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"""from\s+["']https?:""", txt), f.name)
            self.assertIsNone(re.search(r"""(src|href)\s*=\s*["']https?:""", txt), f.name)
            for word in ("cdn", "unpkg", "jsdelivr"):
                self.assertNotIn(word, txt.lower(), f"{word} in {f.name}")

    def test_room_environment_imports_local_three(self):
        txt = read("vendor/RoomEnvironment.js")
        self.assertNotRegex(txt, r"from\s+['\"]three['\"]")
        self.assertIn("./three.module.min.js", txt)
        names = re.search(r"import\s*\{([^}]*)\}\s*from", txt).group(1).split(",")
        three = read("vendor/three.module.min.js")
        exported = re.search(r"export\s*\{([^}]*)\}", three[-20000:]).group(1)
        exported_names = {part.split(" as ")[-1].strip() for part in exported.split(",")}
        for n in (x.strip() for x in names if x.strip()):
            self.assertIn(n, exported_names)

    def test_globe_glass_and_renderer(self):
        g = read("globe.js")
        m = re.search(r"new THREE\.MeshPhysicalMaterial\(\{(.*?)\}\)", g, re.S)
        self.assertIsNotNone(m)
        body = m.group(1)
        for frag in ("transmission: 1", "ior: 1.5", "thickness: 0.2", "roughness: 0.05", "clearcoat: 1",
                     "depthWrite: false"):
            self.assertIn(frag, body)
        for word in ("ACESFilmicToneMapping", "SRGBColorSpace", "PMREMGenerator", "LatheGeometry",
                     "scene.background", "RoomEnvironment", "isWebGL2", "aSize"):
            self.assertIn(word, g)
        self.assertNotRegex(g, r"alpha\s*:\s*true")

    def test_service_worker_and_css(self):
        sw = read("sw.js")
        self.assertIn("/static/vendor/RoomEnvironment.js", sw)
        self.assertIn('"snowglobe-v10"', sw)  # bumped for the piece picker, ring and premium badges
        self.assertIn("38vh", read("style.css"))

    def test_outbox_actions_on_own_row(self):
        js = read("shelf.js")
        self.assertIn('actions.className = "outbox-actions"', js)
        self.assertIn("actions.appendChild(copy)", js)
        self.assertIn("actions.appendChild(share)", js)
        self.assertNotIn("li.appendChild(copy)", js)
        self.assertNotIn("li.appendChild(share)", js)
        self.assertIn("li.appendChild(actions)", js)
        css = re.sub(r"\s+", " ", read("style.css"))
        li = re.search(r"\.outbox li \{([^}]*)\}", css).group(1)
        self.assertIn("flex-direction: column", li)
        self.assertIn("align-items: stretch", li)
        self.assertNotIn("align-items: center", li)
        acts = re.search(r"\.outbox-actions \{([^}]*)\}", css).group(1)
        self.assertIn("flex-wrap: wrap", acts)
        self.assertRegex(css, r"\.outbox-actions button \{[^}]*min-width: 0")
        self.assertRegex(css, r"\.outbox li a span \{[^}]*overflow-wrap: anywhere")

    def test_slow_snow_constants_and_use(self):
        g = read("globe.js")
        self.assertIn("const SNOW_GRAVITY = 0.3;", g)
        self.assertIn("const SHAKE_UP = 0.5;", g)
        self.assertIn("const SNOW_WOBBLE = 0.0055;", g)
        for old in ("1.1 * dt", "0.02 * dt * 60", "*= -0.3"):
            self.assertNotIn(old, g)
        step = g[g.index("stepSnow("):]
        self.assertIn("v[k + 1] -= SNOW_GRAVITY * dt;", step)
        self.assertEqual(step.count("SNOW_WOBBLE * dt * 60"), 2)
        shake = g[g.index("shake(energy)"):g.index("stepSnow(")]
        self.assertIn("* energy * SHAKE_UP", shake)

    def test_snow_slides_along_glass(self):
        g = read("globe.js")
        self.assertIn("const nx = p[k] / lim, ny = p[k + 1] / lim, nz = p[k + 2] / lim;", g)
        self.assertIn("const vr = v[k] * nx + v[k + 1] * ny + v[k + 2] * nz;", g)
        self.assertIn("if (vr > 0) { v[k] -= vr * nx; v[k + 1] -= vr * ny; v[k + 2] -= vr * nz; }", g)

    def test_hidden_attribute_wins_over_display_rules(self):
        css = re.sub(r"\s+", " ", read("style.css"))
        self.assertIn("[hidden] { display: none !important; }", css)

    def test_snow_visible_on_light_background(self):
        g = read("globe.js")
        self.assertIn("rgba(80,90,110,0.35)", g)
        self.assertEqual(g.count("0.065"), 2)
        self.assertIn("#cfcac2", g)
        self.assertIn("#e6e3de", g)

    def test_mound_and_base_dimensions(self):
        g = read("globe.js")
        const = lambda n: float(re.search(rf"const {n}\s*=\s*([0-9.]+)", g).group(1))
        self.assertGreaterEqual(const("MOUND_H"), 0.3)
        self.assertLessEqual(const("BASE_MAX_R"), 1.05 * const("R"))
        self.assertLessEqual(const("BASE_H_SCALE"), 0.8)

    def test_motion_pill_only_with_request_permission(self):
        a = read("app.js")
        self.assertEqual(a.count("motionBtn.hidden = false"), 1)
        branch = a.index("DeviceMotionEvent.requestPermission === \"function\"")
        self.assertLess(branch, a.index("motionBtn.hidden = false"))
        self.assertIn("hidden", re.search(r'<button id="motion"[^>]*>', read("index.html")).group(0))
        self.assertIn("border-radius: 999px", read("style.css"))

    def test_framing_for_phone_and_portrait_tablet(self):
        a, g = read("app.js"), read("globe.js")
        # panel.top limits the globe only for a full-width bottom sheet (375x812), not the 820x1180 side panel
        self.assertIn('matchMedia("(min-width:800px)")', a)
        self.assertIn("rect.top > stackBottom", a)
        self.assertIn("window.innerHeight", a)
        self.assertIn("MIN_BAND = 200", g)
        self.assertNotIn("Math.max(yBottom - yTop, 120)", g)
        self.assertIn("w / h < 0.8", g)  # 820/1180 = 0.69 uses the fitted camera

    def test_plaque_has_back_panel(self):
        g = read("globe.js")
        body = g[g.index("buildPhoto()"):g.index("shake(energy)")]
        self.assertIn("back.rotation.y = Math.PI", body)
        self.assertIn("plaque.add(frame, pic, back)", body)
        self.assertNotIn("MeshPhongMaterial({ color: 0xf2e6c9", body)

    def test_vendor_script_fetches_room_environment(self):
        s = (STATIC.parent.parent / "scripts" / "vendor-three.sh").read_text()
        self.assertIn("RoomEnvironment.js", s)
        self.assertIn("./three.module.min.js", s)


class TestGiftExperience(test_server.Base):
    NEW = ("frost.js", "shelf.js")

    def test_new_files_served(self):
        for f in self.NEW:
            r, _ = self.req("GET", "/static/" + f)
            self.assertEqual(r.status, 200, f)
            self.assertEqual(r.getheader("Content-Type"), "text/javascript")
        self.assertIn("./frost.js", read("app.js"))
        self.assertIn("./shelf.js", read("app.js"))

    def test_i18n_keys_match(self):
        txt = read("i18n.js")
        el = txt[txt.index("  el: {"):txt.index("  en: {")]
        en = txt[txt.index("  en: {"):]
        keys = lambda block: set(re.findall(r"^\s{4}(\w+):", block, re.M))
        self.assertEqual(keys(el), keys(en))
        for k in ("fromLabel", "fromPlaceholder", "giftFrom", "giftAnon", "wipeHint", "saveShelf",
                  "savedShelf", "shelf", "shelfEmpty", "unknownSender"):
            self.assertIn(k, keys(el))
        self.assertIn("{name}", re.search(r"giftFrom: \"([^\"]*)\"", el).group(1))
        self.assertIn("{name}", re.search(r"giftFrom: \"([^\"]*)\"", en).group(1))

    def test_frost_erases_and_threshold(self):
        f = read("frost.js")
        self.assertIn("destination-out", f)
        self.assertIn("REVEAL_AT = 0.5", f)
        self.assertIn("prefers-reduced-motion", f)
        self.assertIn("pointermove", f)
        self.assertIn("pointerdown", f)
        self.assertNotIn("getImageData", f)  # coverage is tracked on a grid, no pixel read-back
        css = read("style.css")
        self.assertRegex(css, r"#frost\s*\{[^}]*touch-action:\s*none")

    def test_no_innerhtml_in_new_code(self):
        for f in ("frost.js", "shelf.js", "app.js"):
            self.assertNotIn("innerHTML", read(f), f)
        self.assertIn("textContent = group.name", read("shelf.js"))
        self.assertIn('t("giftFrom").replace("{name}", from)', read("app.js"))

    def test_shelf_stores_only_id_name_date(self):
        s = read("shelf.js")
        self.assertIn("{ id, from: from || \"\", saved }", s)
        self.assertEqual(s.count("localStorage.setItem"), 2)  # one per key: shelf and outbox
        self.assertIn('"sg-shelf"', s)
        # shared load, shelf save, outbox save (storage) + clipboard, execCommand, Intl format (non-storage)
        self.assertEqual(s.count("try {"), 6)
        self.assertEqual(s.count("catch { return false; }"), 2)  # both saves swallow quota errors

    def test_outbox_thumbs_dates_and_makeown(self):
        s, app, html = read("shelf.js"), read("app.js"), read("index.html")
        for needle in ('"sg-outbox"', "saveToOutbox", "loadOutbox", "Intl.DateTimeFormat",
                       'loading = "lazy"', "/photo", 'role", "tab"', "navigator.share"):
            self.assertIn(needle, s)
        self.assertNotIn("innerHTML", s)
        self.assertNotIn("toLocaleDateString()", s)
        self.assertNotIn("slice(0, 10)", s)  # full timestamp, shown in local time
        self.assertLess(app.index("saveToOutbox(m[1]"), app.index('$("result").hidden = false'))
        self.assertIn("lang: getLang()", app)
        m = re.search(r'<a id="makeOwn"[^>]*>', html)
        self.assertIsNotNone(m)
        self.assertIn("hidden", m.group(0))
        rev = app[app.index("const revealed"):app.index('$("save").addEventListener')]
        self.assertIn('$("makeOwn").hidden = false', rev)

    def test_new_i18n_keys(self):
        txt = read("i18n.js")
        el = txt[txt.index("  el: {"):txt.index("  en: {")]
        en = txt[txt.index("  en: {"):]
        for k in ("tabReceived", "tabOutbox", "outboxEmpty", "copyLink", "shareLink", "makeOwn"):
            self.assertRegex(el, re.compile(rf"^\s{{4}}{k}:", re.M), k)
            self.assertRegex(en, re.compile(rf"^\s{{4}}{k}:", re.M), k)
        self.assertIn("getLang", txt)

    def test_photo_endpoint_supports_thumbnails(self):
        r, _ = self.req("GET", "/shelf")
        self.assertEqual(r.status, 200)
        r, _ = self.req("GET", "/static/shelf.js")
        self.assertEqual(r.status, 200)

    def test_service_worker_precaches_new_files(self):
        sw = read("sw.js")
        for f in self.NEW:
            self.assertIn("/static/" + f, sw)

    def test_editor_has_from_field(self):
        m = re.search(r'<input id="from"[^>]*>', read("index.html"))
        self.assertIsNotNone(m)
        self.assertIn('maxlength="40"', m.group(0))
        self.assertIn("c.from = from", read("app.js"))

    def test_dropdowns_replaced_by_part_picker(self):
        html = read("index.html")
        self.assertNotRegex(html, r'<select id="shape"')
        self.assertNotRegex(html, r'<select id="base"')
        self.assertEqual(re.findall(r"<select\b[^>]*>", html), ['<select id="lang" aria-label="Language">'])
        for part in ("glass", "figure", "ring", "base"):
            self.assertRegex(html, rf'<button[^>]*class="part"[^>]*data-part="{part}"')
        self.assertRegex(html, r'<button[^>]*id="done"[^>]*data-i18n="ready"')
        m = re.search(r'<input id="engraving"[^>]*>', html)
        self.assertIsNotNone(m)
        self.assertIn('maxlength="30"', m.group(0))
        for v in ("plaque", "sphere", "cutout", "wood", "gold", "ice"):
            self.assertRegex(html, rf'class="chip"[^>]*data-value="{v}"')
        a = read("app.js")
        self.assertNotIn('$("shape")', a)
        self.assertNotIn('$("base")', a)

    def test_globe_parts_ring_and_open_view(self):
        g = read("globe.js")
        for frag in ("setEngraving(", "setOpen(", "Raycaster", "userData.part", "OPEN_DY", "TAP_SLOP",
                     "prefers-reduced-motion", "fitCamera(w, h, top + FIT_MARGIN, bottom - FIT_MARGIN, open)"):
            self.assertIn(frag, g)
        for part in ("glass", "figure", "ring", "base"):
            self.assertIn(f'"{part}"', g)
        self.assertIn("Math.hypot(e.clientX - sx, e.clientY - sy) < TAP_SLOP", g)  # a drag is not a pick
        a = read("app.js")
        self.assertIn("globe.setEngraving(", a)
        self.assertIn("globe.onPick = showPart", a)
        self.assertIn("c.engraving = engraving", a)
        self.assertIn("slice(0, ENGRAVING_MAX)", a)  # counts code points like the server
        self.assertIn("ENGRAVING_MAX = 30", a)

    def test_premium_not_hardcoded_in_client(self):
        a = read("app.js")
        self.assertIn("/api/options", a)
        for word in ('"gold"', '"ice"', "'gold'", "'ice'"):
            self.assertNotIn(word, a)
        self.assertNotIn("premium:", a)  # the client never sends a premium flag
        self.assertNotIn("innerHTML", a)

    def test_premium_i18n_keys(self):
        txt = read("i18n.js")
        el = txt[txt.index("  el: {"):txt.index("  en: {")]
        en = txt[txt.index("  en: {"):]
        for k in ("ready", "parts", "partGlass", "partFigure", "partRing", "partBase", "premium", "engraving",
                  "engravingPlaceholder"):
            self.assertRegex(el, re.compile(rf"^\s{{4}}{k}:", re.M), k)
            self.assertRegex(en, re.compile(rf"^\s{{4}}{k}:", re.M), k)
        for text in ('shapePlaque: "Πινακίδα"', 'baseWood: "Ξύλο"', 'baseIce: "Πάγος"', 'ready: "Έτοιμο"',
                     'shapePlaque: "Sign"', 'baseWood: "Wood"', 'baseIce: "Ice"', 'premium: "Premium"'):
            self.assertIn(text, txt)

    def test_gift_page_applies_engraving(self):
        a = read("app.js")
        apply_cfg = a[a.index("function applyConfig"):a.index("function placeholder")]
        self.assertIn("globe.setEngraving(", apply_cfg)
        view = a[a.index("async function initView"):a.index("// ---- editor mode")]
        self.assertIn("applyConfig(config)", view)

    def test_no_cdn_in_new_files(self):
        for f in self.NEW:
            txt = read(f).lower()
            for word in ("cdn", "unpkg", "jsdelivr", "http://", "https://"):
                self.assertNotIn(word, txt, f)


if __name__ == "__main__":
    unittest.main()
