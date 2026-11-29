import re
import unittest
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
SERVER = Path(__file__).resolve().parent.parent / "app" / "server.py"


def read(rel):
    return (STATIC / rel).read_text(encoding="utf-8")


class TestCaptureStatic(unittest.TestCase):
    def test_buttons_in_page(self):
        html = read("index.html")
        self.assertIn('id="recVideo"', html)
        self.assertIn('id="recPhoto"', html)
        self.assertIn('data-i18n="recVideo"', html)
        self.assertIn('data-i18n="recPhoto"', html)

    def test_i18n_keys_in_both_languages(self):
        txt = read("i18n.js")
        el, en = txt.split("  en: {")
        for key in ("recVideo", "recPhoto", "recording", "errNoRecorder", "errCapture", "captureDone"):
            self.assertIn(f"{key}:", el, key)
            self.assertIn(f"{key}:", en, key)
        self.assertIn("{n}", el)
        self.assertIn("{n}", en)

    def test_mime_order_and_fallbacks(self):
        js = read("capture.js")
        # avc1 (H.264) first: plain "video/mp4" is VP9 in Chrome and does not open on iPhone/Mac/Instagram
        order = [js.index(m) for m in ('"video/mp4;codecs=avc1"', '"video/mp4"', '"video/webm;codecs=vp9"',
                                       '"video/webm;codecs=vp8"', '"video/webm"')]
        self.assertEqual(order, sorted(order))
        for word in ("isTypeSupported", "captureStream", "typeof MediaRecorder", "AbortError", "canShare",
                     "download", "toBlob", "extFor"):
            self.assertIn(word, js)
        self.assertRegex(js, r'return ""')

    def test_share_button_and_i18n(self):
        html = read("index.html")
        self.assertIn('id="shareBtn"', html)
        self.assertIn('id="saveBtn"', html)
        self.assertIn('data-i18n="shareFile"', html)
        self.assertIn('data-i18n="saveFile"', html)
        el, en = read("i18n.js").split("  en: {")
        for key in ("shareFile", "saveFile", "shareReady"):
            self.assertIn(f"{key}:", el, key)
            self.assertIn(f"{key}:", en, key)

    def test_deliver_never_downloads_after_failed_share(self):
        js = read("capture.js")
        self.assertIn('"needs-tap"', js)
        self.assertIn("export async function shareFile", js)
        self.assertIn("export function downloadFile", js)
        body = js[js.index("export async function deliver"):]
        self.assertIn("downloadFile(file)", body)
        self.assertNotIn("catch", body)
        share = js[js.index("export async function shareFile"):js.index("export async function deliver")]
        self.assertNotIn("downloadFile", share)

    def test_share_buttons_css(self):
        css = re.sub(r"\s+", " ", read("style.css"))
        m = re.search(r"\.capture #shareBtn, \.capture #saveBtn \{([^}]*)\}", css)
        self.assertIsNotNone(m)
        rule = m.group(1).replace(" ", "")
        self.assertIn("min-height:44px", rule)
        self.assertIn("min-width:44px", rule)
        self.assertRegex(css, r"\.capture #saveBtn \{")

    def test_no_upload_in_capture(self):
        js = read("capture.js")
        self.assertNotIn("fetch(", js)
        self.assertNotIn("XMLHttpRequest", js)

    def test_service_worker_and_css(self):
        self.assertIn("/static/capture.js", read("sw.js"))
        css = re.sub(r"\s+", " ", read("style.css"))
        m = re.search(r"\.capture button \{([^}]*)\}", css)
        self.assertIsNotNone(m)
        self.assertIn("min-height:44px", m.group(1).replace(" ", "").replace("min-height:44px", "min-height:44px"))
        self.assertIn("min-width:44px", m.group(1).replace(" ", ""))

    def test_server_csp_untouched(self):
        src = SERVER.read_text(encoding="utf-8")
        for m in re.finditer(r"script-src[^;\"']*", src):
            self.assertNotIn("blob:", m.group(0))


if __name__ == "__main__":
    unittest.main()
