"""The page in three languages: every text the page can show has a Chinese
and a French translation, the dictionaries the page loads are the ones
built from them, and the language layer translates whole strings,
templates and plurals without touching code."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "rocqpacta" / "web"
TOOLS = ROOT / "tools"


class Dictionaries(unittest.TestCase):
    def test_every_text_has_a_translation(self):
        done = subprocess.run([sys.executable, str(TOOLS / "i18n_build.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_the_page_loads_what_was_built(self):
        for lang in ("zh", "fr"):
            data = json.loads((TOOLS / "i18n" / ("%s.json" % lang)).read_text(encoding="utf-8"))
            text = (WEB / ("lang-%s.js" % lang)).read_text(encoding="utf-8")
            body = json.loads(text[text.index("= {") + 2:text.rstrip().rindex(";")])
            self.assertEqual(body["strings"], data["strings"], lang)
            self.assertEqual(body["nouns"], data["nouns"], lang)


@unittest.skipUnless(shutil.which("node"), "needs node")
class Layer(unittest.TestCase):
    """i18n.js run under node, with just enough of a browser around it."""

    def run_js(self, lang, script):
        stub = """
var store = {'rocq-pacta-lang': %s};
global.window = global;
global.localStorage = { getItem: function (k) { return store[k] || null; }, setItem: function () {} };
global.document = { readyState: 'complete', documentElement: {}, body: null, addEventListener: function () {} };
global.MutationObserver = function () { this.observe = function () {}; };
""" % json.dumps(lang)
        code = stub + "\n".join((WEB / f).read_text(encoding="utf-8") for f in ("lang-zh.js", "lang-fr.js")) \
            + "\nwindow.I18N = undefined;\n" + (WEB / "i18n.js").read_text(encoding="utf-8").replace("else start();", "") \
            + "\n" + script
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(d), True)
        (d / "t.js").write_text(code, encoding="utf-8")
        out = subprocess.run(["node", str(d / "t.js")], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_english_is_left_alone(self):
        r = self.run_js("en", "console.log(JSON.stringify([I18N.t('Final check'), I18N.plural(3, 'proof', '3 proofs')]))")
        self.assertEqual(r, ["Final check", "3 proofs"])

    def test_strings_templates_and_plurals(self):
        for lang in ("zh", "fr"):
            strings = json.loads((TOOLS / "i18n" / ("%s.json" % lang)).read_text(encoding="utf-8"))["strings"]
            template = next(k for k in sorted(strings) if re.findall(r"\{\d+\}", k) == ["{0}"]
                            and k[0].isupper() and len(k) > 20 and strings[k] != k)
            filled = template.replace("{0}", "42")
            r = self.run_js(lang, """console.log(JSON.stringify([
                I18N.t('Final check'), I18N.t('  Final check  '), I18N.t(%s),
                I18N.plural(1, 'proof', '1 proof'), I18N.plural(3, 'proof', '3 proofs'),
                I18N.t('Theorem foo : 1 + 1 = 2.')]))""" % json.dumps(filled))
            self.assertEqual(r[0], strings["Final check"], lang)
            self.assertEqual(r[1], "  " + strings["Final check"] + "  ", lang)     # spacing kept
            self.assertNotEqual(r[2], filled, (lang, template))                       # a template applies
            self.assertIn("42", r[2], lang)                                             # with its value
            self.assertTrue(r[3].startswith("1 ") and r[4].startswith("3 "), r)
            self.assertNotEqual(r[4], "3 proofs", lang)
            self.assertEqual(r[5], "Theorem foo : 1 + 1 = 2.")                           # code is not a key


if __name__ == "__main__":
    unittest.main()
