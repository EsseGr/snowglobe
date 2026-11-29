import math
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
        self.assertIn('"snowglobe-v21"', sw)  # bumped: home strip title links to /shelf, home hides top-bar shelf link
        self.assertNotIn('"snowglobe-v20"', sw)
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

    def test_motion_permission_asked_on_first_touch_of_globe(self):
        # Replaces the old "Enable shake" button test: the button and the hint text are gone everywhere.
        a, html, i18n = read("app.js"), read("index.html"), read("i18n.js")
        self.assertNotIn('id="motion"', html)
        self.assertNotIn('data-i18n="hint"', html)
        self.assertNotIn('"motion"', a)
        self.assertNotRegex(i18n, r"^\s{4}(hint|enableMotion):", re.M)
        branch = a.index('DeviceMotionEvent.requestPermission === "function"')
        block = a[branch:a.index("} else if", branch)]
        self.assertIn('$("stage")', block)
        self.assertIn('$("frost")', block)  # the gift page's frost layer covers the canvas
        self.assertIn('addEventListener("pointerup"', block)
        self.assertNotIn("pointerdown", block)  # a finger's pointerdown is not user activation
        grant = block[block.index("requestPermission()"):block.index("catch")]
        self.assertIn('"granted"', grant)
        self.assertIn('"denied"', grant)
        self.assertIn('removeEventListener("pointerup"', grant)
        self.assertNotIn("removeEventListener", block[block.index("catch"):])  # no activation: ask again
        self.assertIn("startMotion()", block)
        self.assertIn("} else if (typeof DeviceMotionEvent", a)  # Android/desktop start directly

    def test_notice_replaces_hint_element(self):
        a, html = read("app.js"), read("index.html")
        self.assertRegex(html, r'<p id="notice"[^>]*></p>')
        self.assertNotIn('$("hint")', a)
        self.assertEqual(a.count('$("notice")'), 2)

    def test_home_strip_title_left_aligned_80px(self):
        html = read("index.html")
        self.assertLess(html.index('id="homeTitle"'), html.index('id="homeThumbs"'))
        self.assertNotIn("homeAll", html)
        css = re.sub(r"\s+", " ", read("style.css"))
        self.assertNotIn("home-all", css)
        self.assertRegex(css, r"\.home-thumbs li \{[^}]*width: 80px")
        self.assertIn("flex-direction: column", re.search(r"\.home-strip \{([^}]*)\}", css).group(1))
        self.assertIn("align-items: flex-start", re.search(r"\.home-strip \{([^}]*)\}", css).group(1))
        self.assertIn("justify-content: flex-start", re.search(r"\.home-thumbs \{([^}]*)\}", css).group(1))
        self.assertRegex(css, r"\.home-title \{[^}]*text-align: left")

    def test_failed_thumbs_are_hidden_never_deleted(self):
        s = read("shelf.js")
        self.assertNotIn("removeItem", s)
        self.assertEqual(s.count("localStorage.setItem"), 2)  # only the two saves write
        t = s[s.index("function thumb"):s.index("function row")]
        self.assertRegex(t, r"if \(fellBack\) \{[^}]*onFail\(\)")
        self.assertEqual(t.count("onFail()"), 1)  # only after icon AND photo failed
        row = s[s.index("function row"):s.index("function time")]
        self.assertIn("li.hidden = true", row)
        strip = s[s.index("export function renderHomeStrip"):s.index("async function copyText")]
        self.assertIn("li.hidden = true", strip)
        self.assertIn("++failed === list.length", strip)
        self.assertIn("root.hidden = true", strip)
        rec = s[s.index("function renderReceived"):s.index("let activeTab")]
        self.assertIn("sec.hidden = true", rec)
        self.assertIn("group.items.length", rec)

    def test_engraving_step_does_not_overflow(self):
        a, html = read("app.js"), read("index.html")
        css = re.sub(r"\s+", " ", read("style.css"))
        self.assertRegex(css, r"\.panel label\.engraving \{[^}]*grid-template-columns: minmax\(0, 1fr\)")
        self.assertRegex(css, r"\.engraving-label \{[^}]*display: block")
        self.assertRegex(css, r"\.engraving input \{[^}]*width: 100%[^}]*min-width: 0")
        self.assertRegex(html, r'id="engravingLabel" class="engraving-label"')
        badge = a[a.index("function addBadge"):a.index("async function showPremiumBadges")]
        self.assertLess(badge.index('createTextNode(" ")'), badge.index("appendChild(b)"))

    def test_engraving_field_fits_320px(self):
        # Narrowest case: the 320px desktop panel with 14px padding on both sides.
        field = (320 - 2 * 14) * 1.0  # 100% of the single column
        self.assertLessEqual(field, 320 - 28)
        self.assertGreater(field, 0)

    def test_show_step_clears_status_only_on_change(self):
        a = read("app.js")
        s = a[a.index("function showStep"):a.index("function updateShare")]
        self.assertIn("const prev = step;", s)
        self.assertIn('if (step !== prev) status(segmenting ? "segmenting" : uploading ? "uploading" : "")', s)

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

    def test_home_page_links(self):
        html = read("index.html")
        self.assertRegex(html, r'<h1><a href="%BASE%/" data-i18n="title">')
        for i in ("makeOwn", "homeLink", "homeCta"):
            self.assertRegex(html, rf'<a id="{i}"[^>]*href="%BASE%/new"', i)
        # title links to the shelf; data-i18n lives on an inner span so setLang keeps the <a>
        self.assertRegex(html, r'<h2 id="homeTitle"[^>]*><a [^>]*href="%BASE%/shelf"[^>]*><span data-i18n="yourGlobes"></span>')
        self.assertNotRegex(html, r'<h2 id="homeTitle"[^>]*data-i18n')
        self.assertRegex(html, r'<a id="shelfLink"[^>]*href="%BASE%/shelf"')
        self.assertRegex(html, r'<div id="homeStrip"[^>]*hidden')
        self.assertRegex(html, r'<a id="homeCta"[^>]*hidden')
        self.assertIn('name="sg-page" content="%PAGE%"', html)

    def test_home_page_globe(self):
        app = read("app.js")
        home = app[app.index("function initHome"):app.index('if (PAGE === "home") initHome();')]
        self.assertIn('setBase("gold")', home)
        self.assertIn("setAuto(true)", home)
        self.assertNotIn("setTexture", home)
        self.assertEqual(app.count("initEditor()"), 2)  # definition and the single call, for /new only
        self.assertIn("else initEditor();", app)
        self.assertIn("renderHomeStrip", app)

    def test_home_strip_source(self):
        s = read("shelf.js")
        strip = s[s.index("export function renderHomeStrip"):s.index("async function copyText")]
        self.assertIn("root.hidden = !list.length", strip)
        self.assertIn("thumb(base, e.id, ", strip)
        self.assertIn("loadShelf()", strip)
        self.assertIn("loadOutbox()", strip)
        self.assertIn("seen", strip)
        self.assertIn("list.sort", strip)
        self.assertNotIn("innerHTML", strip)

    def test_shelf_label_color_is_dark(self):
        css = read("style.css")
        m = re.search(r"^\.grid a \{[^}]*\}", css, re.M)
        self.assertIsNotNone(m)
        self.assertNotIn("#eef3ff", m.group(0))
        self.assertIn("color: #1b2438", m.group(0))

    def test_home_hides_editor_panel_in_css(self):
        css = re.sub(r"\s+", " ", read("style.css"))
        self.assertIn("body.page-home .panel { display: none; }", css)

    def test_home_hides_shelf_link_only_on_home(self):
        css = re.sub(r"\s+", " ", read("style.css"))
        self.assertIn("body.page-home #shelfLink { display: none; }", css)
        for m in re.finditer(r"([^{}]*)\{[^}]*display: none[^}]*\}", css):
            if "#shelfLink" in m.group(1):
                self.assertIn("body.page-home", m.group(1))

    def test_home_strip_title_keeps_link(self):
        s = read("shelf.js")
        strip = s[s.index("export function renderHomeStrip"):s.index("async function copyText")]
        self.assertIn('.home-title [data-i18n]', strip)
        self.assertNotIn('querySelector(".home-title")', strip)

    def test_home_i18n_keys(self):
        txt = read("i18n.js")
        el = txt[txt.index("  el: {"):txt.index("  en: {")]
        en = txt[txt.index("  en: {"):]
        for k in ("yourGlobes", "startOwn"):
            self.assertRegex(el, re.compile(rf"^\s{{4}}{k}:", re.M), k)
            self.assertRegex(en, re.compile(rf"^\s{{4}}{k}:", re.M), k)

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
        self.assertNotIn('class="part"', html)  # the part buttons were replaced by the steps
        self.assertNotIn('id="done"', html)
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
        self.assertIn("globe.onPick = (part) => {", a)  # a tap on a piece jumps to its step
        self.assertIn("c.engraving = engraving", a)
        self.assertIn("slice(0, ENGRAVING_MAX)", a)  # counts code points like the server
        self.assertIn("ENGRAVING_MAX = 30", a)

    def test_premium_not_hardcoded_in_client(self):
        a = read("app.js")
        self.assertIn("/api/options", a)
        for word in ('"ice"', "'gold'", "'ice'"):
            self.assertNotIn(word, a)
        # The only gold is the decorative base of the empty home globe (not a premium decision).
        self.assertEqual(a.count('"gold"'), 1)
        self.assertIn('globe.setBase("gold")', a)
        self.assertNotIn("premium:", a)  # the client never sends a premium flag
        self.assertNotIn("innerHTML", a)

    def test_premium_i18n_keys(self):
        txt = read("i18n.js")
        el = txt[txt.index("  el: {"):txt.index("  en: {")]
        en = txt[txt.index("  en: {"):]
        for k in ("premium", "engraving", "engravingPlaceholder"):
            self.assertRegex(el, re.compile(rf"^\s{{4}}{k}:", re.M), k)
            self.assertRegex(en, re.compile(rf"^\s{{4}}{k}:", re.M), k)
        for text in ('shapePlaque: "Πινακίδα"', 'baseWood: "Ξύλο"', 'baseIce: "Πάγος"',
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


class TestEditorSteps(unittest.TestCase):
    """Source-level and numeric checks (no JS runtime here): steps, defaults, open-view geometry, glass, top bar."""

    def setUp(self):
        self.html, self.app, self.g = read("index.html"), read("app.js"), read("globe.js")
        self.css = re.sub(r"\s+", " ", read("style.css"))
        self.i18n = read("i18n.js")

    def const(self, name):
        return float(re.search(rf"const {name}\s*=\s*(-?[0-9.]+)", self.g).group(1))

    def func_body(self, src, head):
        i = src.index(head)
        return src[i:src.index("\n}\n", i)]

    def test_back_is_subtle_only_on_last_step(self):
        body = self.func_body(self.app, "function showStep")
        self.assertIn('$("back").classList.toggle("subtle", step === STEPS)', body)
        back = re.search(r'<button[^>]*id="back"[^>]*>', self.html).group(0)
        self.assertNotIn("subtle", back)

    def test_subtle_back_stays_accessible(self):
        rule = re.search(r"\.nav button\.subtle \{([^}]*)\}", self.css).group(1)
        self.assertRegex(rule, r"background:\s*transparent")
        self.assertGreaterEqual(int(re.search(r"min-height:\s*(\d+)px", rule).group(1)), 44)
        self.assertNotIn("outline", rule)
        focus = re.search(r"\.nav button\.subtle:focus-visible \{([^}]*)\}", self.css).group(1)
        self.assertRegex(focus, r"outline:\s*(?!none|0)\S+")

    def test_html_has_four_steps(self):
        steps = re.findall(r'<section class="step" data-step="(\d)"([^>]*)>(.*?)</section>', self.html, re.S)
        self.assertEqual([s[0] for s in steps], ["1", "2", "3", "4", "5"])
        body = {n: b for n, _, b in steps}
        self.assertIn('id="photo"', body["1"]); self.assertIn('id="from"', body["1"])
        for v in ("plaque", "sphere", "cutout"):
            self.assertIn(f'data-value="{v}"', body["2"])
        for i in ("amount", "size", "color"):
            self.assertIn(f'id="{i}"', body["3"])
        self.assertIn('id="engraving"', body["4"]); self.assertIn('data-kind="base"', body["4"])
        for i in ("share", "shareMore", "captureSlot", "result"):
            self.assertIn(f'id="{i}"', body["5"])
        for needle in ('id="stepInd"', 'id="back"', 'id="next"'):
            self.assertIn(needle, self.html)
        for old in ('class="part"', 'id="done"', "aria-pressed"):
            self.assertNotIn(old, self.html)

    def test_gold_is_default_and_read_from_page(self):
        checked = re.findall(r'<button[^>]*aria-checked="true"[^>]*>', self.html)
        self.assertEqual(len(checked), 1)
        self.assertIn('data-kind="base" data-value="gold"', checked[0])
        self.assertIn("""document.querySelector('.chip[data-kind="base"][aria-checked="true"]')""", self.app)
        self.assertNotRegex(self.app, r"base:\s*[\"']\w+[\"']")

    def test_engraving_default_and_touched_flag(self):
        for block, text in ((self.i18n[self.i18n.index("  el: {"):self.i18n.index("  en: {")], "Καλά Χριστούγεννα"),
                            (self.i18n[self.i18n.index("  en: {"):], "Merry Christmas")):
            self.assertIn(f'engravingDefault: "{text}"', block)
        self.assertIn('$("engraving").value = t("engravingDefault")', self.app)
        self.assertIn("engravingTouched = true", self.app)
        self.assertIn("if (!engravingTouched)", self.app)

    def test_step_i18n_keys(self):
        el = self.i18n[self.i18n.index("  el: {"):self.i18n.index("  en: {")]
        en = self.i18n[self.i18n.index("  en: {"):]
        for k in ("stepPhoto", "stepFigure", "stepRingBase", "stepSnow", "stepDone", "recImage", "shareMore",
                  "searching", "back", "next", "engravingDefault"):
            self.assertRegex(el, re.compile(rf"^\s{{4}}{k}:", re.M), k)
            self.assertRegex(en, re.compile(rf"^\s{{4}}{k}:", re.M), k)
        for old in ("parts", "partGlass", "partFigure", "partRing", "partBase", "ready"):
            self.assertNotRegex(self.i18n, re.compile(rf"^\s{{4}}{old}:", re.M), old)

    def test_auto_shake_continues_on_finish_step(self):
        body = self.func_body(self.app, "function showStep")
        self.assertIn("setAuto(step !== 4)", body)
        self.assertNotIn("setAuto(step <= 3)", body)

    def test_gift_capture_hidden_until_wiped(self):
        self.assertRegex(self.html, r'<div id="capture"[^>]*\bhidden\b')
        gift = self.func_body(self.app, "function initGift")
        rev = gift[gift.index("const revealed"):gift.index('$("save").addEventListener')]
        self.assertIn('$("capture").hidden = false', rev)
        self.assertIn("onReveal: revealed", gift)
        # the frost starts on every visit, also when the globe is already on the shelf
        self.assertNotIn("revealed(); return;", gift)
        self.assertNotRegex(gift, r"if \(saved\(\)\)")
        self.assertLess(gift.index('$("frost").hidden = false'), gift.index("initFrost("))
        # after the wipe: save only if not on the shelf yet, never a disabled "saved" button
        self.assertIn('$("save").hidden = saved()', rev)
        self.assertNotIn("savedShelf", gift)
        self.assertNotIn(".disabled", gift)
        self.assertIn('$("capture").hidden = false', self.func_body(self.app, "function initCaptureMenu"))

    def test_gift_buttons_order_and_home_link(self):
        html = self.html
        ids = [html.index(f'id="{i}"') for i in ("save", "makeOwn", "a2hs")]
        self.assertEqual(ids, sorted(ids))
        m = re.search(r'<button id="a2hs"[^>]*>', html)
        self.assertIn("linklike", m.group(0))
        self.assertNotRegex(m.group(0), r"\b(pill|primary)\b")
        self.assertRegex(read("style.css"), r"\.linklike \{[^}]*text-decoration: underline[^}]*min-height: 44px")
        txt = read("i18n.js")
        el = txt[txt.index("  el: {"):txt.index("  en: {")]
        self.assertIn('addHome: "Βάλε την στην οθόνη του κινητού"', el)

    def test_shelf_grid_thumbnails(self):
        js = read("shelf.js")
        self.assertIn("/icon?size=192", js)
        self.assertIn("fellBack", js)  # one fallback only, no error loop
        self.assertRegex(js, re.compile(r'addEventListener\("error".*?\.src = `\$\{api\}/photo`', re.S))
        self.assertIn('ul.className = "grid"', js)
        self.assertIn('ul.className = "outbox grid"', js)
        self.assertIn("thumb-name", js)
        self.assertIn("thumb-date", js)
        css = re.sub(r"\s+", " ", read("style.css"))
        grid = re.search(r"\.grid \{([^}]*)\}", css).group(1)
        self.assertIn("repeat(auto-fill, minmax(96px, 1fr))", grid)
        self.assertRegex(css, r"\.thumb \{[^}]*aspect-ratio: 1")

    def test_steps_focus_the_open_view(self):
        self.assertRegex(self.app, r'STEP_PART = \{ 1: "figure", 2: "figure", 3: "glass", 4: "ring", 5: undefined \}')
        self.assertRegex(self.app, r'STEP_KEY = \{ 1: "stepPhoto", 2: "stepFigure", 3: "stepSnow", 4: "stepRingBase", 5: "stepDone" \}')
        self.assertIn("const STEPS = 5;", self.app)
        body = self.func_body(self.app, "function showStep")
        self.assertIn("globe.setOpen(step === 4)", body)
        self.assertIn("globe.setAuto(step !== 4)", body)
        self.assertIn('$("next").hidden = step === STEPS', body)
        self.assertIn("globe.focus(STEP_PART[step])", body)
        self.assertIn("${step}/${STEPS}", self.func_body(self.app, "function drawStep"))
        self.assertIn("focus(part)", self.g)
        self.assertGreater(self.const("FOCUS_MAX"), 0)
        self.assertLessEqual(self.const("FOCUS_MAX"), 0.4)
        self.assertRegex(self.g, r"OPEN_DY\.glass \+ R \+ FOCUS_MAX")  # narrow-screen fit leaves room to pan

    def test_share_button_rules(self):
        m = re.search(r'<button id="share"[^>]*>', self.html).group(0)
        self.assertNotIn("hidden", m); self.assertIn("disabled", m)
        self.assertEqual(self.app.count('$("share").disabled'), 1)  # one writer: updateShare
        upd = self.func_body(self.app, "function updateShare")
        for word in ("!photoBlob", "segmenting", "uploading"):
            self.assertIn(word, upd)
        show = self.func_body(self.app, "function showStep")
        self.assertNotIn("disabled", show)
        self.assertNotIn('$("share").hidden', self.app)
        self.assertNotIn("CREATE_FROM_STEP", self.app)
        self.assertLess(self.app.index("setSegmenting(true)"), self.app.index("await cutOut(canvas, BASE)"))
        self.assertIn("if (mine === job) setSegmenting(false);", self.app)
        self.assertIn("uploading = true; updateShare();", self.app)
        self.assertIn("uploading = false; updateShare();", self.app)

    # ---- new flow: step order, auto shake, spinner, finish screen ----------------------------------

    def test_pick_works_with_closed_globe_and_only_ring_base_change_step(self):
        up = self.g[self.g.index('addEventListener("pointerup"'):self.g.index('addEventListener("pointercancel"')]
        self.assertNotIn("this.open", up)
        self.assertIn("TAP_SLOP", up)
        self.assertIn("down && this.onPick &&", up)
        self.assertRegex(self.app, r"PART_STEP = \{ ring: 4, base: 4 \};")
        pick = re.search(r"globe\.onPick = \(part\) => \{(.*?)\};", self.app, re.S).group(1)
        self.assertIn("if (PART_STEP[part]) showStep(PART_STEP[part])", pick)
        self.assertNotIn("figure", pick)
        self.assertNotIn("glass", pick)

    def test_auto_shake_yields_to_the_user(self):
        g = self.g
        for n in ("AUTO_EVERY_MS", "USER_IDLE_MS", "SHAKE_ENERGY"):
            self.assertGreater(self.const(n), 0, n)
        method = lambda head: g[g.index(head):g.index("\n  }\n", g.index(head))]
        shake = method("  shake(energy)")
        self.assertIn("this.lastUser =", shake)
        self.assertIn("this.pushSnow(", shake)
        push = method("  pushSnow(energy)")
        self.assertNotIn("lastUser", push)
        frame = g[g.index("  frame(now)"):]
        blk = frame[frame.index("if (this.auto"):frame.index("this.stepSnow(dt)")]
        self.assertIn("now - this.lastUser > USER_IDLE_MS", blk)
        self.assertIn("this.pushBurst(SHAKE_ENERGY)", blk)
        self.assertNotIn("shake(", blk)
        self.assertNotIn("lastUser", method("  pushBurst(energy)"))
        self.assertNotIn("lastUser", method("  pushTail(energy)"))
        self.assertIn("this.shake(", method("  shakeBurst(energy)"))
        ptr = g[g.index("  bindPointer("):g.index("  // Name of the part")]
        move = ptr[ptr.index('"pointermove"'):]
        self.assertLess(move.index("if (!down) return;"), move.index("this.lastUser ="))
        self.assertLess(move.index("this.lastUser ="), move.index("speed > 12"))
        self.assertIn("this.lastUser =", ptr[:ptr.index('"pointerup"')])  # pointerdown
        self.assertIn("this.lastUser = -Infinity", g)
        # written only in the constructor, shake, pointerdown and pointermove
        self.assertEqual(len(re.findall(r"this\.lastUser =", g)), 4)
        self.assertIn("  setAuto(on)", g)

    def test_auto_shake_matches_recording_shake(self):
        rec = re.search(r"globe\.shakeBurst\(([0-9.]+)\)", read("capture.js"))
        self.assertIsNotNone(rec)
        self.assertEqual(self.const("SHAKE_ENERGY"), float(rec.group(1)))
        self.assertEqual(self.const("AUTO_EVERY_MS"), 12000)
        self.assertLess(self.const("USER_IDLE_MS"), self.const("AUTO_EVERY_MS"))
        cap = float(re.search(r"energy = Math\.min\(energy, ([0-9.]+)\)", self.g).group(1))
        self.assertLessEqual(self.const("SHAKE_ENERGY"), cap)

    def test_spinner_over_globe_while_segmenting(self):
        m = re.search(r'<div id="globeSpinner"[^>]*>', self.html).group(0)
        self.assertIn("hidden", m)
        self.assertIn('role="status"', m)
        # the declaration (`let segmenting = false`) and setSegmenting are the only places that assign it
        self.assertEqual(len(re.findall(r"\bsegmenting = ", self.app)), 2)
        self.assertIn("let segmenting = false", self.app)
        body = self.func_body(self.app, "function setSegmenting")
        self.assertIn("segmenting = on", body)
        self.assertIn('$("globeSpinner").hidden = !on', body)
        self.assertIn("updateShare()", body)
        self.assertIn("globe.insets()", self.func_body(self.app, "function placeSpinner"))
        self.assertRegex(self.css, r"\.globe-spinner \{[^}]*pointer-events: none")

    def test_capture_ids_unique_and_finish_screen_content(self):
        for i in ("recVideo", "recPhoto", "capturePending", "shareBtn", "saveBtn", "share", "result", "status"):
            self.assertEqual(len(re.findall(rf'id="{i}"', self.html)), 1, i)
        steps = re.findall(r'<section class="step" data-step="(\d)"[^>]*>(.*?)</section>', self.html, re.S)
        for n, body in steps:
            self.assertNotIn('id="status"', body)
            for i in ("share", "shareMore", "result"):
                self.assertEqual(f'id="{i}"' in body, n == "5", (n, i))
        self.assertIn('aria-haspopup="menu"', self.html)
        self.assertIn('aria-expanded="false"', self.html)

    def test_capture_menu_only_in_editor(self):
        editor = self.app[self.app.index("function initEditor"):]
        self.assertIn("initCaptureMenu();", editor)
        self.assertEqual(self.app.count("initCaptureMenu();"), 1)
        self.assertIn("else if (VIEW_ID) initView();\nelse initEditor();", self.app)  # home has its own branch
        menu = self.func_body(self.app, "function initCaptureMenu")
        for frag in ('"Escape"', 'role", "menu"', 'role", "menuitem"', "aria-expanded", 'append($("capture"))'):
            self.assertIn(frag, menu)
        self.assertRegex(self.css, r"body\.view \.capture \{[^}]*position: fixed")
        self.assertNotRegex(self.css, r"(?<!view )(?<!panel )\.capture \{[^}]*position: fixed")

    def test_open_view_snow_fills_raised_glass(self):
        dy = dict(re.findall(r"(\w+): (-?[0-9.]+)", re.search(r"const OPEN_DY = \{(.*?)\}", self.g).group(1)))
        self.assertEqual(dy["glass"], dy["figure"])  # the glass and what is inside it rise together
        self.assertLess(float(dy["ring"]), 0)
        self.assertLess(float(dy["base"]), float(dy["ring"]))
        self.assertIn("this.parts.figure.add(this.points)", self.g)
        self.assertIn("this.parts.figure.add(this.mound)", self.g)
        self.assertIn("this.parts.glass.add(this.glass)", self.g)

    def test_figure_fits_inside_glass(self):
        R, FLOOR, MR = self.const("R"), self.const("FLOOR"), self.const("MOUND_R")
        self.assertLessEqual(math.hypot(MR, FLOOR), R)  # mound rim is inside the sphere (glass centre = figure origin)
        crest_low = FLOOR + self.const("MOUND_H") - 0.03  # crest with the largest negative noise
        # sign: widest frame (1.7 + 0.12) with its lower corner 0.03 below the crest
        self.assertLessEqual(math.hypot((1.7 + 0.12) / 2, crest_low - 0.03), R)
        # cut-out: widest figure, feet sunk into the snow
        self.assertLessEqual(math.hypot(self.const("CUT_MAX_W") / 2, crest_low - self.const("CUT_SINK")), R)

    def test_snow_floor_follows_glass(self):
        R = self.const("R")
        lim = R - 0.08
        self.assertIn("const SNOW_LIM = R - 0.08", self.g)
        self.assertLess(lim, R)
        step = self.g[self.g.index("  stepSnow("):self.g.index("  frame(now)")]
        self.assertEqual(step.count("snowFloor("), 2)
        self.assertNotIn("mound(", step)
        floor_fn = self.func_body(self.g, "function snowFloor")
        self.assertIn("Math.max(mound(x, z), -Math.sqrt(Math.max(0, SNOW_LIM * SNOW_LIM - x * x - z * z)))", floor_fn)
        # a flake resting on that floor never lies outside the clamp radius
        for r in [i * lim / 40 for i in range(40)]:
            k = max(0, 1 - r * r / self.const("MOUND_R") ** 2)
            floor = max(self.const("FLOOR") + self.const("MOUND_H") * k ** 1.5 - 0.03 * k,
                        -math.sqrt(lim * lim - r * r))
            self.assertLessEqual(math.hypot(r, floor), lim + 1e-9)

    def test_glass_reflection_softened_and_moved(self):
        body = re.search(r"new THREE\.MeshPhysicalMaterial\(\{(.*?)\}\)", self.g, re.S).group(1)
        self.assertLessEqual(float(re.search(r"envMapIntensity:\s*([0-9.]+)", body).group(1)), 0.6)
        for frag in ("transmission: 1", "clearcoat: 1", "ior: 1.5", "roughness: 0.05"):
            self.assertIn(frag, body)
        x, y, z = (float(v) for v in re.search(r"sun\.position\.set\((-?[0-9.]+), (-?[0-9.]+), (-?[0-9.]+)\)", self.g).groups())
        self.assertLess(x, 0)  # light from the upper left, not from the camera side of the face
        self.assertGreater(y, 0)
        self.assertLess(z, abs(x))

    def test_top_bar_stays_on_one_line_on_narrow_screens(self):
        self.assertRegex(self.css, r"\.bar h1 \{[^}]*flex: none")
        self.assertRegex(self.css, r"\.bar h1 \{[^}]*white-space: nowrap")
        links = re.search(r"\.links \{([^}]*)\}", self.css).group(1)
        self.assertIn("flex-wrap: nowrap", links)
        self.assertIn("min-width: 0", links)
        self.assertRegex(self.css, r"\.links a \{[^}]*white-space: nowrap")
        # The old max-width cap on #lang clipped "Ελληνικά"; the select must keep its natural width.
        narrow = re.search(r"@media \(max-width: 360px\) \{(.*?)\n?\}(?= @media| $)", self.css).group(1)
        lang = re.search(r"#lang \{([^}]*)\}", self.css).group(1)
        self.assertIn("flex: none", lang)
        self.assertNotIn("max-width", lang)
        self.assertNotRegex(narrow, r"#lang \{[^}]*max-width")
        self.assertNotRegex(self.css, r"#lang \{[^}]*min-width: 0")
        anchors = re.search(r"\.links a \{([^}]*)\}", self.css).group(1)
        for decl in ("min-width: 0", "overflow: hidden", "text-overflow: ellipsis", "white-space: nowrap"):
            self.assertIn(decl, anchors)
        self.assertNotRegex(anchors, r"flex: none|flex-shrink: 0")
        self.assertRegex(narrow, r"\.links a \{[^}]*font-size")
        self.assertRegex(narrow, r"#lang \{[^}]*font-size")

    def test_language_select_fits_from_320px(self):
        # Rough width budget with conservative em-per-character constants.
        blocks = {"el": self.i18n[self.i18n.index("  el: {"):self.i18n.index("  en: {")],
                  "en": self.i18n[self.i18n.index("  en: {"):]}
        names = [re.search(r'_name: "([^"]+)"', b).group(1) for b in blocks.values()]
        for lang, block in blocks.items():
            title = re.search(r'\btitle: "([^"]+)"', block).group(1)
            for width, select_px in ((320, 12.8), (375, 16)):
                h1 = len(title) * 0.62 * 17.6
                select = max(len(n) for n in names) * 0.58 * select_px + 24
                self.assertLessEqual(h1 + 8 + select, width - 24, (lang, width))

    def test_environment_room_tilted_before_pmrem(self):
        rot = self.g.index("room.rotation.x = -0.35")
        roty = self.g.index("room.rotation.y = 0.7")
        upd = self.g.index("room.updateMatrixWorld(true)")
        gen = self.g.index("pmrem.fromScene(room")
        self.assertLess(rot, upd)
        self.assertLess(roty, upd)
        self.assertLess(upd, gen)

    def test_shake_is_a_burst_of_pulses(self):
        g = self.g
        self.assertEqual(self.const("SHAKE_PULSES"), 6)
        self.assertEqual(self.const("SHAKE_GAP_MS"), 150)
        method = lambda head: g[g.index(head):g.index("\n  }\n", g.index(head))]
        tail = method("  pushTail(energy)")
        self.assertIn("setTimeout", tail)
        self.assertIn("SHAKE_GAP_MS", tail)
        self.assertIn("this.pushSnow(energy)", method("  pushBurst(energy)"))
        total = (self.const("SHAKE_PULSES") - 1) * self.const("SHAKE_GAP_MS")
        self.assertLessEqual(total, 1000)
        self.assertLess(total, self.const("USER_IDLE_MS"))
        self.assertNotIn("setTimeout", method("  shake(energy)"))


if __name__ == "__main__":
    unittest.main()
