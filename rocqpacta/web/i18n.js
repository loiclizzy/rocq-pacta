/* The page in English, Chinese or French. English is the default.

   The page is written in English. This file puts it into the reader's
   language as it reaches the screen, so that the code that builds the page
   stays one language and nothing it shows can be missed by a translation
   step: every text node and every title, placeholder and label is looked
   up as it is added.

   A dictionary (lang-zh.js, lang-fr.js) maps English to the language. A
   key is either a whole string, or a template where {0}, {1}… stand for the
   parts the page fills in ("Showing {0} of {1}"); the parts are translated
   on their own when they can be. Plurals are made where the page makes
   them (I18N.plural), because French and Chinese do not add an "s".

   Never translated: code, names and paths. Anything inside pre, code,
   textarea or kbd, inside an element with the class mono or quote, or
   marked translate="no". What the person or an agent wrote (a proposal's
   message, a comment) is shown as it was written.

   Changing the language reloads the page. */

(function () {
  'use strict';
  var LANGS = [['en', 'English'], ['zh', '中文'], ['fr', 'Français']];
  var lang = 'en';
  try { lang = localStorage.getItem('rocq-pacta-lang') || 'en'; } catch (e) { /* private mode */ }
  var dicts = window.ROCQ_LANG || {};
  if (lang !== 'en' && !dicts[lang]) lang = 'en';
  var D = lang === 'en' ? null : dicts[lang];
  var strings = D ? D.strings || {} : {};
  var nouns = D ? D.nouns || {} : {};
  try { document.documentElement.lang = lang === 'zh' ? 'zh-Hans' : lang; } catch (e) { /* not yet */ }

  // Templates, compiled once. Each is tried only on text that contains its
  // longest fixed part, so that a page of thousands of nodes stays fast.
  var templates = [];
  if (D) Object.keys(strings).forEach(function (key) {
    if (!/\{\d+\}/.test(key)) return;
    if (/[A-Za-z]\{\d+\}|\{\d+\}[A-Za-z]/.test(key)) return;   // a piece of a word ("{0}ies"), not a sentence
    var parts = key.split(/\{(\d+)\}/), order = [], re = '^', anchor = '';
    for (var i = 0; i < parts.length; i++) {
      if (i % 2) { order.push(+parts[i]); re += '([\\s\\S]*?)'; }
      else {
        re += parts[i].replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        if (parts[i].length > anchor.length) anchor = parts[i];
      }
    }
    if (anchor.trim().length < 2) return;           // "{0} {1}" says nothing to look for
    templates.push({ re: new RegExp(re + '$'), order: order, to: strings[key], anchor: anchor, size: anchor.length });
  });
  templates.sort(function (a, b) { return b.size - a.size; });

  function translate(text, depth) {
    if (!D || !text) return text;
    var m = /^(\s*)([\s\S]*?)(\s*)$/.exec(text), core = m[2];
    if (!core || !/[A-Za-z]/.test(core)) return text;
    var hit = strings[core];
    if (hit === undefined && (depth || 0) < 3) {
      // Of the templates that fit, the one whose filled-in parts do not run
      // across a separator: "{0} lines · {1}" rather than "{0} read so far"
      // for "1,517 lines · 2 read so far". Then the one with the most fixed text.
      var best = null, bestCost = Infinity;
      for (var i = 0; i < templates.length; i++) {
        var t = templates[i];
        if (core.indexOf(t.anchor) < 0) continue;
        var g = t.re.exec(core);
        if (!g) continue;
        var cost = 0;
        for (var j = 1; j < g.length; j++) if (/ · |\n|  ·  /.test(g[j])) cost += 1;
        if (cost < bestCost) { best = { t: t, g: g }; bestCost = cost; if (!cost) break; }
      }
      if (best) {
        var values = {};
        best.t.order.forEach(function (n, j) { values[n] = translate(best.g[j + 1], (depth || 0) + 1); });
        hit = best.t.to.replace(/\{(\d+)\}/g, function (_, n) { return values[n] !== undefined ? values[n] : ''; });
      }
    }
    if (hit === undefined) {
      if (!depth && !produced[core] && /[A-Za-z]{2,}/.test(core) && !/[\u3000-\u9fff]/.test(core)) missed[core] = (missed[core] || 0) + 1;
      return text;
    }
    produced[hit] = 1;
    return m[1] + hit + m[3];
  }
  // What was shown in English for want of a translation: I18N.missed() in
  // the browser's console lists it, to find what the dictionary lacks.
  var missed = {}, produced = {};

  // English: "1 proof", "3 proofs" (the page's own rule). Other languages
  // from the dictionary: Chinese has one form, French two.
  function plural(n, word, english) {
    var w = nouns[word];
    if (!D || !w) return english;
    var out = n + ' ' + (typeof w === 'string' ? w : Math.abs(n) >= 2 ? w[1] : w[0]);
    produced[out] = 1;
    return out;
  }

  var SKIP_TAG = { PRE: 1, CODE: 1, TEXTAREA: 1, KBD: 1, SCRIPT: 1, STYLE: 1 };
  var FIELD = { INPUT: 1, TEXTAREA: 1 };   // their placeholder is ours, their value is not
  var ATTRS = ['title', 'placeholder', 'aria-label'];
  function skipped(el) {
    if (SKIP_TAG[el.tagName]) return true;
    if (el.getAttribute && el.getAttribute('translate') === 'no') return true;
    var c = el.classList;
    return !!(c && (c.contains('mono') || c.contains('quote') || c.contains('notranslate')));
  }
  function attrs(el) {
    for (var i = 0; i < ATTRS.length; i++) {
      var v = el.getAttribute && el.getAttribute(ATTRS[i]);
      if (v) { var t = translate(v); if (t !== v) el.setAttribute(ATTRS[i], t); }
    }
  }
  function walk(node) {
    if (node.nodeType === 3) {
      var v = node.nodeValue, t = translate(v);
      if (t !== v) node.nodeValue = t;
      return;
    }
    if (node.nodeType !== 1) return;
    if (FIELD[node.tagName]) { attrs(node); return; }
    if (skipped(node)) return;
    attrs(node);
    for (var c = node.firstChild; c; c = c.nextSibling) walk(c);
  }
  function inside(node) {
    var el = node.nodeType === 1 ? node : node.parentNode;
    for (; el && el.nodeType === 1; el = el.parentNode) if (skipped(el)) return true;
    return false;
  }

  function start() {
    if (!D) return;
    walk(document.body);
    new MutationObserver(function (records) {
      records.forEach(function (r) {
        if (r.type === 'attributes') { if (!inside(r.target)) attrs(r.target); return; }
        if (inside(r.target)) return;
        r.addedNodes.forEach(walk);
      });
    }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ATTRS });
  }

  function choose(next) {
    try { localStorage.setItem('rocq-pacta-lang', next); } catch (e) { /* stays for this page only */ }
    location.reload();
  }

  // A list of the languages, for the page to show where it wants.
  function picker(make) {
    return make(LANGS, lang, choose);
  }

  window.I18N = { lang: lang, t: translate, missed: function () { return Object.keys(missed).sort(); }, plural: plural, start: start, choose: choose, picker: picker, langs: LANGS };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
