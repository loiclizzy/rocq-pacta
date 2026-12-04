'use strict';
/* rocq-pacta review desk.
 *
 * Everything shown here comes from the project and some of it is written by
 * an agent (proposal messages, identifiers, file contents). None of it is
 * ever parsed as HTML: the page is built with createElement and textContent
 * only, and the server's Content-Security-Policy forbids inline script. */
(function () {
  // ---------------------------------------------------------------- token

  // The key comes in the address, after "#", where it is never sent to a
  // server. It is taken out of the address at once and kept for this tab.
  var token = null;
  try { token = sessionStorage.getItem('rocq-pacta-token'); } catch (e) { /* private mode */ }
  function takeToken() {
    var m = /[#&]token=([A-Za-z0-9_-]+)/.exec(location.hash);
    if (!m) return false;
    token = m[1];
    try { sessionStorage.setItem('rocq-pacta-token', token); } catch (e) { /* keep in memory */ }
    // "&go=" names the page to land on: "rocq-pacta open FILE" uses it.
    var go = /[#&]go=([^&]+)/.exec(location.hash), to = '#/';
    try { if (go && decodeURIComponent(go[1]).charAt(0) === '#') to = decodeURIComponent(go[1]); } catch (e) { /* a bad escape: the start */ }
    history.replaceState(null, '', location.pathname + to);
    return true;
  }
  takeToken();

  // ------------------------------------------------------------------ dom

  function el(tag, attrs) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v === null || v === undefined || v === false) return;
        if (k === 'class') node.className = v;
        else if (k === 'text') node.textContent = v;
        else if (k.slice(0, 2) === 'on') node.addEventListener(k.slice(2), v);
        else if (k === 'checked' || k === 'disabled' || k === 'value') node[k] = v;
        else node.setAttribute(k, v === true ? '' : v);
      });
    }
    for (var i = 2; i < arguments.length; i++) add(node, arguments[i]);
    return node;
  }
  function add(node, child) {
    if (child === null || child === undefined || child === false) return;
    if (Array.isArray(child)) child.forEach(function (c) { add(node, c); });
    else if (typeof child === 'string' || typeof child === 'number') node.appendChild(document.createTextNode(String(child)));
    else node.appendChild(child);
  }

  function api(path, body) {
    var opts = { headers: { 'X-Trust-Token': token || '' } };
    if (body !== undefined) {
      opts.method = 'POST';
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    return fetch(path, opts).then(function (res) {
      return res.json().catch(function () { return null; }).then(function (data) {
        if (!res.ok) {
          var err = new Error((data && data.error) || ('HTTP ' + res.status));
          err.status = res.status;
          throw err;
        }
        return data;
      });
    });
  }

  // ---------------------------------------------------------------- words

  var KIND = { definition: 'definition', inductive: 'inductive type', opaque_proof: 'lemma', opaque_data: 'opaque data',
               axiom: 'axiom', sealed: 'sealed definition', primitive: 'primitive', symbol: 'rewrite symbol' };
  var STATE = { signed: 'Signed', stale: 'Sign-off stale', unsigned: 'Unsigned' };
  var STATE_TONE = { signed: 'human', stale: 'claim', unsigned: '' };
  var ASSUMED = { axiom: 'axiom', positivity_assumed: 'positivity check skipped', guardedness_assumed: 'termination check skipped',
                  type_in_type: 'universe checking off', definitional_uip: 'definitional UIP',
                  section_variable: 'open section variable' };
  var ROLE = { subject: 'subject', spec: 'spec', outside_spec: 'outside the spec', axiom: 'assumption', trusted: 'trusted library' };
  var PROPOSAL = { open: 'Awaiting approval', approved: 'Approved', rejected: 'Rejected', superseded: 'Superseded' };
  var CHANGE = { modified: 'modified', added: 'added', deleted: 'deleted' };
  var EVENT = { tool_call: 'tool call', submit: 'submit', signoff: 'sign-off', proposal_approved: 'proposal approved',
                proposal_rejected: 'proposal rejected', workspace_created: 'workspace created', session_start: 'session start',
                session_end: 'session end', verify: 'final check', proof_saved: 'proof saved',
                mutation_run: 'mutation run' };
  var ACTOR_TONE = { agent: 'claim', human: 'human', system: '' };
  var PROOF_STATUS = { proved: 'Qed', admitted: 'Admitted', open: 'no proof' };
  // Tried in the background on every new goal; shown only when one closes it.
  var CLOSERS = ['assumption', 'reflexivity', 'easy', 'auto', 'eauto', 'lia', 'congruence', 'tauto', 'constructor'];
  var MAC = navigator.platform.indexOf('Mac') >= 0;
  var ALT = MAC ? '⌥' : 'Alt+';
  var CMD = MAC ? '⌘' : 'Ctrl+';

  function when(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d)) return iso;
    function p(n) { return (n < 10 ? '0' : '') + n; }
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }
  // A piece of text in the reader's language, for text the page puts
  // together from several pieces (a hover caption, a line of figures).
  function T(text) { return window.I18N ? I18N.t(text) : text; }

  function plural(n, word) {
    var english = n + ' ' + (n === 1 ? word : /[^aeiou]y$/.test(word) ? word.slice(0, -1) + 'ies' : word + 's');
    return window.I18N ? I18N.plural(n, word, english) : english;
  }
  function shortName(name) { return name.split('.').pop(); }
  function pathOf(name) { var short = shortName(name); return name.slice(0, Math.max(0, name.length - short.length - 1)); }
  function theoremHref(name, at) { return '#/theorem/' + encodeURIComponent(name) + (at ? '?at=' + encodeURIComponent(at) : ''); }
  // A long qualified name, wherever it is a title: the last part is what a
  // reader looks for, the path says where it lives.
  function nameBlock(name, href) {
    return [el(href ? 'a' : 'span', { class: 'mono', href: href || null, title: name }, breakable(shortName(name))),
            pathOf(name) ? el('small', { class: 'path mono' }, breakable(pathOf(name))) : null];
  }
  function shortHash(h) { return h ? h.slice(0, 12) + '…' : ''; }
  function chip(text, tone, href, title) {
    return el(href ? 'a' : 'span', { class: 'chip' + (tone ? ' ' + tone : ''), href: href || null, title: title || null }, text);
  }
  function proveHref(file, lemma) { return '#/prove/' + encodeURIComponent(file) + '/' + encodeURIComponent(lemma); }

  // ---------------------------------------------------------------- state

  var S = {
    groups: {},         // collapsible groups a reader opened, by key
    state: null,        // /api/state
    assets: "@ASSETS@", // fingerprint of the page code this tab runs; the server fills it in
    detail: null,       // payload of the current page
    detailFor: null,
    detailError: null,
    mode: 'pretty',     // pretty | explicit | kernel
    form: {},           // what the person typed; survives re-rendering
    busy: {},
    result: {},
    opened: {},         // expanded trusted definitions, diffs, events
    openedData: {},
    problem: null,      // connection or token trouble
    deferred: false,
    prove: null,        // the proof desk session
    suggest: true,
    shortNames: true,   // names as short as they can be while staying unique on the page
    math: true,         // <= -> /\ forall drawn as ≤ → ∧ ∀ in the readable view
    restore: null,      // where Back should land, when the address remembers it
    viewOpen: false,    // the menu that says how Rocq is shown on a card
    find: { q: '', sel: 0 },
    guide: true,        // the few lines that say how a review works; shown until hidden
    start: { typed: null, listing: null, sel: -1, error: null, busy: false, home: null },
    setup: { find: '', view: null, chosen: [], draft: null, busy: false, error: null, seeded: false, done: null },
    write: { words: '', file: null, answers: [], questions: null, draft: null, error: null, busy: false, added: null, fail: null,
             large: false, plan: null, linked: false, planned: null },
    agents: {},         // per workspace: what Check or Submit last said, and what is being typed
    gitcheck: { base: 'HEAD', result: null, busy: false, error: null },
    env: null,          // what the project is checked with; asked for when the panel is shown
    envOpen: true,
    envFolds: {},
    explain: false,     // under each block of Rocq, the words used in it and what they mean
    tile: null          // the file the pointer is on, in the project map
  };
  try { if (localStorage.getItem('rocq-pacta-full-names') === '1') S.shortNames = false; } catch (e) { /* private mode */ }
  try { if (localStorage.getItem('rocq-pacta-math') === '0') S.math = false; } catch (e) { /* private mode */ }
  try { if (localStorage.getItem('rocq-pacta-guide') === 'hidden') S.guide = false; } catch (e) { /* private mode */ }
  try { S.explain = localStorage.getItem('rocq-pacta-explain') === '1'; } catch (e) { /* private mode */ }
  try { S.archWhole = localStorage.getItem('rocq-pacta-arch') === 'project'; } catch (e) { /* private mode */ }
  try {
    var kept = localStorage.getItem('rocq-pacta-env');
    S.envOpen = kept ? kept === 'open' : window.innerWidth >= 1280;
  } catch (e) { /* private mode */ }

  // `?at=…` after the address of a review or of the cases names the card to
  // stand at. It is part of the address so that Back returns to the card the
  // reader came from.
  function route() {
    var hash = location.hash.replace(/^#\/?/, ''), q = hash.indexOf('?'), params = {};
    if (q >= 0) {
      hash.slice(q + 1).split('&').forEach(function (kv) {
        var i = kv.indexOf('=');
        try { if (i > 0) params[kv.slice(0, i)] = decodeURIComponent(kv.slice(i + 1)); } catch (e) { /* not ours */ }
      });
      hash = hash.slice(0, q);
    }
    var at = params.at || null;
    var parts = hash.split('/').map(decodeURIComponent);
    if (parts[0] === 'open') return { page: 'open' };
    if (parts[0] === 'theorem' && parts[1]) return { page: 'theorem', id: parts.slice(1).join('/'), at: at };
    if (parts[0] === 'proposal' && parts[1]) return { page: 'proposal', id: parts[1] };
    if (parts[0] === 'cases') return { page: 'cases', at: at };
    if (parts[0] === 'ledger') return { page: 'ledger' };
    if (parts[0] === 'audit') return { page: 'audit' };
    if (parts[0] === 'agents' && parts[1] === 'build') return { page: 'build', id: params.id || 'new' };
    if (parts[0] === 'agents') return { page: 'agents' };
    if (parts[0] === 'write') return { page: 'write' };
    if (parts[0] === 'activity') return { page: 'activity' };
    if (parts[0] === 'prove' && parts[1] && parts[2]) return { page: 'prove', file: parts[1], lemma: parts[2], id: parts[1] + '\n' + parts[2] };
    if (parts[0] === 'prove') return { page: 'proofs', file: params.file || null };
    return { page: 'home' };
  }
  function routeKey(r) { return r.page + ':' + (r.id || ''); }

  function loadDetail() {
    var r = route(), key = routeKey(r), call = null;
    if (r.page === 'prove') { openProof(r.file, r.lemma); return Promise.resolve(); }
    var open = S.state && S.state.open;
    if (r.page === 'open' || !open) loadStart();
    else if (r.page === 'home') {
      // The project page: there is nothing to ask for while the first build runs.
      if (!(S.state.build.first && S.state.build.status === 'building')) call = api('/api/project');
    }
    else if (r.page === 'theorem') call = api('/api/theorem?name=' + encodeURIComponent(r.id));
    else if (r.page === 'proposal') call = api('/api/proposal?id=' + encodeURIComponent(r.id));
    else if (r.page === 'cases') call = api('/api/cases');
    else if (r.page === 'ledger') call = api('/api/ledger');
    else if (r.page === 'write') call = api('/api/words');
    else if (r.page === 'agents' || r.page === 'build') call = api('/api/workspaces');
    else if (r.page === 'activity') call = api('/api/activity?limit=300');
    else if (r.page === 'proofs') { if (r.file) S.form.filter = r.file; call = api('/api/proof/outline'); }
    if (!call) { S.detail = null; S.detailFor = key; S.detailError = null; render(); return Promise.resolve(); }
    return call.then(function (d) {
      if (routeKey(route()) !== key) return;
      S.detail = d; S.detailFor = key; S.detailError = null; render();
    }, function (e) {
      if (routeKey(route()) !== key) return;
      S.detail = null; S.detailFor = key; S.detailError = e.message; render();
    });
  }

  // What to tell someone the server turned away. Each case names the one
  // thing to do, because the page cannot do it for them.
  function refusal(e) {
    var full = 'the full address "rocq-pacta serve" printed when it started (it ends in #token=…)';
    if (e.status === 403) return 'The server does not answer at this address (' + e.message + '). Open ' + full + '.';
    if (!token) return 'This address is missing its access key. Open ' + full + ', in this tab or a new one.';
    return 'The server did not accept this page\'s access key: it was probably restarted, and each start makes a new key. Open '
      + full + ', in this tab or a new one.';
  }

  var polling = false, again = false;
  function poll() {
    if (polling) { again = true; return; }
    polling = true;
    var sent = token;
    api('/api/state').then(function (st) {
      // The server now sends other page code than this tab runs: load it.
      if (st.assets && S.assets.charAt(0) !== '@' && st.assets !== S.assets && reloadOnce()) return;
      var first = !S.state || !S.state.open;
      if (!st.open) {
        // No project: the page that opens one.
        var was = S.state;
        S.state = st; S.problem = null;
        if (!was || was.open) { S.detail = null; S.detailFor = null; S.env = null; loadStart(); render(true); }
        return;
      }
      if (st.restart) S.restart = st.restart;
      if (S.reopening) {
        // The old server may answer for a moment after it was asked to go.
        if (st.restart && st.restart.indexOf('--switch=' + S.reopening.switch + ' ') >= 0) { S.reopening = null; S.detailFor = null; }
        else { render(true); return; }
      }
      var changed = first || st.stamp !== S.state.stamp;
      if (changed) S.env = null;
      var logChanged = first || st.log_stamp !== S.state.log_stamp;
      var marksChanged = !first && st.read_stamp !== S.state.read_stamp;
      var stageChanged = !first && JSON.stringify(st.build.progress) !== JSON.stringify(S.state.build.progress);
      S.state = st; S.problem = null;
      if (!S.form.reviewer && st.reviewer) S.form.reviewer = st.reviewer;
      var page = route().page;
      if (page === 'prove') {
        if (first) return loadDetail();
        if (changed) {
          var top = document.querySelector('header.top');
          if (top && top.parentNode) top.parentNode.replaceChild(header(), top);
          if (S.prove) loadContext(S.prove);
        }
        return;
      }
      if (changed || (logChanged && (page === 'activity' || page === 'ledger' || page === 'agents'))) {
        return loadDetail().then(function () {
          var r = route();
          if (first && r.page === 'theorem') render(true);
        });
      }
      if (first) render();
      else if (marksChanged) {
        if (page === 'theorem' && S.detail && S.detail.items) syncMarks(S.detail);
        else if (page === 'home') return loadDetail();
        else render();
      }
      else if (stageChanged) {
        // Only the line that says how far the build is: a reader's page is left alone.
        if (page === 'home') render();
        else {
          var bar = document.querySelector('header.top');
          if (bar && bar.parentNode) bar.parentNode.replaceChild(header(), bar);
        }
      }
    }, function (e) {
      if (sent !== token) return;      // answered for a key that has been replaced since
      if (S.reopening) { render(true); return; }
      S.problem = (e.status === 401 || e.status === 403) ? refusal(e)
        : 'The rocq-pacta server does not answer (' + e.message + '). It has probably stopped. This page reconnects by itself as soon as it is running again; to start it, run this in a terminal:';
      S.problemCommand = e.status === 401 || e.status === 403 ? null : S.restart || null;
      render(true);
    }).then(function () {
      polling = false;
      if (again) { again = false; poll(); }
    });
  }

  // --------------------------------------------------------------- render

  function typing() {
    var a = document.activeElement;
    return a && (a.tagName === 'INPUT' || a.tagName === 'TEXTAREA') && a.type !== 'checkbox';
  }

  // Reload for new page code, but never in a loop: at most once a minute.
  function reloadOnce() {
    var last = 0;
    try { last = Number(sessionStorage.getItem('rocq-pacta-reloaded') || 0); } catch (e) { /* private mode */ }
    if (Date.now() - last < 60000) return false;
    try { sessionStorage.setItem('rocq-pacta-reloaded', String(Date.now())); } catch (e) { return false; }
    location.reload();
    return true;
  }

  // Closing the tab with steps not saved: the browser asks first.
  window.addEventListener('beforeunload', function (e) {
    if (unsavedProof()) { e.preventDefault(); e.returnValue = ''; }
  });

  function render(force) {
    // Do not pull the page out from under someone who is typing.
    if (!force && typing()) { S.deferred = true; return; }
    S.deferred = false;
    var app = document.getElementById('app');
    var scroll = window.scrollY;
    var card = document.getElementById('deck-body'), held = card ? { id: card.getAttribute('data-stop'), top: card.scrollTop } : null;
    while (app.firstChild) app.removeChild(app.firstChild);
    if (S.reopening) { app.appendChild(reopeningPanel()); return; }
    if (S.problem) {
      app.appendChild(el('div', { class: 'boot' }, el('p', { text: S.problem }),
        S.problemCommand ? copyable(null, S.problemCommand) : null));
      return;
    }
    if (!S.state) { app.appendChild(el('p', { class: 'boot', text: 'Loading…' })); return; }
    var r = route();
    if (!S.state.open || r.page === 'open') {
      document.title = 'Open · rocq-pacta';
      app.appendChild(startPage());
      var box = document.getElementById('open-path');
      if (box && document.activeElement !== box) { box.focus(); try { box.setSelectionRange(box.value.length, box.value.length); } catch (e) { /* not focusable yet */ } }
      return;
    }
    app.appendChild(header());
    // The tab and the history list say which page this is.
    var what = r.page === 'theorem' ? shortName(r.id) : r.page === 'prove' ? r.lemma : r.page === 'proposal' ? 'Proposal ' + r.id
      : ({ ledger: 'Ledger', activity: 'Activity', proofs: 'Proof desk', cases: 'Check by cases', agents: 'Agents', write: 'Write', build: 'Build an agent', audit: 'What is audited' })[r.page] || 'Project';
    document.title = (window.I18N ? I18N.t(what) : what) + ' · ' + S.state.project.name + ' · rocq-pacta';
    var ready = S.detailFor === routeKey(r) || r.page === 'prove';
    var body = ready ? page(r) : el('p', { class: 'muted', text: 'Loading…' });
    if (S.notice) body = [noticeBanner()].concat(body);
    var wide = r.page === 'prove';
    app.appendChild(el('div', { class: 'frame' + (wide ? ' wide' : '') }, wide ? null : sidebar(r),
      el('main', { class: 'main' }, el('div', { class: 'page' + (wide ? ' full' : '') }, body))));
    // A page that is a deck fills the window and does not scroll; its card does.
    card = document.getElementById('deck-body');
    if (card) {
      app.lastChild.classList.add('decked');
      card.parentNode.parentNode.parentNode.parentNode.classList.add('full');
      measure();
      if (held && held.id === card.getAttribute('data-stop')) card.scrollTop = held.top;
      var a = document.activeElement;
      if (!a || a === document.body) { try { card.focus({ preventScroll: true }); } catch (e) { /* older browsers */ } }
      var open = document.querySelector('details.viewmenu[open]'); if (open) placeView(open);
      return;
    }
    measure();
    var vm = document.querySelector('details.viewmenu[open]'); if (vm) placeView(vm);
    window.scrollTo(0, scroll);
    var g = S.toGuide ? document.getElementById('guide') : null;
    if (g) { S.toGuide = false; g.scrollIntoView({ block: 'center' }); }
  }
  // Sticky parts sit under the header, and a jump must land below them.
  var inset = { top: 46, bar: 0 };
  function measure() {
    var top = document.querySelector('header.top'), root = document.documentElement.style;
    if (top) inset.top = top.offsetHeight;
    root.setProperty('--top', inset.top + 'px');
    root.setProperty('--bar', inset.bar + 'px');
  }
  var mapTimer = null;
  window.addEventListener('resize', function () {
    measure();
    clearTimeout(mapTimer); mapTimer = setTimeout(function () { drawMap(); drawArch(); }, 120);     // both pictures are made for a width
  });
  document.addEventListener('focusout', function () {
    setTimeout(function () { if (S.deferred && !typing()) render(); }, 0);
  });

  // ---- drawing
  //
  // The few pictures on these pages are drawn here, as SVG built node by
  // node like everything else. Colours come from the stylesheet (classes),
  // so the pictures follow the theme; only geometry is set from here.

  var SVG = 'http://www.w3.org/2000/svg';
  function sv(tag, attrs) {
    var node = document.createElementNS(SVG, tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v === null || v === undefined || v === false) return;
        if (k === 'text') node.textContent = v;
        else if (k.slice(0, 2) === 'on') node.addEventListener(k.slice(2), v);
        else node.setAttribute(k, v);
      });
    }
    for (var i = 2; i < arguments.length; i++) add(node, arguments[i]);
    return node;
  }
  var ICONS = {
    folder: 'M2 4.5h4.2l1.3 1.5H14v6.5H2z',
    file: 'M4 2h5l3 3v9H4zM9 2v3h3',
    project: 'M8 2l5.5 3v6L8 14l-5.5-3V5zM2.5 5L8 8l5.5-3M8 8v6',
    up: 'M8 13V3M3.5 7.5L8 3l4.5 4.5',
    panel: 'M2 3h12v10H2zM10 3v10',
    chev: 'M6 3.5L10.5 8 6 12.5'
  };
  function icon(name) {
    return sv('svg', { class: 'ico', viewBox: '0 0 16 16', 'aria-hidden': 'true' }, sv('path', { d: ICONS[name] }));
  }
  // Numbers as the page's language writes them: 1,517 / 1 517.
  function fmt(n) { return Number(n || 0).toLocaleString(({ zh: 'zh-CN', fr: 'fr-FR' })[window.I18N && I18N.lang] || 'en-US'); }
  function ago(iso) {
    if (!iso) return '';
    var days = Math.floor((Date.now() - new Date(iso).getTime()) / 86400000);
    return days <= 0 ? 'today' : days === 1 ? 'yesterday' : days < 30 ? days + ' days ago' : when(iso).slice(0, 10);
  }

  // ---- the bar at the top
  //
  // It says which project this is and whether what is shown is current, and
  // nothing else: counts belong to the project page, where they are a
  // picture. The name is the way to another project.

  function header() {
    var st = S.state, b = st.build, v = st.verify;
    var build;
    // What is going on now, never what was true before it: during an
    // install the last build's error is about what is being installed.
    if (installing()) build = el('a', { class: 'meta', href: '#/' }, el('span', { class: 'spin' }), ' installing libraries…');
    else if (b.status === 'building') build = el('span', { class: 'meta' }, el('span', { class: 'spin' }),
      ' ' + (b.reason === 'libraries' ? 'building with the new libraries · ' : '') + stageText(b.progress, true));
    else if (lacking()) build = chip('Libraries missing', 'assume', '#/');
    else if (b.status === 'error') build = chip('Project does not build', 'assume', '#/');
    else build = el('span', { class: 'meta', title: 'What is shown matches the sources as they are on disk', text: 'in sync ' + when(b.built_at).slice(11) });

    var verify = null, last = null;
    if (st.theorems.length) {
      if (v.running) verify = el('a', { class: 'meta', href: '#/' }, el('span', { class: 'spin' }), ' final check: rebuilding from nothing…');
      else verify = el('button', { type: 'button', class: 'btn small', onclick: startVerify, title: FINAL_TIP }, 'Final check');
      // A result for sources, trust.json or sign-offs that have changed
      // since is not shown as if it were current.
      if (v.report && !v.running && !v.outdated) {
        last = chip(v.report.ok ? 'Final check passed ' + when(v.report.generated_at).slice(11)
                                : 'Final check failed · ' + plural(v.report.problems.length, 'problem'),
                    v.report.ok ? 'kernel' : 'assume', '#/');
      }
    }
    return el('header', { class: 'top' },
      el('a', { class: 'switch', href: '#/open', title: 'Open another project or file' },
        el('span', { class: 'name', translate: 'no', text: st.project.name }), el('span', { class: 'caret', text: '▾' })),
      el('span', { class: 'meta', text: st.project.rocq ? 'Rocq ' + st.project.rocq : '' }),
      el('span', { class: 'spacer' }), build, last, verify,
      el('button', { type: 'button', class: 'btn small panel' + (S.envOpen ? ' on' : ''), onclick: toggleEnv,
                     'aria-pressed': S.envOpen ? 'true' : 'false',
                     title: 'What this project is being checked with: toolchain, libraries, policy' }, icon('panel'), 'Environment'),
      langPicker());
  }

  // How far a build has got, in words. `brief` is for the header.
  function stageText(p, brief) {
    if (!p) return 'analysing the sources…';
    if (p.phase === 'plugin') return 'preparing the analysis…';
    if (p.phase === 'compile') {
      var left = p.eta != null ? ' · about ' + duration(p.eta) + ' left' : '';
      if (brief) return 'compiling ' + p.done + '/' + p.of + left + '…';
      var at = (p.running || []).length;
      return 'Compiled ' + p.done + ' of ' + p.of + ' files' + (at > 1 ? ' · ' + at + ' at once' : '') + left;
    }
    if (p.phase === 'facts') return brief ? 'reading the kernel\'s facts…' : 'Asking the kernel what each theorem rests on';
    if (p.phase === 'evidence') return brief ? 'checking examples…' : 'Checking the examples and probes';
    return 'analysing the sources…';
  }

  // A wait in words a person reads at a glance: 40 s, 3 min, 1 h 20 min.
  function bytes(n) {
    if (n < 1024 * 1024) return Math.max(1, Math.round(n / 1024)) + ' KB';
    if (n < 1024 * 1024 * 1024) return Math.round(n / (1024 * 1024)) + ' MB';
    return (n / (1024 * 1024 * 1024)).toFixed(1) + ' GB';
  }
  function duration(s) {
    if (s < 60) return Math.max(1, Math.round(s)) + ' s';
    if (s < 3600) return Math.round(s / 60) + ' min';
    var h = Math.floor(s / 3600), m = Math.round((s - h * 3600) / 60);
    return h + ' h' + (m ? ' ' + m + ' min' : '');
  }

  function attention(t) {
    if (!t.proved) return 'Not proved';
    if (t.errors) return plural(t.errors, 'error');
    if (t.state === 'stale') return 'Sign-off stale: review again';
    if (t.state === 'unsigned') return 'Waiting for sign-off';
    return null;
  }
  // The same, as the thing to do about it.
  function nextStep(t) {
    if (!t.proved) return 'See what is unproved →';
    if (t.errors) return 'See what is wrong →';
    if (t.state === 'stale') return 'Review what changed →';
    return 'Review and sign →';
  }
  function tone(t) {
    if (!t.proved || t.errors) return 'assume';
    if (t.state === 'signed') return 'human';
    if (t.state === 'stale') return 'claim';
    return '';
  }

  // A long Rocq name wraps after an underscore or a dot, not in the middle of
  // a word. <wbr> rather than an invisible space: a copied name stays exact.
  function breakable(name) {
    var out = el('span', { translate: 'no' });
    String(name).split(/([_.])/).forEach(function (part, i) {
      if (part) add(out, part);
      if (i % 2 === 1) add(out, el('wbr'));
    });
    return out;
  }

  // The page's language: English, 中文 or Français. Each name is written in
  // its own language, so it can be found by someone who reads no other.
  function langPicker() {
    if (!window.I18N) return null;
    return I18N.picker(function (langs, now, choose) {
      return el('select', { class: 'langpick', translate: 'no', 'aria-label': 'Language', title: 'Language',
        onchange: function (e) { choose(e.target.value); } },
        langs.map(function (l) { return el('option', { value: l[0], selected: l[0] === now ? true : null, text: l[1] }); }));
    });
  }

  function sidebar(r) {
    var st = S.state;
    function nav(href, label, sub, dot, on, count, tip) {
      return el('a', { class: 'nav' + (on ? ' on' : ''), href: href, title: tip || null },
        dot !== undefined ? el('span', { class: 'dot ' + (dot || '') }) : null,
        el('span', { class: 'label' }, label, sub ? el('small', { text: sub }) : null),
        count ? el('span', { class: 'count', text: count }) : null);
    }
    var pending = st.theorems.filter(attention).length + st.proposals.length;
    return el('nav', { class: 'side' },
      nav('#/', 'Project', null, undefined, r.page === 'home', pending ? pending + ' to do' : null),
      el('h3', { text: 'Theorems' }),
      st.theorems.map(function (t) {
        return nav('#/theorem/' + encodeURIComponent(t.name), breakable(shortName(t.name)),
                   T(attention(t) || STATE[t.state]) + (t.state !== 'signed' && t.reading && t.reading.read ? ' · ' + T(readShort(t.reading)) : ''),
                   tone(t), r.page === 'theorem' && r.id === t.name);
      }),
      st.project.configured ? el('a', { class: 'nav add' + (r.page === 'audit' ? ' on' : ''), href: '#/audit' },
        el('span', { class: 'label', text: '+ Audit more theorems' })) : null,
      st.theorems.length ? null : el('div', { class: 'nav muted', text: st.build.status === 'building' ? 'being analysed…'
        : !st.project.configured ? 'none audited yet' : installing() ? '(none yet: installing libraries)'
        : lacking() ? '(none: libraries are missing)' : '(none: the project does not build)' }),
      st.proposals.length ? el('h3', { text: 'Proposals' }) : null,
      st.proposals.map(function (p) {
        return nav('#/proposal/' + encodeURIComponent(p.id), p.id, 'from workspace ' + (p.workspace || '?'),
                   'claim', r.page === 'proposal' && r.id === p.id);
      }),
      el('h3', { text: 'Work' }),
      st.project.configured ? nav('#/cases', 'Check by cases', null, undefined, r.page === 'cases', null,
                                  'No Rocq needed: pick what should come out') : null,
      nav('#/write', 'Write', null, undefined, r.page === 'write', null, 'Say what should be true; it is drafted in Rocq and compiled before you add it'),
      nav('#/prove', 'Proof desk', null, undefined, r.page === 'proofs',
          st.unproved_total ? st.unproved_total + ' unproved' : null, 'Write or repair a proof by hand'),
      nav('#/agents', 'Agents', null, undefined, r.page === 'agents' || r.page === 'build', null, 'Let an AI assistant write proofs, behind the gate'),
      el('h3', { text: 'Records' }),
      nav('#/ledger', 'Ledger', null, undefined, r.page === 'ledger', null, 'Assumptions, sign-offs, ownership'),
      nav('#/activity', 'Activity', null, undefined, r.page === 'activity', null, 'Every step, agent and human'),
      el('button', { type: 'button', class: 'nav plain', onclick: showGuide, title: 'What to do here, and the keys. Shortcut: ?' },
        el('span', { class: 'label' }, 'How a review works')),
      el('div', { class: 'legend' },
        el('div', null, el('span', { class: 'dot human' }), 'signed by a person'),
        el('div', null, el('span', { class: 'dot kernel' }), 'checked by the kernel'),
        el('div', null, el('span', { class: 'dot claim' }), 'said by an agent, not verified'),
        el('div', null, el('span', { class: 'dot assume' }), 'assumed, or stopped at the gate')));
  }

  function page(r) {
    if (r.page === 'prove') return provePage(r);
    if (S.detailError && r.page !== 'home') {
      // A page that needs the analysis, while the project does not build: the
      // problem and what to do about it, not the refusal.
      if (S.state.build.status === 'error' && S.state.build.problem)
        return [el('p', { class: 'statesub', text: 'This page shows what the analysis found, and the last build failed. Once it builds, the page fills in by itself.' }),
                problemCard(S.state.build.problem)];
      if (S.state.build.status === 'building')
        return el('div', { class: 'banner info' }, el('span', { class: 'spin' }), ' The project is being analysed; this page fills in when that is done.');
      return el('div', { class: 'banner assume' }, el('pre', { text: S.detailError }),
        el('div', { class: 'formrow' },
          el('button', { type: 'button', class: 'btn', onclick: function () { S.detailFor = null; loadDetail(); } }, 'Try again'),
          el('a', { class: 'btn', href: '#/' }, 'Back to the project')));
    }
    // On the project page a refusal from the last build is not news while
    // the next one runs: the page says what is happening instead.
    if (r.page === 'home' && S.detailError && S.state.build.status === 'ready') return [el('div', { class: 'banner assume' }, el('pre', { text: S.detailError }))];
    if (r.page === 'theorem') return theoremPage(S.detail);
    if (r.page === 'proposal') return proposalPage(S.detail);
    if (r.page === 'cases') return casesPage(S.detail);
    if (r.page === 'ledger') return ledgerPage(S.detail);
    if (r.page === 'agents') return agentsPage(S.detail);
    if (r.page === 'write') return writePage(S.detail);
    if (r.page === 'build') return builderPage(S.detail, r.id);
    if (r.page === 'activity') return activityPage(S.detail);
    if (r.page === 'proofs') return proofsPage(S.detail);
    if (r.page === 'audit') return auditPage();
    return projectPage(S.detail);
  }

  // ----------------------------------------------------------------- home

  function buildBanner() {
    var b = S.state.build;
    // The libraries card above says what is happening.
    if (installing()) return null;
    if (b.status === 'error' && b.problem) return problemCard(b.problem);
    if (b.status === 'error') {
      // Never built: say what would get it going, not only that it failed.
      var never = !S.state.theorems.length;
      return el('div', { class: 'banner assume' },
        never ? 'The project does not build, so there is nothing to review yet. Below is what the compiler or the policy check said. ' +
                'Fix it in the sources and this page picks the change up by itself; if the project builds elsewhere, start rocq-pacta inside the Rocq environment it is built with.'
              : 'The project does not build. What is shown below is the last successful analysis.',
        el('pre', { text: b.error || '' }));
    }
    if (b.status === 'building') {
      // After an install the libraries card says it, with the build's progress.
      if (b.reason === 'libraries' && lacking() === false && S.state.install.status === 'done') return null;
      var why = { libraries: 'The libraries were installed; the project is being built again with them.',
                  recheck: 'Looking again: the project is being built again.' }[b.reason] ||
                'The sources changed and are being analysed again.';
      return el('div', { class: 'banner info' }, el('span', { class: 'spin' }), ' ' + why + (S.state.theorems.length ? ' Signing waits until that is done.' : ''));
    }
    return null;
  }

  // ---- the guide
  //
  // Someone who opens this page for the first time knows Rocq and does not
  // know the tool. Three things have to be said before any button makes
  // sense: what is asked of them, what is not, and where to start. It is
  // said once, in a few lines, on the page they land on; it goes away for
  // good on request and comes back from the sidebar or with "?".

  function setGuide(on) {
    S.guide = on;
    try { localStorage.setItem('rocq-pacta-guide', on ? 'shown' : 'hidden'); } catch (e) { /* private mode */ }
  }
  function showGuide() {
    setGuide(true);
    S.toGuide = true;       // it sits below the theorems now: go to it once it is drawn
    if (route().page === 'home') render(true); else location.hash = '#/';
  }
  function hideGuide() { setGuide(false); render(true); }
  function key(k) { return el('kbd', { text: k }); }

  // A heading with one quiet link beside it.
  function sectionHead(text, link) {
    return el('div', { class: 'shead' }, el('h2', { text: text }), link);
  }

  // The one thing to do next on this project, as the page's only main
  // button; a second way in, for someone who does not read Rocq, as a link.
  function nextAction(st) {
    var next = st.theorems.filter(attention)[0], decide = st.proposals[0], v = st.verify, go = null;
    if (decide) go = el('a', { class: 'btn primary', href: '#/proposal/' + encodeURIComponent(decide.id) }, 'Decide on proposal ' + decide.id);
    else if (next) go = el('a', { class: 'btn primary', href: theoremHref(next.name) },
      T(nextStep(next)).replace(/\s*→$/, '').trim() + (({ fr: ' : ', zh: '：' })[window.I18N && I18N.lang] || ': '), el('span', { translate: 'no', text: shortName(next.name) }));
    else if (v.running) go = el('span', { class: 'muted' }, el('span', { class: 'spin' }), ' The final check is running.');
    else if (!(v.report && v.report.ok && !v.outdated)) go = el('button', { type: 'button', class: 'btn primary', onclick: startVerify, title: FINAL_TIP }, 'Run the final check');
    else go = el('span', { class: 'chip kernel', text: 'Signed, and the final check passed' });
    return el('div', { class: 'next' }, go,
      st.project.configured ? el('a', { class: 'aside', href: '#/cases', title: 'Concrete situations from the project\'s examples: you pick what should come out, the kernel computes the answer' },
        'Know the subject but not Rocq? Check by cases') : null);
  }

  function guide() {
    var st = S.state;
    var next = st.theorems.filter(attention)[0], decide = st.proposals[0];
    var go = decide ? el('a', { class: 'btn primary', href: '#/proposal/' + encodeURIComponent(decide.id), text: 'Start: decide on proposal ' + decide.id + ' →' })
      : next ? el('a', { class: 'btn primary', href: theoremHref(next.name) },
                  'Start with ' + shortName(next.name) + ' →')
      : null;
    function step(n, title, text) {
      return el('li', null, el('span', { class: 'n', text: String(n) }), el('div', null, el('b', { text: title }), el('p', { text: text })));
    }
    return el('section', { class: 'guide', id: 'guide' },
      el('div', { class: 'title' }, el('b', { text: 'How a review works' }),
        el('span', { class: 'spacer' }),
        el('button', { type: 'button', class: 'btn small', onclick: hideGuide, title: 'Bring it back with ? or from the sidebar' }, 'Got it, hide')),
      el('p', { class: 'lead', text: 'The kernel checks the proofs, so nobody has to read one. Whether a theorem says what you mean is the part no machine can check:' }),
      el('ol', null,
        step(1, 'Read', 'The statement, and every definition that gives it meaning: one card each, exactly those and nothing else.'),
        step(2, 'Judge', 'Does it say what you mean? Examples and automatic checks sit beside each definition to help.'),
        step(3, 'Sign', 'Your signature covers exactly what you read. If any of it changes later, the theorem comes back to you.')),
      el('div', { class: 'row' }, go,
        go && next && !decide ? el('span', { class: 'muted', text: plural(next.review_lines, 'line') + ' to read' }) : null,
        el('span', { class: 'spacer' }),
        el('span', { class: 'keys' }, key('/'), ' find  ', key('n'), ' next unread  ', key('m'), ' mark read  ', key('?'), ' this guide')));
  }

  // Nothing has been analysed yet: say what is happening and how far it is,
  // instead of an empty page next to a spinner.
  function waitPanel() {
    var st = S.state, p = st.build.progress;
    return el('div', { class: 'card wait' },
      el('div', { class: 'title' }, el('b', { text: 'Getting ' + st.project.name + ' ready' })),
      el('p', { text: 'The project is being compiled so that the kernel can say what each theorem rests on. Only files that changed since the last build, and the files that depend on them, are compiled; the rest are copied from earlier builds.' }),
      el('div', { class: 'reading' },
        p && p.phase === 'compile' ? el('progress', { max: String(p.of), value: String(p.done) }) : el('span', { class: 'spin' }),
        el('span', { text: stageText(p, false) })),
      p && p.phase === 'compile' && p.running && p.running.length ? el('div', { class: 'running mono small' },
        p.running.map(function (f) { return el('div', { class: 'eline', text: f }); })) : null,
      el('p', { class: 'muted', text: 'This page updates by itself.' }));
  }

  // ---------------------------------------------------------------- start
  //
  // Where everything begins when no project is open: one field. A browser
  // gives a page the contents of files and never their place on disk, so a
  // page cannot be handed a folder. There are two ways round that: the place
  // is typed, and the field completes it the way a shell does, with a path
  // bar and an "up" row to walk the folders by clicking; or Browse… asks the
  // server, which runs on the person's machine, to show the system's own
  // folder chooser. The same field takes a project folder and a single .v
  // file: which it is shows in what is typed.

  function loadStart() {
    var s = S.start;
    if (S.state && S.state.open && route().page === 'open' && s.from !== S.state.project.path) {
      // Coming from a project: begin in the folder it sits in.
      var shown = S.state.project.show || S.state.project.path;
      s.from = S.state.project.path;
      s.typed = shown.slice(0, shown.lastIndexOf('/') + 1); s.error = null; s.listing = null;
      browse();
    }
    api('/api/home').then(function (h) {
      var first = !s.home, moved = !s.home || JSON.stringify(h.recent) !== JSON.stringify(s.home.recent);
      s.home = h;
      if (s.typed === null) { s.typed = h.start; browse(); }
      if ((first || moved) && (route().page === 'open' || !(S.state && S.state.open))) render(true);
    }, function () { /* the page still works: the field is there */ });
  }

  var browsing = 0;
  function browse() {
    var s = S.start, mine = ++browsing;
    api('/api/browse?path=' + encodeURIComponent(s.typed || '')).then(function (l) {
      if (mine !== browsing) return;
      s.listing = l; s.sel = -1; drawListing();
    }, function (e) {
      if (mine !== browsing) return;
      s.listing = { entries: [], error: e.message, base: '', rest: '' }; drawListing();
    });
  }

  // What can be done from what is typed, best first.
  function startRows() {
    var l = S.start.listing, rows = [];
    if (!l || l.error) return rows;
    var rest = (l.rest || '').toLowerCase();
    var up = folderAbove(l);
    if (!rest && up) rows.push({ kind: 'up', path: up });
    if (!rest && l.here && l.here.mark) rows.push({ kind: 'here', mark: l.here.mark, path: l.base });
    if (!rest && l.here && l.here.above) rows.push({ kind: 'above', path: l.here.above });
    function take(test) {
      l.entries.forEach(function (e) {
        if (rest && !test(e.name.toLowerCase())) return;
        rows.push({ kind: e.kind, mark: e.mark, name: e.name, path: l.base + e.name + (e.kind === 'folder' ? '/' : '') });
      });
    }
    var lead = rows.length;
    take(function (n) { return n.indexOf(rest) === 0; });
    if (rest && rows.length === lead) take(function (n) { return n.indexOf(rest) > 0; });
    return rows.slice(0, 200);
  }

  // The folder above the one listed, written the way the list writes it
  // (~/ for the home folder); null at the top.
  function folderAbove(l) {
    if (!l || !l.here || !l.here.path || l.here.path === '/') return null;
    var p = (l.base && l.base !== '~/' ? l.base : l.here.path).replace(/\/+$/, '');
    var cut = p.lastIndexOf('/');
    return cut <= 0 ? '/' : p.slice(0, cut + 1);
  }

  // The listed folder as a row of buttons, one per folder on the way to it.
  function crumbsNode() {
    var l = S.start.listing;
    var node = el('div', { class: 'crumbs', id: 'open-crumbs', 'aria-label': 'Where the list is' });
    if (!l || l.error || !l.base) return node;
    var absolute = l.base.charAt(0) === '/', acc = absolute ? '/' : '', items = absolute ? [['/', '/']] : [];
    l.base.split('/').filter(Boolean).forEach(function (name) { acc += name + '/'; items.push([name, acc]); });
    items.forEach(function (it, i) {
      if (i > 0 && !(absolute && i === 1)) add(node, el('span', { class: 'sep', text: '/' }));
      add(node, crumb(it[0], it[1], i === items.length - 1));
    });
    var home = S.start.home;
    add(node, [el('span', { class: 'spacer' }),
      el('button', { type: 'button', class: 'place', title: 'Your home folder', onclick: function () { descend('~/'); } }, 'Home'),
      home && home.start && home.start !== '~/' ? el('button', { type: 'button', class: 'place', title: 'The folder the tool was started in: ' + home.start,
        onclick: function () { descend(home.start); } }, 'Started here') : null]);
    return node;
  }
  function crumb(name, path, last) {
    return el('button', { type: 'button', class: 'crumb' + (last ? ' last' : ''), title: path,
                          onclick: function () { descend(path); } }, name);
  }

  // The system's folder chooser, shown by the server. A folder that is (in)
  // a Rocq project opens; any other is listed, with the reason it did not.
  function chooseFolder() {
    var s = S.start, l = s.listing;
    if (s.busy) return;
    s.busy = true; s.error = null; showOops();
    var button = document.getElementById('open-choose');
    if (button) { button.disabled = true; button.textContent = 'Choosing…'; }
    function done() { s.busy = false; if (button) { button.disabled = false; button.textContent = 'Browse…'; } }
    api('/api/choose', { from: l && l.here ? l.here.path : '' }).then(function (res) {
      done();
      if (!res.path) return;
      if (res.mark || res.above) { openPath(res.path); return; }
      descend(res.show.replace(/\/?$/, '/'));
      s.error = res.show + ' is not a Rocq project: there is no _CoqProject in it or above it. Look inside, or choose another folder.';
      showOops();
    }, function (e) { done(); s.error = e.message; showOops(); });
  }

  function descend(path) {
    var s = S.start, box = document.getElementById('open-path');
    s.typed = path; s.error = null;
    if (box) { box.value = path; box.focus(); }
    showOops();
    browse();
  }
  function act(row) {
    if (row.kind === 'up' || (row.kind === 'folder' && !row.mark)) descend(row.path); else openPath(row.path);
  }

  function showOops() {
    var node = document.getElementById('open-error');
    if (node) node.textContent = S.start.error || '';
  }

  function openPath(path) {
    var s = S.start;
    if (s.busy) return;
    var here = S.state && S.state.open ? S.state.project.path : null;
    if (here && path.replace(/\/+$/, '') !== here && unsavedProof() &&
        !confirm('The proof on the proof desk has steps that are not saved. Opening another project closes it and they are lost. Open anyway?')) return;
    s.busy = true; s.error = null; showOops();
    var button = document.getElementById('open-go');
    if (button) { button.disabled = true; button.textContent = 'Opening…'; }
    api('/api/open', { path: path }).then(function (res) {
      return api('/api/state').then(function (st) {
        s.busy = false;
        // A different project: nothing that was on screen belongs to it.
        S.state = st; S.detail = null; S.detailFor = null; S.env = null; S.prove = null;
        S.setup = { find: '', view: null, chosen: [], draft: null, busy: false, error: null, seeded: false, done: null };
        S.form = { reviewer: st.reviewer || '' }; S.result = {}; S.opened = {}; S.openedData = {};
        var to = res.file ? '#/prove?file=' + encodeURIComponent(res.file) : '#/';
        if (location.hash === to) { render(true); loadDetail(); } else location.hash = to;
      });
    }).then(null, function (e) {
      s.busy = false; s.error = e.message;
      if (button) { button.disabled = false; button.textContent = 'Open'; }
      showOops();
    });
  }

  function listingNode() {
    var s = S.start, l = s.listing;
    var node = el('div', { class: 'listing', id: 'open-list', role: 'listbox', 'aria-label': 'What can be opened from here' });
    if (!l) return node;
    if (l.error) { add(node, el('div', { class: 'lrow none', text: l.error })); return node; }
    var rows = startRows();
    rows.forEach(function (r, i) {
      var what, tag = null, lead = r.kind === 'here' || r.kind === 'above';
      if (r.kind === 'up') {
        what = el('span', { class: 'mono', text: '..' });
        tag = el('span', { class: 'tag', text: 'up one folder' });
      } else if (r.kind === 'here') {
        what = [el('b', { text: 'Open this folder' }),
                el('small', { text: r.mark === 'project' ? 'a project that is set up' : 'a Rocq project, not set up yet: you can look around and work on its proofs' })];
      } else if (r.kind === 'above') {
        what = [el('b', { text: 'Open ' + r.path }), el('small', { text: 'this folder is inside that project' })];
      } else {
        what = el('span', { class: 'mono', text: r.name + (r.kind === 'folder' ? '/' : '') });
        if (r.mark === 'project') tag = el('span', { class: 'tag set', text: 'project' });
        else if (r.mark === 'rocq') tag = el('span', { class: 'tag', text: 'Rocq project' });
      }
      add(node, el('div', { class: 'lrow' + (i === s.sel ? ' sel' : '') + (lead ? ' lead' : ''), role: 'option',
                            'aria-selected': i === s.sel ? 'true' : 'false', onclick: function () { act(r); } },
        icon(r.kind === 'up' ? 'up' : r.kind === 'file' ? 'file' : (lead || r.mark) ? 'project' : 'folder'),
        el('span', { class: 'what' }, what), tag,
        r.kind === 'folder' && r.mark
          ? el('button', { type: 'button', class: 'into', title: 'Look inside instead of opening it',
                           onclick: function (e) { e.stopPropagation(); descend(r.path); } }, '›')
          : null));
    });
    if (!rows.length) {
      add(node, el('div', { class: 'lrow none', text: l.rest ? 'Nothing here starts with "' + l.rest + '".'
        : 'Nothing to open here: no folders and no .v files.' }));
    }
    if (l.more) add(node, el('div', { class: 'lrow none', text: 'and ' + l.more + ' more: type the first letters.' }));
    return node;
  }
  function drawListing() {
    var old = document.getElementById('open-list');
    if (old && old.parentNode) old.parentNode.replaceChild(listingNode(), old);
    var bar = document.getElementById('open-crumbs');
    if (bar && bar.parentNode) bar.parentNode.replaceChild(crumbsNode(), bar);
  }

  function startKey(e) {
    var s = S.start, rows = startRows();
    if (e.isComposing) return;
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && !e.altKey) {
      if (!rows.length) return;
      e.preventDefault();
      s.sel = e.key === 'ArrowDown' ? (s.sel + 1) % rows.length : (s.sel <= 0 ? rows.length : s.sel) - 1;
      drawListing();
      var on = document.querySelector('#open-list .lrow.sel');
      if (on && on.scrollIntoView) on.scrollIntoView({ block: 'nearest' });
    } else if (e.key === 'ArrowUp' && e.altKey) {
      var above = folderAbove(s.listing);
      if (above) { e.preventDefault(); descend(above); }
    } else if (e.key === 'Tab' && !e.shiftKey) {
      // The chosen row, or else the first that names something in the list.
      var pick = s.sel >= 0 ? rows[s.sel] : rows.filter(function (r) { return r.name; })[0];
      if (!pick || !pick.name) return;
      e.preventDefault();
      descend(pick.path);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      // Enter alone never goes up: the way up is chosen, not defaulted to.
      var real = rows.filter(function (r) { return r.kind !== 'up'; });
      if (s.sel >= 0 && rows[s.sel]) act(rows[s.sel]);
      else if (real.length === 1 || (real[0] && real[0].kind === 'here')) act(real[0]);
      else openPath(e.target.value);
    } else if (e.key === 'Escape' && S.state && S.state.open) {
      location.hash = '#/';
    }
  }

  function startPage() {
    var s = S.start, h = s.home, open = S.state && S.state.open;
    var box = el('input', { type: 'text', id: 'open-path', spellcheck: 'false', autocomplete: 'off', autocapitalize: 'off',
      'aria-label': 'The folder of a project, or a .v file', placeholder: 'the folder of a project, or a .v file',
      value: s.typed || '', onkeydown: startKey,
      oninput: function (e) { s.typed = e.target.value; s.error = null; showOops(); browse(); } });
    var recent = h && h.recent.length ? [
      el('h2', { text: 'Recent' }),
      el('div', { class: 'recents' }, h.recent.map(function (r) {
        return el('button', { type: 'button', class: 'recent', onclick: function () { openPath(r.root); } },
          icon('project'),
          el('span', { class: 'what' }, el('b', { text: r.name }), el('small', { class: 'mono', text: r.show })),
          el('span', { class: 'meta' }, r.configured ? plural(r.theorems, 'theorem') + ' audited' : 'not set up',
            el('small', { text: ago(r.opened_at) })));
      }))] : null;
    return el('div', { class: 'start' },
      el('div', { class: 'startbar' },
        el('span', { class: 'wordmark', text: 'rocq-pacta' }), h ? el('span', { class: 'ver', text: h.version }) : null,
        el('span', { class: 'spacer' }),
        langPicker(),
        open ? el('a', { class: 'btn small', href: '#/', text: '← Back to ' + S.state.project.name }) : null),
      el('div', { class: 'startbody' },
        el('h1', { class: 'display', text: 'Open a project or a file' }),
        el('p', { class: 'lead', text: 'You read what a theorem says. The kernel checks its proof.' }),
        el('div', { class: 'opener' },
          crumbsNode(),
          el('div', { class: 'ofield' }, box,
            h && h.chooser ? el('button', { type: 'button', class: 'btn', id: 'open-choose', disabled: s.busy,
              title: 'Choose a folder in the system\'s own window', onclick: chooseFolder }, 'Browse…') : null,
            el('button', { type: 'button', class: 'btn primary', id: 'open-go', disabled: s.busy,
                           onclick: function () { openPath(document.getElementById('open-path').value); } }, s.busy ? 'Opening…' : 'Open')),
          el('div', { class: 'oops', id: 'open-error', role: 'alert', text: s.error || '' }),
          listingNode()),
        el('p', { class: 'okeys' }, key('↑'), key('↓'), ' choose  ', key('⇥'), ' go into a folder  ', key('⌥'), key('↑'), ' up one folder  ', key('⏎'), ' open'),
        recent,
        h && h.example ? el('p', { class: 'tryit' }, 'New here? ',
          el('button', { type: 'button', class: 'linkish', onclick: function () { openPath(h.example); } }, 'Open the example project'),
          ': one theorem, nine lines to read.') : null));
  }

  // -------------------------------------------------------------- project
  //
  // The page a project opens on. It answers, in this order: what state is
  // it in, how much of it does a person have to read, where is that, and
  // what is there to do. Everything is drawn from the kernel's dependency
  // graph and the source files; nothing is estimated.
  //
  // One picture carries the idea of the whole tool: everything the audited
  // theorems depend on, split into what a person reads, what only the kernel
  // needs, and what is taken on trust. The same three colours then show
  // where those parts live, file by file.

  var PARTS = {
    read: ['for a person to read', 'the definitions that give the statements their meaning'],
    kernel: ['only the kernel needs', 'lemmas and definitions used inside proofs: checked, never read'],
    trusted: ['taken on trust', 'from the installed libraries the policy trusts']
  };

  function dependStrip(sum) {
    var d = sum.depends, total = d.read + d.kernel + d.trusted;
    if (!total) return null;
    function seg(part, n, inner) {
      var node = el('div', { class: 'seg ' + part, title: fmt(n) + ' ' + T(PARTS[part][0]) }, inner);
      node.style.flexGrow = String(Math.max(n, total * 0.012));     // a thin part must still be seen
      return node;
    }
    var done = null;
    if (d.read && sum.read_done) {
      done = el('div', { class: 'done', title: sum.read_done + ' of them read' });
      done.style.width = (100 * sum.read_done / d.read) + '%';
    }
    function part(name, n, extra) {
      return el('div', { class: 'part ' + name },
        el('div', { class: 'n' }, el('span', { class: 'sw' }), fmt(n)),
        el('div', { class: 'l', text: PARTS[name][0] }),
        el('div', { class: 's', text: extra || PARTS[name][1] }));
    }
    return el('section', { class: 'depend' },
      el('div', { class: 'cap' }, (sum.theorems === 1 ? 'The audited theorem depends on ' : 'The ' + sum.theorems + ' audited theorems depend on '),
        el('b', { text: fmt(total) + ' declarations' }), '.'),
      el('div', { class: 'strip', role: 'img',
                  'aria-label': fmt(d.read) + ' to read, ' + fmt(d.kernel) + ' only the kernel needs, ' + fmt(d.trusted) + ' taken on trust' },
        seg('read', d.read, done), seg('kernel', d.kernel), seg('trusted', d.trusted)),
      el('div', { class: 'parts' },
        part('read', d.read, fmt(sum.read_lines) + ' lines · ' + (sum.read_done ? T(fmt(sum.read_done) + ' read so far') : T('none read yet'))),
        part('kernel', d.kernel), part('trusted', d.trusted)));
  }

  function clip(text, lines) {
    var all = (text || '').split('\n');
    return all.length > lines ? all.slice(0, lines).join('\n') + '\n…' : text;
  }

  function theoremCard(t) {
    var why = attention(t), p = t.parts || {};
    var toRead = (p.spec || 0) + (p.outside_spec || 0) + (p.subject || 0) + (p.axiom || 0);
    var r = t.reading, bar = null;
    if (r && r.of) bar = el('progress', { max: String(r.of), value: String(r.read) });
    return el('a', { class: 'tcard ' + (tone(t) || 'plain'), href: theoremHref(t.name) },
      el('div', { class: 'thead' },
        el('div', { class: 'tid' },
          el('div', { class: 'tname mono', title: t.name, text: shortName(t.name) }),
          el('div', { class: 'tpath', text: pathOf(t.name) + (t.where ? '  ·  ' + t.where.file + ':' + t.where.line : '') })),
        el('span', { class: 'go', text: why ? nextStep(t) : 'Open →' })),
      rocq('tstmt', clip(t.statement, 6)),
      el('div', { class: 'tfoot' },
        t.proved && !t.errors ? chip('Kernel-checked', 'kernel') : chip(t.proved ? plural(t.errors, 'error') : 'Not proved', 'assume'),
        chip(STATE[t.state], STATE_TONE[t.state]),
        t.reviewer ? el('span', { class: 'muted', text: t.reviewer + ' · ' + when(t.signed_at).slice(0, 10) }) : null,
        t.axioms ? chip(plural(t.axioms, 'axiom'), 'assume') : null,
        el('span', { class: 'spacer' }),
        el('span', { class: 'reading' }, bar,
          (r && r.of ? r.read + ' of ' + r.of + ' read' : plural(toRead, 'definition')) + ' · ' + fmt(t.review_lines) + ' lines')));
  }

  // ---- the project map
  //
  // Every source file as a tile whose area is its length, grouped by folder,
  // coloured by what it asks of a person. "Squarified" layout: tiles as
  // close to square as the sizes allow, biggest first.

  function squarify(items, x, y, w, h) {
    var total = 0, i = 0;
    items.forEach(function (it) { total += it.v; });
    if (!total || w <= 0 || h <= 0) return;
    var scale = w * h / total;
    while (i < items.length) {
      var side = Math.min(w, h), sum = 0, lo = Infinity, hi = 0, best = Infinity, j = i;
      while (j < items.length) {
        var a = items[j].v * scale, s2 = sum + a, mn = Math.min(lo, a), mx = Math.max(hi, a);
        var worst = Math.max(side * side * mx / (s2 * s2), s2 * s2 / (side * side * mn));
        if (j > i && worst > best) break;
        sum = s2; lo = mn; hi = mx; best = worst; j++;
      }
      var thick = sum / side, off = 0;
      for (var k = i; k < j; k++) {
        var len = items[k].v * scale / thick, it = items[k];
        if (w >= h) { it.x = x; it.y = y + off; it.w = thick; it.h = len; }
        else { it.x = x + off; it.y = y; it.w = len; it.h = thick; }
        off += len;
      }
      if (w >= h) { x += thick; w -= thick; } else { y += thick; h -= thick; }
      i = j;
    }
  }

  var MAP_FILES = 1500;     // beyond this a tile per file is dust: folders only

  function tileSays(f, audited) {
    var say = f.file + '  ·  ' + T(fmt(f.lines) + ' lines') + '  ·  ' + plural(f.proofs, 'proof');
    if (f.unproved) say += ', ' + T(f.unproved + ' unproved');
    if (audited) {
      say += '  ·  ' + (f.read ? T(plural(f.read, 'definition') + ' to read') + (f.kernel ? ', ' + T(f.kernel + ' more used by proofs') : '')
        : f.kernel ? T(f.kernel + ' used by proofs, none to read') : T('no audited theorem uses it'));
      if (f.spec) say += '  ·  ' + T('spec module');
    }
    return say;
  }

  function projectMap(P) {
    var audited = P.configured && P.summary.theorems > 0;
    function sw(cls, text) { return el('span', { class: 'lg' }, el('span', { class: 'sw ' + cls }), text); }
    // Drawn once the page is laid out: the picture is made for the width it
    // gets, so a label is as large as the stylesheet says and never scaled.
    setTimeout(drawMap, 0);
    return el('section', { class: 'mapbox' },
      el('div', { class: 'maplegend' },
        audited ? [sw('read', 'holds something a person reads'), sw('kernel', 'only the kernel needs it'),
                   sw('unreached', 'no audited theorem uses it'), sw('spec', 'spec module')]
                : sw('plain', 'a source file'),
        P.summary.proofs.total > P.summary.proofs.proved ? sw('flag', 'has unproved lemmas') : null,
        P.files.length > MAP_FILES ? el('span', { class: 'muted', text: fmt(P.files.length) + ' files: shown by folder' }) : null),
      el('div', { id: 'pmap' }),
      el('div', { class: 'mapsays', id: 'map-says',
        text: 'A tile is a source file and its area is its length. Point at one to see what is in it; click to open its proofs.' }));
  }

  function drawMap() {
    var box = document.getElementById('pmap'), caption = document.getElementById('map-says'), P = S.detail;
    if (!box || !P || !P.files || route().page !== 'home') return;
    var audited = P.configured && P.summary.theorems > 0;
    var W = Math.max(box.clientWidth, 240), n = P.files.length;
    var H = Math.round(Math.max(150, Math.min(520, W * (n > 80 ? 0.6 : n > 14 ? 0.46 : 0.26))));
    var groups = {}, order = [];
    P.files.forEach(function (f) {
      var cut = f.file.indexOf('/'), dir = cut < 0 ? '' : f.file.slice(0, cut);
      if (!groups[dir]) { groups[dir] = { dir: dir, files: [], v: 0 }; order.push(groups[dir]); }
      groups[dir].files.push({ f: f, v: Math.max(f.lines, 1) });
      groups[dir].v += Math.max(f.lines, 1);
    });
    order.sort(function (a, b) { return b.v - a.v; });
    squarify(order, 0, 0, W, H);
    var coarse = n > MAP_FILES;
    var svg = sv('svg', { class: 'pmap', viewBox: '0 0 ' + W + ' ' + H, width: W, height: H, role: 'img',
                          'aria-label': 'The source files, each as large as it is long' });
    function says(text) { if (caption) caption.textContent = text; }
    order.forEach(function (g) {
      var label = order.length > 1 && g.w > 70 && g.h > 46, top = label ? 17 : 0, pad = order.length > 1 ? 3 : 0;
      if (order.length > 1) svg.appendChild(sv('rect', { class: 'grp', x: g.x + 1, y: g.y + 1, width: Math.max(g.w - 2, 0), height: Math.max(g.h - 2, 0), rx: 5 }));
      if (label) svg.appendChild(sv('text', { class: 'glabel', x: g.x + 9, y: g.y + 14, text: (g.dir || '(top folder)') + '/' }));
      if (coarse) return;
      g.files.sort(function (a, b) { return b.v - a.v; });
      squarify(g.files, g.x + pad, g.y + pad + top, g.w - 2 * pad, g.h - 2 * pad - top);
      g.files.forEach(function (it) {
        var f = it.f, w = Math.max(it.w - 2, 0.5), h = Math.max(it.h - 2, 0.5);
        var part = audited ? f.part : 'plain';
        var go = function () { location.hash = '#/prove?file=' + encodeURIComponent(f.file); };
        var node = sv('g', { class: 'tile ' + part + (f.spec ? ' spec' : '') + (f.unproved ? ' bad' : ''), tabindex: '0', role: 'link',
          'aria-label': tileSays(f, audited),
          onmouseenter: function () { says(tileSays(f, audited)); }, onfocus: function () { says(tileSays(f, audited)); },
          onclick: go, onkeydown: function (e) { if (e.key === 'Enter') go(); } },
          sv('rect', { x: it.x + 1, y: it.y + 1, width: w, height: h, rx: 3 }));
        if (f.unproved) node.appendChild(sv('circle', { class: 'flag', cx: it.x + w - 5, cy: it.y + 7, r: 3 }));
        if (w > 44 && h > 17) {
          var name = f.file.slice(f.file.lastIndexOf('/') + 1).replace(/\.v$/, ''), room = Math.floor((w - 10) / 6.4);
          node.appendChild(sv('text', { x: it.x + 6, y: it.y + 14, translate: 'no', text: name.length > room ? name.slice(0, Math.max(room - 1, 1)) + '…' : name }));
          if (h > 33 && w > 62) {
            node.appendChild(sv('text', { class: 'sub', x: it.x + 6, y: it.y + 27,
              text: audited && f.read ? f.read + ' to read' : fmt(f.lines) + ' lines' }));
          }
        }
        svg.appendChild(node);
      });
    });
    while (box.firstChild) box.removeChild(box.firstChild);
    box.appendChild(svg);
  }

  // ---- the architecture of the spec
  //
  // The global view: the modules that hold what a person reads, in rows.
  // A module sits one row below the lowest module that uses it, so every
  // row uses only rows below it. That makes the picture an order to read
  // in: the top row is what the statements are written in, the bottom row
  // is what everything is made of, and nobody has to pick a place to start.
  // The review sheet lists its definitions in the same order.
  //
  // Only the uses that are not implied by others are drawn (if A uses B and
  // B uses C, the line from A to C is left out): 138 lines became 48 on the
  // project this was made for, and the picture can be read.

  function modShort(name) { return name.slice(name.lastIndexOf('.') + 1); }
  // Where a module stands with the person reviewing: signed when every
  // audited theorem resting on it has a current sign-off, read when all its
  // definitions are marked read. Taken from the state each poll brings, so a
  // sign-off shows at once.
  function modState(m) {
    var ts = (m.theorems || []).map(function (name) {
      return S.state.theorems.filter(function (t) { return t.name === name; })[0];
    }).filter(Boolean);
    if (ts.length && ts.every(function (t) { return t.state === 'signed'; })) return { key: 'signed', ts: ts };
    if (ts.some(function (t) { return t.state === 'stale'; })) return { key: 'stale', ts: ts };
    // Signed as part of one theorem, still waiting for another that also
    // rests on it: its definitions have been vouched for, so it is not
    // "unsigned", but it is not done either.
    if (ts.some(function (t) { return t.state === 'signed'; })) return { key: 'part', ts: ts };
    if (m.definitions && m.read >= m.definitions) return { key: 'read', ts: ts };
    return { key: '', ts: ts };
  }

  function modStateSays(m) {
    var st = modState(m), names = function (list) { return list.map(function (t) { return shortName(t.name); }).join(', '); };
    if (st.key === 'signed') return 'Signed: every theorem resting on it is signed (' + names(st.ts) + ')';
    if (st.key === 'stale') return 'Sign-off stale for ' + names(st.ts.filter(function (t) { return t.state === 'stale'; })) + ': something changed since; review again';
    var waiting = st.ts.filter(function (t) { return t.state !== 'signed'; });
    if (st.key === 'part') return 'Signed with ' + names(st.ts.filter(function (t) { return t.state === 'signed'; })) +
      '; also rests under ' + names(waiting) + ', not signed yet';
    if (st.key === 'read') return 'All read; waiting for the sign-off of ' + names(waiting);
    return null;
  }

  function modSays(m, A) {
    var uses = [], usedBy = [];
    A.edges.forEach(function (e) {
      if (e[0] === m.module) uses.push(modShort(e[1]));
      if (e[1] === m.module) usedBy.push(modShort(e[0]));
    });
    var say = m.module + '  ·  ' + T('row ' + (m.row + 1)) + '  ·  ' + plural(m.definitions, 'definition') + ', ' + T(fmt(m.lines) + ' lines');
    if (m.read) say += ', ' + T(m.read + ' read');
    if (m.named.length) say += '  ·  ' + (m.named.length === 1 ? T('named in a statement') : T('named in ' + m.named.length + ' statements'));
    if (m.spec) say += '  ·  ' + T('spec module');
    var where = modStateSays(m);
    if (where) say += '\n' + T(where);
    if (usedBy.length) say += '\n' + T('used by ' + usedBy.join(', '));
    if (uses.length) say += (usedBy.length ? '  ·  ' : '\n') + T('uses ' + uses.join(', '));
    return say;
  }

  // Two pictures of how things are built, one switch between them. "The
  // spec": the modules that give the audited statements their meaning, laid
  // out by what their definitions mention; where to start reading. "The
  // whole project": every module, laid out by what it imports, coloured by
  // the part it plays for the audited theorems.
  function archSwitch(P) {
    if (!P.project_architecture) return null;
    function b(whole, text, tip) {
      return el('button', { type: 'button', class: S.archWhole === whole ? 'on' : '', title: tip, 'aria-pressed': S.archWhole === whole ? 'true' : 'false',
        onclick: function () {
          S.archWhole = whole;
          try { localStorage.setItem('rocq-pacta-arch', whole ? 'project' : 'spec'); } catch (e) { /* private mode */ }
          render(true);
        } }, text);
    }
    return el('span', { class: 'seg' },
      b(false, 'The spec', 'Only the modules that give the audited statements their meaning, and where to start reading'),
      b(true, 'Whole project', 'Every module of the project, by what it imports'));
  }

  function archSection(P) {
    var whole = S.archWhole && P.project_architecture;
    var A = whole ? P.project_architecture : P.architecture;
    if (!A || !A.modules.length) {
      if (!P.project_architecture) return null;
      whole = true; A = P.project_architecture;
    }
    function sw(cls, text) { return el('span', { class: 'lg' }, el('span', { class: 'sw ' + cls }), text); }
    setTimeout(drawArch, 0);
    var head = sectionHead(whole ? 'How the project is built' : 'How the spec is built', archSwitch(P));
    if (whole) {
      var count = function (part) { return A.modules.filter(function (m) { return m.part === part; }).length; };
      return [head, el('section', { class: 'archbox' },
        el('div', { class: 'archhead' },
          el('p', { class: 'archsays' },
            el('b', { text: 'All ' + plural(A.modules.length, 'module') + ', by what each imports.' }), ' ' +
            (A.rows > 1 ? 'Each row imports only from the rows below it; the top row is imported by nothing.' : ''),
            el('span', { class: 'scope', text: count('read') + ' give the audited statements their meaning, ' + count('kernel') +
              ' are used only inside their proofs, ' + count('unreached') + ' are not used by any audited theorem.' }))),
        el('div', { class: 'maplegend' },
          sw('pread', 'gives the statements meaning'), sw('pkernel', 'used only in proofs'), sw('punused', 'not used by an audited theorem'),
          sw('anamed', 'holds an audited theorem'),
          A.modules.some(function (m) { return m.spec; }) ? sw('spec', 'spec module') : null,
          A.modules.some(function (m) { return m.unproved; }) ? sw('flag', 'has unfinished proofs') : null,
          el('span', { class: 'lg' }, el('span', { class: 'sw aline' }), 'imports')),
        el('div', { id: 'parch' }),
        el('div', { class: 'mapsays', id: 'arch-says', text: '' }))];
    }
    var top = A.modules.filter(function (m) { return m.row === 0; });
    var first = top.filter(function (m) { return m.open; })[0];
    return [head, el('section', { class: 'archbox' },
      el('div', { class: 'archhead' },
        el('p', { class: 'archsays' },
          el('b', { text: 'Read from the top row down.' }), ' ' +
          (A.rows > 1 ? 'Each row uses only the rows below it, so every idea comes before what it is made of.' : ''),
          el('span', { class: 'scope', title: 'Modules used only inside proofs, and trusted libraries, are left out. "Whole project" shows every module.',
            text: A.modules.length + ' of the project\'s ' + plural(A.project_modules || A.modules.length, 'module') + ': those that give the statements their meaning.' })),
        first ? el('a', { class: 'btn', href: theoremHref(first.open.theorem, first.open.at) }, 'Start at the top') : null),
      el('div', { class: 'maplegend' },
        sw('amod', 'to read'), sw('adone', 'read so far'), sw('aread', 'all read'),
        A.modules.some(function (m) { return modState(m).key === 'part'; }) ? sw('apart', 'signed for some of its theorems') : null,
        sw('asigned', 'signed'),
        A.modules.some(function (m) { return modState(m).key === 'stale'; }) ? sw('astale', 'sign-off stale') : null,
        sw('anamed', 'named in a statement'),
        A.modules.some(function (m) { return m.spec; }) ? sw('spec', 'spec module') : null,
        el('span', { class: 'lg' }, el('span', { class: 'sw aline' }), 'uses')),
      el('div', { id: 'parch' }),
      el('div', { class: 'mapsays', id: 'arch-says', text: '' }))];
  }

  // One line about a module of the whole-project picture.
  function fileSays(m, A) {
    var uses = [], usedBy = [];
    A.edges.forEach(function (e) {
      if (e[0] === m.module) uses.push(modShort(e[1]));
      if (e[1] === m.module) usedBy.push(modShort(e[0]));
    });
    var say = m.module + '  ·  ' + m.file + '  ·  ' + T(fmt(m.lines) + ' lines') + ', ' + plural(m.proofs, 'proof') +
      (m.unproved ? ' ' + T('(' + m.unproved + ' unfinished)') : '');
    say += '\n' + T(({ read: 'Gives the audited statements their meaning', kernel: 'Used only inside the proofs of the audited theorems',
                     unreached: 'Not used by any audited theorem' })[m.part]);
    if (m.holds.length) say += '  ·  ' + T('holds ' + m.holds.map(shortName).join(', '));
    if (m.spec) say += '  ·  ' + T('spec module');
    if (usedBy.length) say += '\n' + T('imported by ' + usedBy.join(', '));
    if (uses.length) say += (usedBy.length ? '  ·  ' : '\n') + T('imports ' + uses.join(', '));
    return say;
  }

  function drawArch() {
    var box = document.getElementById('parch'), caption = document.getElementById('arch-says'), P = S.detail;
    var whole = !!(P && P.project_architecture && (S.archWhole || !(P.architecture && P.architecture.modules.length)));
    var A = P && (whole ? P.project_architecture : P.architecture);
    if (!box || !A || route().page !== 'home') return;
    var says = whole ? fileSays : modSays, act = whole ? 'open its proofs' : 'read it';
    var W = Math.max(box.clientWidth, 280), GUT = 30, GAP = 10, BH = 42, ROW = 74, TOP = 6, MINW = 100, MAXW = 196;
    var avail = W - GUT - 2;
    var fit = Math.max(2, Math.floor((avail + GAP) / (MINW + GAP)));       // boxes a row can hold

    // The rows. A row with more modules than fit shows its longest and one
    // box for the rest: at any size the picture stays a picture.
    var rows = [], by = {}, hidden = 0;
    A.modules.forEach(function (m) { (rows[m.row] = rows[m.row] || []).push({ m: m, id: m.module }); });
    rows = rows.filter(Boolean);
    rows.forEach(function (row) {
      if (row.length > fit) {
        var rest = row.splice(fit - 1);
        hidden += rest.length;
        row.push({ rest: rest, id: '\n' + row[0].m.row });
      }
      row.forEach(function (n, i) { n.p = (i + 0.5) / row.length; if (n.m) by[n.id] = n; });
    });
    var edges = A.edges.filter(function (e) { return by[e[0]] && by[e[1]]; });
    var down = {}, up = {};
    edges.forEach(function (e) { (down[e[0]] = down[e[0]] || []).push(e[1]); (up[e[1]] = up[e[1]] || []).push(e[0]); });

    // Fewer crossings: each module moves towards the middle of what it is
    // tied to, a few times down the rows and back up.
    function settle(row, near) {
      row.forEach(function (n) {
        var ties = n.m ? (near[n.id] || []) : [], sum = 0;
        ties.forEach(function (id) { sum += by[id].p; });
        n.want = ties.length ? sum / ties.length : n.p;
      });
      row.sort(function (a, b) { return a.want - b.want || (a.id < b.id ? -1 : 1); });
      row.forEach(function (n, i) { n.p = (i + 0.5) / row.length; });
    }
    for (var pass = 0; pass < 6; pass++) {
      var i;
      for (i = 1; i < rows.length; i++) settle(rows[i], up);
      for (i = rows.length - 2; i >= 0; i--) settle(rows[i], down);
    }

    var most = 1;
    A.modules.forEach(function (m) { most = Math.max(most, m.lines); });
    rows.forEach(function (row, r) {
      var n = row.length, bw = Math.min(MAXW, (avail - GAP * (n - 1)) / n), total = n * bw + GAP * (n - 1);
      row.forEach(function (node, i) {
        node.w = bw; node.x = GUT + (avail - total) / 2 + i * (bw + GAP); node.y = TOP + r * ROW;
      });
    });
    var H = TOP + rows.length * ROW - (ROW - BH) + 6;
    var svg = sv('svg', { class: 'parch', viewBox: '0 0 ' + W + ' ' + H, width: W, height: H, role: 'img',
      'aria-label': 'The modules of ' + (whole ? 'the project' : 'the spec') + ' in ' + rows.length + ' rows, the top row first' });

    // Lines first, so that the boxes sit on them. Where several lines meet a
    // box they are spread along its edge.
    var outOf = {}, into = {};
    edges.forEach(function (e) { (outOf[e[0]] = outOf[e[0]] || []).push(e); (into[e[1]] = into[e[1]] || []).push(e); });
    Object.keys(outOf).forEach(function (id) { outOf[id].sort(function (a, b) { return by[a[1]].x - by[b[1]].x; }); });
    Object.keys(into).forEach(function (id) { into[id].sort(function (a, b) { return by[a[0]].x - by[b[0]].x; }); });
    var lines = [];
    edges.forEach(function (e) {
      var a = by[e[0]], b = by[e[1]], oa = outOf[e[0]], ib = into[e[1]];
      var x1 = a.x + a.w * (oa.indexOf(e) + 1) / (oa.length + 1), y1 = a.y + BH;
      var x2 = b.x + b.w * (ib.indexOf(e) + 1) / (ib.length + 1), y2 = b.y;
      var bend = Math.max(16, (y2 - y1) * 0.5);
      var path = sv('path', { class: 'aline', d: 'M' + x1 + ' ' + y1 + 'C' + x1 + ' ' + (y1 + bend) + ' ' + x2 + ' ' + (y2 - bend) + ' ' + x2 + ' ' + y2 });
      lines.push({ e: e, node: path });
      svg.appendChild(path);
    });

    rows.forEach(function (row, r) {
      svg.appendChild(sv('text', { class: 'arow', x: 4, y: TOP + r * ROW + BH / 2 + 4, text: String(row[0].m.row + 1) }));
      row.forEach(function (node) {
        if (node.rest) {
          var lines2 = 0;
          node.rest.forEach(function (n) { lines2 += n.m.lines; });
          var folded = node.rest.map(function (n) { return modShort(n.m.module); }).join(', ');
          var tell = function () { if (caption) caption.textContent = 'Also in row ' + (node.rest[0].m.row + 1) + ': ' + folded + '.'; };
          svg.appendChild(sv('g', { class: 'amod more', tabindex: '0', 'aria-label': 'Also in this row: ' + folded,
                                    onmouseenter: tell, onfocus: tell, onmouseleave: function () { focus(null); }, onblur: function () { focus(null); } },
            sv('rect', { x: node.x, y: node.y, width: node.w, height: BH, rx: 7 }),
            sv('text', { x: node.x + 10, y: node.y + 17, text: '+ ' + node.rest.length + ' more' }),
            sv('text', { class: 'sub', x: node.x + 10, y: node.y + 31, text: fmt(lines2) + ' lines' })));
          return;
        }
        var m = node.m, room = Math.floor((node.w - 20) / 6.5), name = modShort(m.module);
        if (whole) {
          var gw = function () { location.hash = '#/prove?file=' + encodeURIComponent(m.file); };
          var gp = sv('g', { class: 'amod p' + m.part + (m.holds.length ? ' named' : '') + (m.spec ? ' spec' : ''), tabindex: '0', role: 'link',
            'aria-label': fileSays(m, A).replace(/\n/g, '. '),
            onmouseenter: function () { focus(m.module); }, onfocus: function () { focus(m.module); },
            onmouseleave: function () { focus(null); }, onblur: function () { focus(null); },
            onclick: gw, onkeydown: function (e) { if (e.key === 'Enter') gw(); } },
            sv('rect', { x: node.x, y: node.y, width: node.w, height: BH, rx: 7 }),
            m.holds.length ? sv('rect', { class: 'mark', x: node.x, y: node.y + 7, width: 3, height: BH - 14, rx: 1.5 }) : null,
            m.unproved ? sv('circle', { class: 'flag', cx: node.x + node.w - 9, cy: node.y + 9, r: 3.5 }) : null,
            sv('text', { x: node.x + 10, y: node.y + 17, translate: 'no', text: name.length > room ? name.slice(0, Math.max(room - 1, 1)) + '…' : name }),
            sv('text', { class: 'sub', x: node.x + 10, y: node.y + 30,
              text: node.w > 128 ? fmt(m.lines) + ' lines · ' + plural(m.proofs, 'proof') : fmt(m.lines) + ' l.' }),
            sv('rect', { class: 'size', x: node.x + 10, y: node.y + BH - 6, width: Math.max((node.w - 20) * m.lines / most, 2), height: 2, rx: 1 }));
          node.g = gp;
          svg.appendChild(gp);
          return;
        }
        var go = function () { if (m.open) location.hash = theoremHref(m.open.theorem, m.open.at); };
        var ms = modState(m).key, wide = node.w > 128;
        var sub = ms === 'signed' ? (wide ? '✓ signed · ' + plural(m.definitions, 'definition') : '✓ signed')
          : ms === 'stale' ? (wide ? 'sign-off stale: review' : 'stale')
          : ms === 'part' ? (function () {
              var all = modState(m).ts, done = all.filter(function (t) { return t.state === 'signed'; }).length;
              return (wide ? '✓ signed · ' : '✓ ') + done + ' of ' + all.length; })()
          : ms === 'read' ? (wide ? '✓ read · not signed yet' : '✓ read')
          : wide ? m.definitions + ' to read · ' + fmt(m.lines) + ' lines' : m.definitions + ' · ' + fmt(m.lines) + ' l.';
        var g = sv('g', { class: 'amod' + (ms ? ' ' + ms : '') + (m.named.length ? ' named' : '') + (m.spec ? ' spec' : ''), tabindex: '0', role: 'link',
          'aria-label': modSays(m, A).replace(/\n/g, '. '),
          onmouseenter: function () { focus(m.module); }, onfocus: function () { focus(m.module); },
          onmouseleave: function () { focus(null); }, onblur: function () { focus(null); },
          onclick: go, onkeydown: function (e) { if (e.key === 'Enter') go(); } },
          sv('rect', { x: node.x, y: node.y, width: node.w, height: BH, rx: 7 }),
          m.named.length ? sv('rect', { class: 'mark', x: node.x, y: node.y + 7, width: 3, height: BH - 14, rx: 1.5 }) : null,
          sv('text', { x: node.x + 10, y: node.y + 17, translate: 'no', text: name.length > room ? name.slice(0, Math.max(room - 1, 1)) + '…' : name }),
          sv('text', { class: 'sub', x: node.x + 10, y: node.y + 30, text: sub }),
          // How long it is among the others, and how much of it is read.
          sv('rect', { class: 'size', x: node.x + 10, y: node.y + BH - 6, width: Math.max((node.w - 20) * m.lines / most, 2), height: 2, rx: 1 }),
          m.read_lines ? sv('rect', { class: 'done', x: node.x + 10, y: node.y + BH - 6, width: Math.max((node.w - 20) * m.read_lines / most, 2), height: 2, rx: 1 }) : null);
        node.g = g;
        svg.appendChild(g);
      });
    });

    function focus(id) {
      var on = {};
      if (id) on[id] = true;
      lines.forEach(function (l) {
        var hit = id && (l.e[0] === id || l.e[1] === id);
        l.node.setAttribute('class', 'aline' + (hit ? ' on' : ''));
        if (hit) { on[l.e[0]] = true; on[l.e[1]] = true; }
      });
      svg.setAttribute('class', 'parch' + (id ? ' focus' : ''));
      Object.keys(by).forEach(function (k) {
        var g = by[k].g, base = g.getAttribute('class').replace(' on', '');
        g.setAttribute('class', base + (on[k] ? ' on' : ''));
      });
      if (caption) {
        caption.textContent = id ? says(by[id].m, A)
          : plural(A.modules.length, 'module') + ' in ' + plural(A.rows, 'row') + (hidden ? ' (' + hidden + ' folded into "+ more")' : '') +
            '. Point at a module to see what it ' + (whole ? 'imports and what imports it' : 'uses and what uses it') + '; click to ' + act + '.';
      }
    }
    focus(null);
    while (box.firstChild) box.removeChild(box.firstChild);
    box.appendChild(svg);
  }

  function proofsLine(sum) {
    var p = sum.proofs;
    if (!p.total) return el('div', { class: 'empty', text: 'The sources state no lemma with a proof.' });
    function seg(cls, n) {
      if (!n) return null;
      var node = el('div', { class: 'seg ' + cls, title: fmt(n) + ' ' + T(({ kernel: 'proved', assume: 'Admitted', 'assume open': 'not finished' })[cls]) });
      node.style.flexGrow = String(n);
      return node;
    }
    var open = p.admitted + p.open;
    return el('section', { class: 'proofline' },
      el('div', { class: 'strip thin' }, seg('kernel', p.proved), seg('assume', p.admitted), seg('assume open', p.open)),
      el('div', { class: 'cap' }, el('b', { text: plural(p.total, 'proof') }),
        ' in ' + plural(sum.files, 'file') + ' · ' + fmt(sum.lines) + ' lines.  ',
        open ? el('span', { class: 'bad', text: fmt(open) + ' not finished' + (p.admitted ? ' (' + p.admitted + ' Admitted)' : '') })
             : 'Every one ends in Qed or Defined.',
        '  ', el('a', { class: 'more', href: '#/prove', text: 'Proof desk →' })));
  }

  // ---- a project that is not set up yet: choosing what to audit
  //
  // Opening never needs this. It is what turns a project that can be looked
  // at into one whose theorems can be reviewed and signed, and it writes one
  // file, shown in full before it is written.

  function loadSetup() {
    var u = S.setup;
    var asked = u.find;
    api('/api/setup?find=' + encodeURIComponent(asked)).then(function (v) {
      if (u.find !== asked) return;       // a later search is on its way
      u.view = v; u.error = null;
      // A set-up project starts from what it audits now.
      if (v.configured && !u.seeded) { u.chosen = v.current.slice(); u.seeded = true; }
      if (!setupShown()) return;
      // The list answers the search box as it is typed in: draw it, and give
      // the box its focus and caret back.
      var box = document.getElementById('setup-find'), at = box && document.activeElement === box ? box.selectionStart : null;
      render(at !== null);
      box = document.getElementById('setup-find');
      if (at !== null && box) { box.focus(); try { box.setSelectionRange(at, at); } catch (e) { /* not a text box */ } }
    }, function (e) { u.error = e.message; if (setupShown()) render(); });
  }
  function setupShown() { var p = route().page; return p === 'home' || p === 'audit'; }
  function sameList(a, b) { return a.length === b.length && a.every(function (x) { return b.indexOf(x) >= 0; }); }
  function auditChanged() { var u = S.setup; return !!(u.view && u.view.configured && !sameList(u.chosen, u.view.current)); }
  function auditPage() {
    if (!S.state.project.configured) { location.hash = '#/'; return null; }
    return [el('h1', { text: 'What is audited' }),
      el('p', { class: 'hint', text: 'The theorems a person vouches for. Add the results you care about; everything they rest on is found for you. Sign-offs already made are kept.' }),
      auditDone(), setupCard()];
  }
  function auditDone() {
    var d = S.setup.done;
    if (!d) return null;
    var n = d.added.length;
    return el('div', { class: 'result good' }, 'Written to trust.json. ',
      n ? plural(n, 'theorem') + ' added: ' + (n === 1 ? 'it is' : 'they are') + ' being analysed, then ' + (n === 1 ? 'waits' : 'wait') + ' for a sign-off. ' : '',
      d.removed.length ? plural(d.removed.length, 'theorem') + ' no longer audited. ' : '',
      el('a', { href: '#/', text: 'Back to the project →' }));
  }
  function setupDraft(write) {
    var u = S.setup;
    if (u.busy || !u.chosen.length) return;
    u.busy = true; u.error = null; render(true);
    var body = { theorems: u.chosen, write: !!write };
    if (write && u.draft && u.draft.base) body.base = u.draft.base;
    api('/api/setup', body).then(function (d) {
      u.busy = false; u.draft = d;
      if (d.written && d.change) {
        u.done = d.change; u.draft = null; u.seeded = false; u.view = null;
        S.state.stamp = null; poll(); render(true); return;
      }
      if (d.written) { S.state.stamp = null; S.detail = null; S.detailFor = null; u.view = null; u.seeded = false; poll(); }
      render(true);
    }, function (e) { u.busy = false; u.error = e.message; render(true); });
  }
  function setupCard() {
    var u = S.setup, v = u.view;
    if (!v) { if (!u.error) loadSetup(); return el('div', { class: 'card' }, u.error ? el('div', { class: 'result bad', text: u.error }) : el('span', { class: 'muted', text: 'Reading the sources…' })); }
    function toggle(name, on) {
      u.chosen = u.chosen.filter(function (n) { return n !== name; });
      if (on) u.chosen.push(name);
      u.draft = null; render(true);
    }
    var rows = v.statements.slice().reverse().map(function (s) {
      var on = u.chosen.indexOf(s.name) >= 0;
      return el('label', { class: 'pick' + (on ? ' on' : '') },
        el('input', { type: 'checkbox', checked: on, onchange: function (e) { toggle(s.name, e.target.checked); } }),
        el('span', { class: 'what' }, el('span', { class: 'mono', text: shortName(s.name) }),
          el('small', { text: pathOf(s.name) + '  ·  ' + s.file + ':' + s.line + (s.status === 'proved' ? '' : '  ·  ' + s.status) })),
        el('span', { class: 'tag', text: s.kind }));
    });
    var draft = null, change = v.configured;
    if (change && u.draft && !u.draft.written) draft = auditDraft(u);
    else if (u.draft && !u.draft.written) {
      var pol = u.draft.policy;
      draft = el('div', { class: 'draft' },
        el('p', { class: 'hint', text: 'This is the whole file. It will be written to ' + u.draft.file + ' and nothing else is touched.' }),
        el('pre', { class: 'json', text: u.draft.text }),
        el('ul', { class: 'notes' },
          el('li', { text: 'spec_modules: the files these theorems are stated in. Only a person may change them.' }),
          el('li', { text: 'trusted_libraries: installed libraries the sources import (' + pol.trusted_libraries.join(', ') + '). Taken on trust, never shown.' }),
          pol.allowed_rocq_args.length ? el('li', { text: 'allowed_rocq_args: what ' + v.coqproject + ' passes to rocq.' }) : null,
          v.refused_args.length ? el('li', { class: 'bad', text: v.coqproject + ' passes ' + v.refused_args.join(', ') + ', which changes the logic. It is not allowed here: add it yourself if you mean it.' }) : null,
          v.plugins.length ? el('li', { class: 'bad', text: 'The sources load OCaml plugins (' + v.plugins.join(', ') + '). They are not allowed here: list them under allowed_plugins yourself if you trust them.' }) : null),
        el('div', { class: 'row' },
          el('button', { type: 'button', class: 'btn primary', disabled: u.busy, onclick: function () { setupDraft(true); } }, 'Write trust.json'),
          el('button', { type: 'button', class: 'btn', onclick: function () { u.draft = null; render(true); } }, 'Not yet')));
    }
    var ready = change ? auditChanged() && u.chosen.length > 0 : u.chosen.length > 0;
    var label = change ? (!u.chosen.length ? 'Keep at least one theorem' : ready ? 'Show the change to trust.json' : 'Tick or untick a theorem')
                       : (u.chosen.length ? 'Show the trust.json this makes' : 'Tick at least one theorem');
    return el('section', { class: 'card setup' },
      el('div', { class: 'title' }, el('b', { text: change ? 'Audited theorems' : 'Choose what to audit' }),
        el('small', { text: fmt(v.total) + ' theorems and lemmas in ' + plural(v.files, 'file') + ' · ' + v.coqproject })),
      change ? null : el('p', { class: 'hint', text: 'Tick the theorems a person should vouch for: usually the few final results. Everything they rest on is found for you.' }),
      el('div', { class: 'filter' },
        el('input', { type: 'search', id: 'setup-find', 'aria-label': 'Find a theorem by name', placeholder: 'Find by name', value: u.find,
                      oninput: function (e) { u.find = e.target.value; loadSetup(); } }),
        el('span', { class: 'muted', text: v.find ? v.matching + ' match' + (v.matching === 1 ? '' : 'es') + (v.matching > v.statements.length ? ', the last ' + v.statements.length + ' shown' : '')
          : 'stated with the word Theorem' + (v.matching > v.statements.length ? ': the last ' + v.statements.length + ' of ' + v.matching : '') })),
      el('div', { class: 'picks' }, rows.length ? rows : el('div', { class: 'empty', text: 'Nothing matches.' })),
      u.chosen.length ? el('div', { class: 'chosen' }, el('span', { class: 'muted', text: change ? 'Audited:' : 'Chosen:' }), u.chosen.map(function (n) {
        var fresh = change && v.current.indexOf(n) < 0;
        return el('button', { type: 'button', class: 'chip human' + (fresh ? ' fresh' : ''), title: n + '\nClick to remove', onclick: function () { toggle(n, false); } },
          (fresh ? '+ ' : '') + shortName(n) + '  ×');
      })) : null,
      change ? (function () {
        var gone = v.current.filter(function (n) { return u.chosen.indexOf(n) < 0; });
        return gone.length ? el('div', { class: 'chosen' }, el('span', { class: 'muted', text: 'No longer audited:' }), gone.map(function (n) {
          return el('button', { type: 'button', class: 'chip gone', title: n + '\nClick to keep it audited', onclick: function () { toggle(n, true); } }, shortName(n) + '  ↺');
        })) : null;
      })() : null,
      u.error ? el('div', { class: 'result bad', text: u.error }) : null,
      draft || el('div', { class: 'row' },
        el('button', { type: 'button', class: 'btn primary', disabled: !ready || u.busy, onclick: function () { u.done = null; setupDraft(false); } }, label),
        change && auditChanged() ? el('button', { type: 'button', class: 'btn', onclick: function () { u.chosen = v.current.slice(); u.draft = null; u.error = null; render(true); } }, 'Start over') : null));
  }

  // What writing the new list changes, said before it is written. The file is
  // shown in full below it, as for the first trust.json.
  function auditDraft(u) {
    var c = u.draft.change;
    return el('div', { class: 'draft' },
      el('ul', { class: 'notes' },
        c.added.length ? el('li', null, el('b', { text: 'Audited from now on: ' }), el('span', { class: 'mono', text: c.added.join(', ') }),
          '. Each waits for a person to read and sign it.') : null,
        c.removed.length ? el('li', null, el('b', { text: 'No longer audited: ' }), el('span', { class: 'mono', text: c.removed.join(', ') }),
          '. Their sign-offs stay in the ledger; nothing watches them any more.') : null,
        c.spec_added.length ? el('li', null, el('b', { text: 'Added to spec_modules: ' }), c.spec_added.join(', '),
          '. The files the new theorems are stated in. Only a person may change them.') : null,
        c.removed.length ? el('li', { text: 'spec_modules keeps every module it had: taking one out would let an agent edit a definition another theorem may rest on. Remove it by hand if you mean it.' }) : null,
        el('li', { text: 'Nothing else in the file changes.' })),
      el('details', null, el('summary', { text: 'The whole new ' + 'trust.json' }), el('pre', { class: 'json', text: u.draft.text })),
      el('div', { class: 'row' },
        el('button', { type: 'button', class: 'btn primary', disabled: u.busy, onclick: function () { setupDraft(true); } }, 'Write trust.json'),
        el('button', { type: 'button', class: 'btn', onclick: function () { u.draft = null; render(true); } }, 'Not yet')));
  }

  function withRail(main, rail) {
    return rail ? el('div', { class: 'split' }, el('div', null, main), el('aside', { class: 'rail' }, rail)) : main;
  }

  function projectPage(P) {
    var st = S.state, b = st.build;
    var head = el('div', { class: 'phead' },
      el('h1', { class: 'display', text: st.project.name }),
      el('div', { class: 'psub' },
        el('span', { class: 'mono', text: st.project.show || st.project.path }),
        P ? el('span', { text: P.coqproject }) : null,
        P ? el('span', { text: plural(P.summary.files, 'file') + ' · ' + fmt(P.summary.lines) + ' lines' }) : null));
    var rail = S.envOpen ? envCard('project') : null;
    if (b.first && b.status === 'building') return withRail([head, depsPanel(), waitPanel(), S.guide ? guide() : null], null);
    if (!P) return [head, depsPanel(), buildBanner()];
    var sum = P.summary, out = [head, depsPanel(), buildBanner()];

    if (!P.configured) {
      out.push(el('p', { class: 'state', text: 'Nothing in this project is audited yet.' }));
      out.push(el('p', { class: 'statesub', text: 'You can look around and work on its proofs as it is. To have its theorems reviewed and signed, choose which ones a person should vouch for.' }));
      out.push(setupCard());
      out.push(el('h2', { text: 'Proofs' })); out.push(proofsLine(sum));
      if (st.unproved.length) out.push(unprovedTable());
      out.push(el('h2', { text: 'Files' })); out.push(projectMap(P));
      return withRail(out, rail);
    }

    // ---- the state, in one sentence, and the one thing to do next
    var left = sum.theorems - sum.signed, notProved = sum.theorems - sum.proved;
    out.push(el('p', { class: 'state' },
      sum.signed === sum.theorems ? [el('b', { class: 'human', text: sum.theorems === 1 ? 'The audited theorem is signed.' : 'All ' + sum.theorems + ' audited theorems are signed.' })]
        : sum.theorems === 1 ? [el('b', { text: 'One theorem is audited.' }), ' ', el('span', { class: 'statesub', text: 'It is waiting for a person to read and sign it.' })]
        : [el('b', { text: sum.signed + ' of ' + sum.theorems }), ' audited theorems are signed. ',
           el('span', { class: 'statesub', text: left === 1 ? '1 is waiting for a person.' : left + ' are waiting for a person.' })],
      notProved ? el('span', { class: 'bad', text: '  ' + (notProved === 1 ? '1 is not proved.' : notProved + ' are not proved.') }) : null,
      sum.axioms ? el('a', { class: 'bad', href: '#/ledger', text: '  The proofs rest on ' + plural(sum.axioms, 'axiom') + '.' }) : null));
    out.push(nextAction(st));
    out.push(dependStrip(sum));

    st.proposals.forEach(function (p) {
      out.push(el('a', { class: 'card claim', href: '#/proposal/' + encodeURIComponent(p.id) },
        el('div', { class: 'title' }, el('b', { text: 'Proposal ' + p.id + ' is waiting for your decision' }), el('small', { text: when(p.created_at) }),
          el('span', { class: 'go', text: 'Read and decide →' })),
        el('div', { class: 'says', text: 'The agent says (not verified)' }),
        el('div', { class: 'quote', text: p.message || '(no message)' })));
    });

    // The global view comes before any single theorem: where the reading
    // starts is a question about the whole project.
    var arch = archSection(P);
    if (arch) out.push.apply(out, arch);

    out.push(sectionHead(sum.theorems === 1 ? 'The audited theorem' : 'The audited theorems', el('a', { href: '#/audit', text: 'Audit more' })));
    out.push(el('div', { class: 'tcards' }, P.theorems.map(theoremCard)));
    if (S.guide) out.push(guide());

    out.push(el('h2', { text: 'Where it lives' }));
    out.push(projectMap(P));

    out.push(el('h2', { text: 'Proofs' }));
    out.push(proofsLine(sum));
    if (st.unproved.length) out.push(unprovedTable());

    if (st.theorems.length) {
      out.push(el('h2', { text: 'Small changes to the spec' }));
      out.push(el('p', { class: 'hint', text: 'Each definition is changed a little. A change nothing notices shows where the spec may say less than you meant.' }));
      out.push(mutateControl(null, false));
    }

    if (st.theorems.length) out.push.apply(out, finalCheck(st));
    return withRail(out, rail);
  }

  function unprovedTable() {
    var st = S.state;
    return [el('p', { class: 'hint', text: 'Proofs that end in Admitted or are missing. Open one to prove it by hand.' +
        (st.unproved_total > st.unproved.length ? ' Showing ' + st.unproved.length + ' of ' + st.unproved_total + '; the proof desk lists all.' : '') }),
      table(['Lemma', 'File', 'Status', ''], st.unproved.map(function (u) {
        return el('tr', null, td(el('a', { href: proveHref(u.file, u.name), text: u.name }), 'mono'),
          td(u.file + ':' + u.line, 'mono'), td(chip(PROOF_STATUS[u.status] || u.status, 'assume')),
          td(el('a', { class: 'btn small', href: proveHref(u.file, u.name), text: 'Prove' })));
      }), '')];
  }

  // ---------------------------------------------------------- environment
  //
  // What the project is being checked with: the toolchain, the project
  // file, the libraries taken on trust, the policy. It sits to the right of
  // the work, on the pages where someone reads a statement or writes a
  // proof, because all of it is part of what a signature or a Qed means:
  // the same statement under another Rocq, another library version or
  // another flag is another statement.
  //
  // It is a panel one can close, and it stays closed: most of the time it
  // says what one already knows. On the proof desk it starts with what is
  // particular to the proof at hand.

  function toggleEnv() {
    S.envOpen = !S.envOpen;
    try { localStorage.setItem('rocq-pacta-env', S.envOpen ? 'open' : 'closed'); } catch (e) { /* private mode */ }
    if (route().page === 'prove') redraw(); else render(true);
  }
  var envLoading = false;
  function loadEnv() {
    if (envLoading) return;
    envLoading = true;
    api('/api/env').then(function (e) { envLoading = false; S.env = e; drawEnv(); },
                         function (err) { envLoading = false; S.env = { error: err.message }; drawEnv(); });
  }
  function drawEnv() {
    var old = document.getElementById('env');
    if (old && old.parentNode) old.parentNode.replaceChild(envCard(old.getAttribute('data-where')), old);
  }

  function erow(k, v, title) {
    return el('div', { class: 'erow', title: title || null }, el('span', { class: 'k', text: k }), el('span', { class: 'v' }, v));
  }
  function tick(ok, yes, no) {
    return el('span', { class: ok ? 'ok' : 'no' }, (ok ? '✓ ' : '– ') + T(ok ? yes : no));
  }
  function egroup(key, title, note, body) {
    var open = S.envFolds[key] !== false;
    return el('details', { class: 'egroup', open: open, ontoggle: function (e) { S.envFolds[key] = e.target.open; } },
      el('summary', null, el('span', { class: 'et', text: title }), note ? el('span', { class: 'en', text: note }) : null),
      el('div', { class: 'ebody' }, body));
  }
  function few(list, n, each) {
    var out = list.slice(0, n).map(each);
    if (list.length > n) out.push(el('div', { class: 'emore', text: 'and ' + (list.length - n) + ' more' }));
    return out;
  }

  // What is particular to the proof on the desk.
  function envHere() {
    var p = S.prove, c = p && p.ctx;
    if (!p || !p.info) return null;
    var inside = c ? c.scope.map(function (s) { return s.kind + ' ' + s.name; }) : [];
    return egroup('here', 'This proof', null, [
      erow('file', el('span', { class: 'mono' }, p.file + ':' + p.info.line)),
      c ? erow('module', el('span', { class: 'mono', text: c.module })) : null,
      inside.length ? erow('inside', el('span', { class: 'mono', text: inside.join(' › ') })) : null,
      c && c.imports && c.imports.length
        ? el('details', { class: 'elist' }, el('summary', { text: plural(c.imports.length, 'import') + ' above it' }),
            c.imports.map(function (line) { return rocq('eimp', line); }))
        : null,
      erow('closers', el('span', { class: 'mono small', text: CLOSERS.join(' ') }), 'Tried on every new goal while "try closers" is on'),
      erow('queries', el('span', { class: 'mono small', text: 'Search Check Print About Locate Compute' }), 'Typed in the same box; they do not enter the script'),
      erow('limit', '30 s a step', 'A step that runs longer is stopped and nothing changes')
    ]);
  }

  function envCard(where) {
    var e = S.env;
    var node = el('section', { class: 'card env', id: 'env', 'data-where': where, 'aria-label': 'Environment' });
    add(node, el('div', { class: 'envhead' }, el('h4', { text: 'Environment' }),
      el('span', { class: 'spacer' }),
      el('button', { type: 'button', class: 'btn small quiet', title: 'Hide. The button at the top right brings it back.', onclick: toggleEnv }, 'Hide')));
    if (where === 'prove') add(node, envHere());
    if (!e) { loadEnv(); add(node, el('div', { class: 'muted pad', text: 'Reading…' })); return node; }
    if (e.error) { add(node, el('div', { class: 'result bad', text: e.error })); return node; }

    var t = e.toolchain, pr = e.project, pol = e.policy;
    add(node, egroup('toolchain', 'Toolchain', t.rocq ? 'Rocq ' + t.rocq : null, [
      erow('Rocq', t.rocq || 'unknown'),
      erow('OCaml', t.ocaml || 'unknown'),
      t.switch ? erow('switch', el('span', { class: 'mono', text: t.switch }), t.prefix) : null,
      t.rocq_bin ? erow('binary', el('span', { class: 'mono small clipl', text: t.rocq_bin }), t.rocq_bin) : null
    ]));

    add(node, egroup('libs', 'Libraries', 'taken on trust', e.libraries.length ? e.libraries.map(function (l) {
      return el('div', { class: 'elib' },
        el('div', { class: 'erow' }, el('span', { class: 'k mono', text: l.name }),
          el('span', { class: 'v' }, l.used ? fmt(l.used) + ' used' : el('span', { class: 'muted', text: 'none used' }))),
        l.packages.length ? el('div', { class: 'epk mono', title: l.packages.map(function (p) { return p.name + ' ' + p.version; }).join('\n') },
          l.packages.slice(0, 2).map(function (p) { return p.name + ' ' + p.version; }).join(', ') + (l.packages.length > 2 ? ', +' + (l.packages.length - 2) : '')) : null);
    }) : el('div', { class: 'muted', text: 'none' })));

    add(node, egroup('project', 'Project', plural(pr.files, 'file'), [
      erow('file', el('span', { class: 'mono', text: pr.coqproject })),
      few(pr.paths, 4, function (m) { return el('div', { class: 'eline mono', text: m.flag + ' ' + m.folder + ' ' + (m.name || '""') }); }),
      erow('flags', pr.args.length ? el('span', { class: 'mono', text: pr.args.join(' ') }) : el('span', { class: 'muted', text: 'none' }),
           'What the project file passes to rocq. The policy has to allow each one.')
    ]));

    add(node, egroup('policy', 'Policy', pol.configured ? pol.file : 'none yet', pol.configured ? [
      erow('audited', plural(pol.theorems, 'theorem')),
      erow('spec', pol.spec_modules.length ? plural(pol.spec_modules.length, 'module') : el('span', { class: 'muted', text: 'none' }), pol.spec_modules.join('\n')),
      erow('subjects', pol.subjects.length ? String(pol.subjects.length) : el('span', { class: 'muted', text: 'none' }), pol.subjects.join('\n')),
      erow('axioms', pol.allowed_axioms.length ? el('span', { class: 'bad', text: pol.allowed_axioms.length + ' allowed' }) : 'none allowed', pol.allowed_axioms.join('\n')),
      erow('plugins', pol.allowed_plugins.length ? el('span', { class: 'bad', text: pol.allowed_plugins.join(', ') }) : 'none allowed')
    ] : el('div', { class: 'muted', text: 'This project has no trust.json: nothing in it is audited.' })));

    var b = e.builds;
    if (b) add(node, egroup('builds', 'Compiled files', b.objects ? bytes(b.bytes) : 'none yet', [
      erow('kept', plural(b.objects, 'file') + ' · ' + bytes(b.bytes),
           'Compiled once and shared by the analysis, the proof desk, the gate, mutation testing and agent workspaces. Earlier versions of changed files are kept too, so that going back is quick; ones unused for 7 days are removed once the folder has grown. The folder .trust/objects can be deleted at any time; it is only a cache.'),
      b.last ? erow('last build', b.last.compiled + ' compiled, ' + b.last.reused + ' reused',
                    b.last.where + ', ' + b.last.seconds + ' s') : null,
      erow('at once', plural(b.jobs, 'file'), 'Files compiled in parallel: half the physical cores, fewer if memory is short. Change it with --jobs or $ROCQ_PACTA_JOBS.')
    ]));

    add(node, egroup('tools', 'Tools', null, [
      erow('kernel', tick(!!t.rocq, 'rocq compile', 'not found'), 'Checks every proof'),
      erow('rocqchk', tick(t.rocqchk, 'independent checker', 'not installed'), 'Run by the final check, on a clean build'),
      erow('analysis', tick(t.plugin, 'plugin built', 'built on first use'), 'Reads the kernel\'s terms and dependencies; built for this Rocq'),
      erow('dune', tick(t.dune, 'found', 'not found'), 'Builds the analysis plugin'),
      e.editor ? erow('editor', el('span', { class: 'mono small clipl', text: e.editor.split('{')[0] }), e.editor) : null
    ]));
    return node;
  }

  // ---------------------------------------------------------- final check
  //
  // The check of record, named for what it is for. The section lists its
  // four steps in plain words before anything is run, says which will fail
  // as things stand, and after a run marks each one.

  var FINAL_TIP = 'Rebuild every file from nothing, run rocqchk, then check each audited theorem\'s proof and sign-off. ' +
                  'As slow as a first build. The same check as "rocq-pacta verify".';
  var FINAL_STEPS = [
    ['build', 'Rebuild from nothing', 'Nothing compiled earlier is reused.'],
    ['rocqchk', 'Recheck with rocqchk', 'A second checker, not the compiler that wrote the files.'],
    ['proofs', 'Every proof complete', 'No Admitted; only the axioms trust.json allows.'],
    ['signoffs', 'Every theorem signed', 'And nothing it rests on changed since.']];

  function finalCheck(st) {
    var v = st.verify, out = [];
    var unsigned = st.theorems.filter(function (t) { return t.state !== 'signed'; });
    var unproved = st.theorems.filter(function (t) { return !t.proved || t.errors; });
    var rep = v.report && !v.outdated && !v.running ? v.report : null;
    var by = {};
    ((rep && rep.checks) || []).forEach(function (c) { by[c.key] = c; });
    out.push(el('h2', { text: 'Final check' }));
    out.push(el('p', { class: 'hint', text: 'Run it before the theorems are handed over. The same as "rocq-pacta verify" in CI, and as slow as a first build.' }));

    if (v.running) out.push(el('div', { class: 'banner info' }, el('span', { class: 'spin' }), ' Running: rebuilding every source file from nothing, then the checks below.'));
    else if (rep) out.push(el('div', { class: 'banner ' + (rep.ok ? 'kernel' : 'assume') },
      (rep.ok ? 'Passed' : 'Failed · ' + plural(rep.problems.length, 'problem')) + ' · ' + when(rep.generated_at)));
    else if (v.report && v.outdated) out.push(el('div', { class: 'banner info' },
      'The last final check (' + when(v.report.generated_at) + ') was run before the sources, trust.json or a sign-off changed. Run it again for a result that holds now.'));

    out.push(el('ol', { class: 'checks' }, FINAL_STEPS.map(function (s) {
      var c = by[s[0]], mark, cls;
      if (!rep || !c) { mark = '·'; cls = ''; }
      else if (c.ok === true) { mark = '✓'; cls = 'pass'; }
      else if (c.ok === false) { mark = '✗'; cls = 'fail'; }
      else { mark = '–'; cls = 'skip'; }
      var note = null;
      if (rep && c && c.ok === null) note = s[0] === 'rocqchk' && by.build && by.build.ok ? 'Skipped: rocqchk is not installed in this switch.' : 'Not reached.';
      return el('li', { class: cls },
        el('span', { class: 'mark', text: mark }),
        el('div', null, el('strong', { text: s[1] }), el('div', { class: 'hint', text: s[2] }),
          note ? el('div', { class: 'hint', text: note }) : null,
          c && c.problems.length ? el('ul', null, c.problems.map(function (p) { return el('li', null, el('span', { class: 'quote', text: p })); })) : null));
    })));

    // What will fail as things stand, and what to do about it, before an
    // hour goes into a rebuild that cannot pass.
    var ahead = [];
    // (After a run, the failed steps above already say it.)
    if (!v.running && !rep) {
      var names = function (list) {
        return [list.slice(0, 3).map(function (t, i) { return [i ? ', ' : '', el('a', { href: theoremHref(t.name), text: shortName(t.name) })]; }),
                list.length > 3 ? ' and ' + (list.length - 3) + ' more' : ''];
      };
      if (unproved.length) ahead.push(el('li', null, 'Not proved, or resting on something trust.json does not allow: ', names(unproved), '. Their pages say what is wrong.'));
      if (unsigned.length) ahead.push(el('li', null, 'No current sign-off: ', names(unsigned), '. Review and sign ' + (unsigned.length === 1 ? 'it' : 'them') + ' first.'));
      if (ahead.length) out.push(el('div', { class: 'banner assume' }, 'As things stand the final check will fail:', el('ul', null, ahead)));
    }
    if (!v.running) out.push(el('p', null, el('button', { type: 'button', class: 'btn' + (rep || ahead.length ? '' : ' primary'), onclick: startVerify, title: FINAL_TIP },
      rep || v.report ? 'Run the final check again' : 'Run the final check')));
    return out;
  }

  function startVerify() {
    api('/api/verify', {}).then(poll, function (e) { notify('The final check could not start.', e.message); });
  }

  // -------------------------------------------------------------- theorem

  // ---- names
  //
  // Printed terms name every definition in full: Foo.Foo.bar, three times a
  // line. Two things are done about it, and both are exact:
  //   - a name is a link to the definition it stands for. Which one is taken
  //     from the analysis (the names the printer itself writes), never
  //     guessed from how the name looks;
  //   - a name is shown as short as it can be while no other name on the page
  //     ends the same way. The full name is one hover away, and the kernel
  //     view shows the terms untouched.
  // Only qualified names are touched. A bare word may be a bound variable, so
  // it is left alone; and a name that, shortened, would read like a bare word
  // of the same block keeps one qualifier, as Rocq's own printer would.

  var TOKEN = /"(?:[^"]|"")*"|[\p{L}_][\p{L}\p{N}_']*(?:\.[\p{L}_][\p{L}\p{N}_']*)*/gu;

  function eachToken(text, fn) {
    TOKEN.lastIndex = 0;
    var m;
    while ((m = TOKEN.exec(text))) if (m[0].charAt(0) !== '"') fn(m[0], m.index);
  }

  function nameTable(t) {
    if (t._names) return t._names;
    var known = Object.create(null), universe = Object.create(null), ends = Object.create(null), short = Object.create(null);
    t.items.forEach(function (i) {
      (i.printed || []).forEach(function (q) { if (!known[q]) known[q] = i; universe[q] = true; });
    });
    // Qualified names nobody vouched for stay as they are, but a known name
    // must not be shortened into the tail of one of them.
    function scan(text) { if (text) eachToken(text, function (w) { if (w.indexOf('.') > 0) universe[w] = true; }); }
    scan(t.statement.pretty); scan(t.statement.explicit);
    t.items.forEach(function (i) { scan(i.pretty); scan(i.explicit); });
    Object.keys(universe).forEach(function (q) {
      var parts = q.split('.');
      for (var k = 1; k <= parts.length; k++) { var e = parts.slice(-k).join('.'); ends[e] = (ends[e] || 0) + 1; }
    });
    Object.keys(known).forEach(function (q) {
      var parts = q.split('.');
      short[q] = q;
      for (var k = 1; k < parts.length; k++) { var e = parts.slice(-k).join('.'); if (ends[e] === 1) { short[q] = e; break; } }
    });
    return (t._names = { known: known, short: short });
  }

  // ---- Rocq as Rocq is usually shown
  //
  // One pass does both jobs: it colours the words of the language and turns
  // the names of definitions into links. The colours are outside the four
  // that say where a claim comes from (blue, green, amber), with one
  // exception that agrees with them: Admitted and Axiom are red, because they
  // are assumptions.

  function words(list) {
    var set = Object.create(null);
    list.split(/\s+/).forEach(function (w) { if (w) set[w] = true; });
    return set;
  }
  var KEYWORD = words('forall exists exists2 fun fix cofix match with end as in return let if then else struct where for using at');
  var SORT = words('Prop Set Type SProp');
  var VERNAC = words('Theorem Lemma Remark Fact Corollary Proposition Property Example Definition Fixpoint CoFixpoint Function ' +
    'Inductive CoInductive Variant Record Structure Class Instance Canonical Coercion Notation Infix Abbreviation Ltac Ltac2 ' +
    'Module Section End Import Export Require From Include Open Close Scope Local Global Program Let Context Variable Variables ' +
    'Hypothesis Hypotheses Implicit Arguments Existing Hint Proof Qed Defined Opaque Transparent Set Unset Check Print Search ' +
    'SearchPattern SearchRewrite About Locate Compute Eval Show Goal Obligation Next Solve Generalizable Universe Polymorphic ' +
    'Declare Create Reserved Bind Delimit Collection Strategy Primitive Register Fail Time Timeout Succeed Scheme Combined Derive');
  // What a proof rests on without proving it.
  var ADMIT = words('Admitted Axiom Axioms Parameter Parameters Conjecture Conjectures Abort');
  var ADMIT_TACTIC = words('admit give_up');
  var TACTIC = words('intro intros apply eapply exact eexact refine rewrite erewrite setoid_rewrite rewrite_strat simpl cbn cbv lazy ' +
    'compute vm_compute native_compute unfold fold change replace pattern red hnf induction destruct case elim inversion ' +
    'inversion_clear injection discriminate contradiction contradict exfalso absurd assert enough cut pose set remember ' +
    'specialize generalize dependent revert clear clearbody rename subst symmetry transitivity etransitivity reflexivity ' +
    'assumption eassumption trivial auto eauto tauto intuition firstorder easy lia nia lra nra ring ring_simplify field ' +
    'field_simplify omega congruence constructor econstructor split esplit left right exists eexists f_equal case_eq ' +
    'functional decide instantiate exact_no_check vm_cast_no_check native_cast_no_check typeclasses eassert epose eset ' +
    'move have suff suffices wlog without loss done congr under over unlock abstract idtac fail gfail shelve unshelve ' +
    'cycle swap all par simple notypeclasses fix cofix evar unify constr_eq assert_fails assert_succeeds tryif match lazymatch ' +
    'multimatch elimtype casetype lapply inversion_sigma simplify_eq dependent_destruction destruct_with_eqn rewrite_all ' +
    'by do first last try repeat now solve progress time timeout once only exactly_once');
  // After one of these the next word is still in command position.
  var TACTICAL = words('by do first last try repeat now solve progress time timeout once only exactly_once unshelve abstract all par tryif');

  var LEX = /\(\*|"(?:[^"]|"")*"?|[\p{L}_][\p{L}\p{N}_']*(?:\.[\p{L}_][\p{L}\p{N}_']*)*|\d+/gu;
  function lex(text) {
    var out = [], m;
    LEX.lastIndex = 0;
    while ((m = LEX.exec(text))) {
      var w = m[0], at = m.index, kind = 'w';
      if (w === '(*') {           // comments nest
        var depth = 1, i = at + 2;
        while (i < text.length && depth) {
          if (text.charAt(i) === '(' && text.charAt(i + 1) === '*') { depth++; i += 2; }
          else if (text.charAt(i) === '*' && text.charAt(i + 1) === ')') { depth--; i += 2; }
          else i++;
        }
        w = text.slice(at, i); kind = 'c'; LEX.lastIndex = i;
      } else if (w.charAt(0) === '"') kind = 'q';
      else if (w.charCodeAt(0) >= 48 && w.charCodeAt(0) <= 57) kind = 'n';
      out.push({ w: w, at: at, kind: kind });
    }
    return out;
  }

  // o.t      the theorem whose page this is: qualified names become links
  // o.self   the definition this text belongs to; its own name is not a link
  // o.script a proof script: tactic names are coloured where a command starts
  //
  // A word is coloured as a command only where a command can start. A
  // constructor may well be called Open or Time, and a hypothesis `left`:
  // colouring those would say something false about the text.
  // The readable view draws the usual ASCII operators as the symbols they
  // stand for. Only a whole run of operator characters is replaced, so that
  // "<=" becomes "≤" but "<==" or "<=>" stay as written; strings, comments and
  // names are never touched. Hover shows what is written.
  var MATH_OP = { '<=': '≤', '>=': '≥', '<>': '≠', '!=': '≠', '->': '→', '<->': '↔', '/\\': '∧', '\\/': '∨' };
  var MATH_WORD = { forall: '∀', exists: '∃' };
  function mathGap(node, gap) {
    var re = /[<>=!\-\/\\~*+|&:]+/g, m, from = 0;
    while ((m = re.exec(gap))) {
      var sym = MATH_OP[m[0]];
      if (!sym) continue;
      if (m.index > from) node.appendChild(document.createTextNode(gap.slice(from, m.index)));
      node.appendChild(el('span', { class: 'tk-m', title: m[0], text: sym }));
      from = m.index + m[0].length;
    }
    if (from < gap.length) node.appendChild(document.createTextNode(gap.slice(from)));
  }
  function paint(node, text, o) {
    o = o || {};
    text = text || '';
    var math = S.math && S.mode === 'pretty' && !!o.t && !o.script;
    var put = function (gap) { if (math) mathGap(node, gap); else node.appendChild(document.createTextNode(gap)); };
    var toks = lex(text), N = o.t ? nameTable(o.t) : null, bare = Object.create(null), last = 0, prev = 0;
    var top = true;     // a sentence starts here: vernacular commands
    var cmd = true;     // a tactic can start here (scripts only)
    if (N && S.shortNames) toks.forEach(function (k) { if (k.kind === 'w' && k.w.indexOf('.') < 0) bare[k.w] = true; });
    toks.forEach(function (k) {
      var w = k.w, child = null, gap = text.slice(prev, k.at);
      if (prev === 0 ? /^\s*$/.test(gap) : /(?:\.\s|\n[ \t]*\n)\s*$/.test(gap)) top = true;
      if (o.script && (prev === 0 ? /^[\s\-+*{}]*$/.test(gap) : /[.;|\[{}][\s\-+*]*$/.test(gap))) cmd = true;
      prev = k.at + w.length;
      if (k.kind === 'c') child = el('span', { class: 'tk-c', text: w });         // changes neither
      else if (k.kind === 'n') { child = el('span', { class: 'tk-n', text: w }); top = false; }   // "do 2 rewrite"
      else if (k.kind === 'q') { child = el('span', { class: 'tk-n', text: w }); top = false; cmd = false; }
      else if (w.indexOf('.') > 0) {
        var item = N ? N.known[w] : null;
        if (item) {
          var label = w;
          if (S.shortNames) {
            label = N.short[w];
            if (label.indexOf('.') < 0 && bare[label] && item.key !== o.self) label = w.split('.').slice(-2).join('.');
          }
          var part = item.kind === 'inductive' && shortName(w) !== shortName(item.name);
          var title = part ? shortName(w) + ' · belongs to the inductive type ' + item.name : item.name + ' · ' + (KIND[item.kind] || item.kind);
          child = item.key === o.self ? el('span', { class: 'self', title: title, text: label })
            : el('a', { class: 'ref', href: theoremHref(o.t.name, item.key), title: title, text: label });
        }
        top = false; cmd = false;
      } else if (math && MATH_WORD[w]) {
        child = el('span', { class: 'tk-k tk-m', title: w, text: MATH_WORD[w] }); top = false;
      } else if (math && (w === 'in' || w === 'notin') && text.charAt(k.at - 1) === '\\') {
        // ssreflect's "x \in s": the backslash belongs to the symbol.
        if (k.at - 1 > last) put(text.slice(last, k.at - 1));
        node.appendChild(el('span', { class: 'tk-m', title: '\\' + w, text: w === 'in' ? '∈' : '∉' }));
        last = k.at + w.length; top = false; cmd = false;
        return;
      } else {
        var cls = top && ADMIT[w] ? 'tk-a' : top && VERNAC[w] ? 'tk-v' : KEYWORD[w] ? 'tk-k' : SORT[w] ? 'tk-n'
          : o.script && cmd && ADMIT_TACTIC[w] ? 'tk-a' : o.script && cmd && TACTIC[w] ? 'tk-t' : o.script && w === 'eqn' ? 'tk-k' : null;
        if (cls) child = el('span', { class: cls, text: w });
        top = top && (cls === 'tk-v' || cls === 'tk-a');        // "Local Definition", "Program Fixpoint"
        cmd = cls === 'tk-t' && !!TACTICAL[w];
      }
      if (!child) return;
      if (k.at > last) put(text.slice(last, k.at));
      node.appendChild(child);
      last = k.at + w.length;
    });
    if (last < text.length) put(text.slice(last));
    return node;
  }
  function rocq(cls, text, o) { return paint(el('pre', { class: cls }), text, o); }

  // ---- where a definition is written
  //
  // The position comes from the compiler's own record of the build. On a
  // card it opens the declaration as written, comment included, next to what
  // the kernel holds; an arrow hands the position to the reader's editor.

  function editorHref(file, line) {
    var tpl = S.state && S.state.editor;
    if (!tpl || !file) return null;
    var path = (S.state.project.path + '/' + file).split('/').map(encodeURIComponent).join('/');
    return tpl.replace('{path}', path).replace('{line}', String(line || 1));
  }
  function editorLink(file, line, label) {
    var href = editorHref(file, line), text = (label || file + ':' + line);
    return href ? el('a', { class: 'where mono', href: href, title: 'Open ' + file + ':' + line + ' in your editor', text: text + ' ↗' })
                : el('span', { class: 'where mono', text: text });
  }
  function sourceKey(w) { return 'src:' + w.file + ':' + w.line; }
  function toggleSource(w) {
    var key = sourceKey(w);
    S.opened[key] = !S.opened[key];
    render();
    if (!S.opened[key] || S.openedData[key]) return;
    api('/api/source?file=' + encodeURIComponent(w.file) + '&line=' + w.line).then(
      function (d) { S.openedData[key] = d; render(); },
      function (e) { S.openedData[key] = { error: e.message }; render(); });
  }
  function whereButton(w) {
    if (!w) return null;
    var open = !!S.opened[sourceKey(w)];
    return el('button', { type: 'button', class: 'where mono' + (open ? ' on' : ''), 'aria-expanded': open ? 'true' : 'false',
                          title: open ? 'Hide the source' : 'Show it as it is written in the file',
                          onclick: function () { toggleSource(w); } }, (open ? '▾ ' : '▸ ') + w.file + ':' + w.line);
  }
  function sourceBlock(w) {
    if (!w || !S.opened[sourceKey(w)]) return null;
    var d = S.openedData[sourceKey(w)];
    if (!d) return el('p', { class: 'muted', text: 'Reading ' + w.file + ' …' });
    if (d.error) return el('p', { class: 'result bad', text: d.error });
    var count = d.text.split('\n').length, nums = [];
    for (var k = 0; k < count; k++) nums.push(String(d.line_start + k));
    var href = editorHref(d.file, w.line);
    return el('div', { class: 'src' },
      el('div', { class: 'srchead' }, el('b', { text: 'As written' }),
        el('span', { class: 'mono muted', text: d.file + ':' + d.line_start + (d.line_end > d.line_start ? '–' + d.line_end : '') }),
        el('span', { class: 'spacer' }),
        href ? el('a', { class: 'btn small', href: href, title: href, text: 'Open in editor ↗' }) : null),
      el('div', { class: 'lines' }, el('pre', { class: 'gutter', text: nums.join('\n') }), rocq('body', d.text)),
      d.cut ? el('p', { class: 'hint', text: plural(d.cut, 'more line') + ' in the file.' }) : null);
  }

  // ---- for a reader who does not read Rocq
  //
  // Someone who knows the subject and not the language can judge whether a
  // statement says what they mean, if three things are done for them. None
  // of the three rephrases anything: a paraphrase would be a second text,
  // and it is the first one that gets signed.
  //
  //   1. The statement is taken apart into what it is about, what it
  //      assumes and what it claims. Rocq does this, from the kernel's
  //      term; the page only lays the pieces out.
  //   2. The words the statement uses are listed with what the source says
  //      about each: the author's own comment, shown as what it is, a
  //      description nothing has verified.
  //   3. The signs of the language are explained where they occur: a
  //      phrasebook, the same for every project.

  // [how to find it in a text, how it is written, what it means]
  var PHRASES = [
    [/\bforall\b/, 'forall', 'forall x, P', 'for every x, P holds'],
    [/\bexists\b/, 'exists', 'exists x, P', 'there is at least one x for which P holds'],
    [/(?<![=<])->/, '->', 'A -> B', 'if A then B. Between kinds of things: takes an A, gives a B'],
    [/<->/, '<->', 'A <-> B', 'A holds exactly when B holds'],
    [/\/\\/, '/\\', 'A /\\ B', 'A and B both hold'],
    [/\\\//, '\\/', 'A \\/ B', 'A or B, or both'],
    [/(?<![~\w)])~(?!~)/, '~', '~ A', 'A does not hold'],
    [/(?<![:<>=!])=(?![>=])/, '=', 'x = y', 'x and y are the same thing'],
    [/<>/, '<>', 'x <> y', 'x and y are different'],
    [/\bTrue\b|\bFalse\b/, 'True False', 'True, False', 'the claim that always holds; the claim that never holds'],
    [/\bfun\b/, 'fun', 'fun x => e', 'the rule that takes x and gives e'],
    [/\bmatch\b/, 'match', 'match x with | a => … | b => … end', 'look at which case x is; each line says what results in that case'],
    [/\bif\b/, 'if', 'if c then a else b', 'a when c is true, b otherwise'],
    [/\blet\b/, 'let', 'let x := a in b', 'b, where x stands for a'],
    [/\bfix\b|\bFixpoint\b/, 'fix', 'fix, Fixpoint', 'defined by calling itself on a smaller input, so it always ends'],
    [/\bInductive\b/, 'Inductive', 'Inductive T := | a | b', 'a T is exactly one of the listed cases'],
    [/\bRecord\b/, 'Record', 'Record T := { f : A; g : B }', 'a T is a bundle of the named parts f and g'],
    [/\bProp\b/, 'Prop', 'Prop', 'a claim: something that holds or does not hold'],
    [/\bbool\b|\btrue\b|\bfalse\b/, 'bool', 'bool, true, false', 'a yes or no that is computed'],
    [/\bnat\b/, 'nat', 'nat', 'a whole number: 0, 1, 2, …'],
    [/\blist\b|\bseq\b/, 'list', 'list T, seq T', 'a list of Ts, in order'],
    [/::/, '::', 'x :: l', 'the list l with x put in front'],
    [/\[\]|\bnil\b|\[::\]/, '[]', '[], nil', 'the empty list'],
    [/\boption\b|\bSome\b|\bNone\b/, 'option', 'option T, Some x, None', 'either a value x, or nothing'],
    [/\([^()]*[^()\s],\s[^()]*\)/, '(a, b)', '(a, b)', 'a and b together, as a pair'],
    [/\.\+1/, '.+1', 'n.+1', 'n plus one'],
    [/&&/, '&&', 'a && b', 'a and b, as a computed yes or no'],
    [/\|\|/, '||', 'a || b', 'a or b, as a computed yes or no'],
    [/~~/, '~~', '~~ a', 'not a, as a computed yes or no'],
    [/==/, '==', 'x == y', 'the computed test whether x and y are equal'],
    [/<=|>=|(?<![<\-(])<(?![\-=>:])|(?<![=\-<])>(?!=)/, '<=', '<=, <, >=, >', 'at most, less than, at least, greater than'],
    [/\\in\b/, '\\in', 'x \\in s', 'x is one of the elements of s']
  ];
  // The two that are everywhere and that no sign announces.
  var ALWAYS = [
    ['f a b', 'f applied to a and b. Rocq writes no brackets and no commas around what a function is given; brackets only group'],
    ['x : T', 'x is a T']
  ];

  function phrasesIn(text) {
    return PHRASES.filter(function (p) { return p[0].test(text || ''); });
  }
  function phraseRows(rows) {
    return el('dl', { class: 'phrases' }, rows.map(function (p) {
      return [el('dt', { class: 'mono', text: p[p.length - 2] }), el('dd', { text: p[p.length - 1] })];
    }));
  }
  // Under a block of Rocq, when asked for: the signs that occur in it.
  function glossFor(text, open) {
    if (!S.explain || S.mode === 'kernel') return null;
    var found = phrasesIn(text);
    if (!found.length) return null;
    return el('details', { class: 'gloss', open: !!open },
      el('summary', null, 'Rocq words used here: ', el('span', { class: 'mono', text: found.map(function (p) { return p[1]; }).join('   ') })),
      phraseRows(found));
  }

  function saidNode(text, whose) {
    return el('div', { class: 'said' },
      el('div', { class: 'says', text: (whose || 'The source says') + ' (a comment: nothing verifies it)' }),
      el('div', { class: 'quote', text: text }));
  }

  function plainParts(t) {
    var parts = S.mode === 'explicit' && t.parts_explicit ? t.parts_explicit : t.parts;
    if (!parts) return null;
    var given = [], assuming = [], where = [];
    parts.pieces.forEach(function (p) { (p.kind === 'given' ? given : p.kind === 'where' ? where : assuming).push(p); });
    var math = S.mode === 'math';
    function shown(text, tree) {
      return math && tree ? el('div', { class: 'pl-code mx-inline' }, formula(tree, t, null)) : rocq('pl-code', text, { t: t });
    }
    function named(p, sep) {
      return el('div', { class: 'pl-item' }, el('span', { class: (math && p.math ? 'mx-v' : 'mono') + ' pl-name', text: p.name }),
        el('span', { class: 'pl-sep', text: math && p.math ? (sep === ' : ' ? ' ∈ ' : ' ≔ ') : sep }), shown(p.text, p.math));
    }
    function claim(text, n, of, tree) {
      return el('div', { class: 'pl-item' }, of > 1 ? el('span', { class: 'pl-n', text: n + '.' }) : null, shown(text, tree));
    }
    function group(label, note, body) {
      return [el('div', { class: 'pl-label' }, label, note ? el('small', { text: note }) : null), el('div', { class: 'pl-body' }, body)];
    }
    var rows = [];
    if (given.length) rows.push(group('For every', given.length > 1 ? 'whatever these are' : 'whatever it is', given.map(function (p) { return named(p, ' : '); })));
    if (where.length) rows.push(group('where', null, where.map(function (p) { return named(p, ' := '); })));
    if (assuming.length) {
      rows.push(group('if', assuming.length > 1 ? 'all of these hold' : 'this holds',
        assuming.map(function (p, i) { return claim(p.text, i + 1, assuming.length, p.math); })));
    }
    rows.push(group(assuming.length ? 'then' : given.length ? 'it holds that' : 'It claims', parts.then.length > 1 ? 'all of these hold' : null,
      parts.then.map(function (c, i) { return claim(c, i + 1, parts.then.length, (parts.then_math || [])[i]); })));

    return el('section', { class: 'plain', id: 'sec:plain' },
      t.said ? saidNode(t.said, 'Above the theorem, the source says') : null,
      el('div', { class: 'pl-grid' }, rows),
      el('p', { class: 'pl-note', text: 'This is the statement itself, taken apart by Rocq into what it is about, what it assumes and what it claims. Nothing is rephrased: every line is printed from the kernel\'s term.' }));
  }
  // The words the statement is written in, with what the source says of each.
  function plainWords(t) {
    var words = (t.named || []).map(function (k) { return itemOf(t, k); }).filter(Boolean);
    words.sort(function (a, b) { return (a.row || 0) - (b.row || 0) || (a.name < b.name ? -1 : 1); });
    if (!words.length) return null;
    return el('div', { class: 'pl-words' },
      el('p', { class: 'hint', text: 'What follows each name is the comment the source has above it. Nothing verifies a comment: the definition on its card is what counts.' }),
      words.slice(0, 14).map(function (i) {
        return el('div', { class: 'pl-word' },
          el('a', { class: 'ref mono', href: theoremHref(t.name, i.key), title: i.name, text: shortName(i.name) }),
          el('span', { class: 'pl-kind', text: KIND[i.kind] || i.kind }),
          i.said ? el('span', { class: 'quote', text: i.said }) : el('span', { class: 'muted', text: 'the source says nothing above it: read the definition' }));
      }),
      words.length > 14 ? el('div', { class: 'muted', text: 'and ' + (words.length - 14) + ' more' }) : null);
  }
  function plainGloss(t) {
    var parts = t.parts;
    var all = parts.pieces.map(function (p) { return p.text; }).concat(parts.then).join('\n');
    var used = phrasesIn(all);
    return el('details', { class: 'gloss wide' },
      el('summary', null, 'How to read the Rocq on these cards'),
      el('dl', { class: 'phrases' }, ALWAYS.map(function (p) { return [el('dt', { class: 'mono', text: p[0] }), el('dd', { text: p[1] })]; })),
      used.length ? [el('div', { class: 'pl-cap small', text: 'In this statement' }), phraseRows(used)] : null,
      el('div', { class: 'pl-cap small', text: 'Elsewhere' }),
      phraseRows(PHRASES.filter(function (p) { return used.indexOf(p) < 0; })),
      el('p', { class: 'pl-note', text: 'Tick "explain Rocq" under View to get the words used under every definition.' }));
  }


  // ---- formulas
  //
  // The Formula view draws a term as mathematics: f(x, y) for application,
  // the usual symbols for the usual operations, Σ for big sums. It works
  // from the term itself as the kernel has it (implicit arguments left out,
  // coercions marked, numerals read back), not from printed text, so nothing
  // is guessed from how a notation looks. Which constant is "+" is decided
  // here, by the last two parts of its name; anything not in the table is
  // written as a function, under its own name, with a link to its card.
  var MX = {};
  function mxOps(names, op) { names.split(' ').forEach(function (n) { MX[n] = op; }); }
  mxOps('Logic.and Datatypes.andb', { inf: '∧', p: 4, a: 'r' });
  mxOps('Logic.or Datatypes.orb', { inf: '∨', p: 3, a: 'r' });
  mxOps('Logic.iff', { inf: '⇔', p: 1 });
  mxOps('Datatypes.implb', { inf: '⇒', p: 2, a: 'r' });
  mxOps('Logic.not Datatypes.negb ssrbool.negb', { pre: '¬', p: 6 });
  mxOps('Logic.eq eqtype.eq_op ssrnat.eqn Nat.eqb', { inf: '=', p: 7 });
  mxOps('Peano.le ssrnat.leq Order.le Z.le N.le Nat.leb', { inf: '≤', p: 7, leq: true });
  mxOps('Peano.lt ssrnat.ltn Order.lt Z.lt N.lt Nat.ltb', { inf: '<', p: 7 });
  mxOps('Peano.ge Z.ge', { inf: '≥', p: 7 });
  mxOps('Peano.gt Z.gt', { inf: '>', p: 7 });
  mxOps('div.dvdn', { inf: '∣', p: 7 });
  mxOps('Nat.add ssrnat.addn GRing.add Z.add N.add', { inf: '+', p: 10, a: 'l' });
  mxOps('Nat.sub ssrnat.subn Z.sub N.sub', { inf: '−', p: 10, a: 'l' });
  mxOps('Nat.mul ssrnat.muln GRing.mul Z.mul N.mul', { inf: '·', p: 11, a: 'l' });
  mxOps('Nat.div div.divn Z.div N.div', { inf: '/', p: 11, a: 'l' });
  mxOps('Nat.modulo div.modn Z.modulo N.modulo', { inf: 'mod', p: 11, a: 'l', word: true });
  mxOps('Nat.pow ssrnat.expn GRing.exp Z.pow N.pow', { pow: true, p: 13 });
  mxOps('GRing.opp Z.opp', { pre: '−', p: 12 });
  mxOps('GRing.inv', { post: '⁻¹', p: 14 });
  mxOps('Nat.max ssrnat.maxn Z.max N.max', { fn: 'max' });
  mxOps('Nat.min ssrnat.minn Z.min N.min', { fn: 'min' });
  mxOps('seq.size fintype.card', { abs: true });
  mxOps('ssrbool.in_mem', { mem: true, p: 7 });
  mxOps('ssrbool.is_true', { hide: true });
  mxOps('Logic.ex', { ex: true });
  mxOps('BigOp.bigop bigop.bigop bigop.body', { big: true });
  mxOps('Logic.True', { sym: '⊤' });
  mxOps('Logic.False', { sym: '⊥' });
  var MX_BIG = { '+': 'Σ', '·': 'Π', max: 'max', min: 'min', '∧': '⋀', '∨': '⋁' };

  function mxKey(name) { var p = (name || '').split('.'); return p.slice(-2).join('.'); }
  function mxOp(node) { return node && node[0] === 'c' ? MX[mxKey(node[1])] || null : null; }
  function mxHead(node) { return node && node[0] === 'a' ? node[1] : node; }
  function mxArgs(node) { return node && node[0] === 'a' ? node[2] : []; }

  function formula(tree, t, self) {
    var keys = null, WIDE = 56;
    if (t) {
      keys = t._mxkeys;
      if (!keys) { keys = Object.create(null); t.items.forEach(function (i) { keys[i.key] = i; }); t._mxkeys = keys; }
    }
    function span(cls, text, title) { return el('span', { class: cls, text: text, title: title || null }); }
    // Spaces around an operator are where a long line may break.
    function op(text, word) { return span('mx-op' + (word ? ' mx-word' : ''), ' ' + text + ' '); }
    // n: the node; p: how tightly it binds; open: a binder that runs to the
    // end, which needs no parentheses where nothing follows it.
    function R(nodes, p, open) { return { n: el('span', { class: 'mx-g' }, nodes), p: p, open: !!open }; }
    function width(r) { return r.n.textContent.length; }
    function wrap(r, need, last) {
      if (r.p >= need || (last && r.open)) return r.n;
      return el('span', { class: 'mx-g' }, span('mx-paren', '('), r.n, span('mx-paren', ')'));
    }
    function rows(list, p, open) {
      return { n: el('span', { class: 'mx-rows' }, list.map(function (r) { return el('span', { class: 'mx-row' + (r.indent ? ' mx-in' : '') }, r.n); })), p: p, open: !!open };
    }
    function global(node) {
      var name = node[1], key = node[2], item = keys && keys[key];
      var label = shortName(name);
      if (item && key !== self) return el('a', { class: 'mx-c ref', href: theoremHref(t.name, key), title: name, text: label });
      return span('mx-c' + (key === self ? ' self' : ''), label, name);
    }
    function apply(headNode, args) {
      if (!args.length) return R([headNode], 16);
      var out = [headNode, span('mx-paren', '(')];
      args.forEach(function (a, i) { if (i) out.push(span('mx-sep', ', ')); out.push(go(a, i === args.length - 1).n); });
      out.push(span('mx-paren', ')'));
      return { n: el('span', { class: 'mx-g mx-app' }, out), p: 15 };
    }
    function binderList(bs, word) {
      // Neighbours of the same type are written together: ∀ x, y ∈ T.
      var out = [span('mx-q', word + ' ')], i = 0;
      while (i < bs.length) {
        var j = i, ty = JSON.stringify(bs[i][1]);
        while (j + 1 < bs.length && JSON.stringify(bs[j + 1][1]) === ty) j++;
        if (i) out.push(span('mx-sep', ', '));
        for (var k = i; k <= j; k++) { if (k > i) out.push(span('mx-sep', ', ')); out.push(span('mx-v', bs[k][0])); }
        out.push(op('∈'), go(bs[i][1], false).n);
        i = j + 1;
      }
      return out;
    }
    function quantified(bs, word, body) {
      var b = go(body, true), head = binderList(bs, word);
      if (width(b) + 12 <= WIDE) return R(head.concat([span('mx-sep', ', '), b.n]), 0, true);
      return rows([{ n: el('span', null, head.concat([span('mx-sep', ',')])) }, { n: b.n, indent: true }], 0, true);
    }
    // a ⇒ b ⇒ c and a ∧ b ∧ c: one row each when they do not fit on one line.
    function chain(parts, sym, p, last) {
      var rs = parts.map(function (x, i) { return go(x, last && i === parts.length - 1); });
      var flat = [];
      rs.forEach(function (r, i) { if (i) flat.push(op(sym)); flat.push(wrap(r, p + 1, last && i === rs.length - 1)); });
      var one = R(flat, p, rs[rs.length - 1].open);
      if (width(one) <= WIDE) return one;
      return rows(rs.map(function (r, i) {
        return { n: el('span', null, i ? span('mx-op mx-lead', sym + ' ') : null, wrap(r, p + 1, last && i === rs.length - 1)) };
      }), p, rs[rs.length - 1].open);
    }
    function big(args) {
      // \big[op/idx]_(i <- r | P i) F i, as the kernel has it.
      if (args.length < 3) return null;
      var range = args[args.length - 2], body = args[args.length - 1];
      if (!body || body[0] !== 'fun' || body[1].length !== 1) return null;
      var bb = mxArgs(body[2]);
      if (bb.length < 3) return null;
      var opNode = mxHead(bb[bb.length - 3]), P = bb[bb.length - 2], F = bb[bb.length - 1];
      var o = mxOp(opNode), sym = o && (MX_BIG[o.inf] || MX_BIG[o.fn]);
      if (!sym) return null;
      var i = body[1][0][0], under;
      var rangeOp = mxHead(range);
      if (rangeOp && rangeOp[0] === 'c' && shortName(rangeOp[1]) === 'index_iota' && mxArgs(range).length === 2) {
        under = [go(mxArgs(range)[0]).n, span('mx-op', '≤'), span('mx-v', i), span('mx-op', '<'), go(mxArgs(range)[1]).n];
      } else {
        under = [span('mx-v', i), span('mx-op', '∈'), go(range).n];
      }
      var limits = [el('span', { class: 'mx-under' }, under)];
      if (!(P[0] === 'c' && shortName(P[1]) === 'true')) limits.push(el('span', { class: 'mx-under' }, go(P).n));
      var bigSym = el('span', { class: 'mx-big' }, span('mx-bigop' + (sym.length > 1 ? ' mx-word' : ''), sym), limits);
      var r = R([bigSym, wrap(go(F), 11)], 10);
      r.n.classList.add('mx-app');      // the Σ and what it sums stay together
      return r;
    }
    function go(node, last) {
      if (!node) return R([span('mx-raw', '?')], 16);
      switch (node[0]) {
        case 'v': return R([span('mx-v', node[1])], 16);
        case 'n': return R([span('mx-n', node[1])], 16);
        case 'sort': return R([span('mx-c', node[1])], 16);
        case 'raw': return R([span('mx-raw', node[1])], 0);
        case 'succ': return R([wrap(go(node[1]), 10), op('+'), span('mx-n', '1')], 10);
        case 'c': {
          var o0 = mxOp(node);
          if (o0 && o0.sym) return R([span('mx-c', o0.sym, node[1])], 16);
          return R([global(node)], 16);
        }
        case 'all': return quantified(node[1], '∀', node[2]);
        case 'fun': {
          var names = node[1].map(function (b) { return b[0]; });
          return R([span('mx-v', names.length > 1 ? '(' + names.join(', ') + ')' : names[0]), op('↦'), go(node[2], last).n], 0, true);
        }
        case 'let': return R([span('mx-q', 'let '), span('mx-v', node[1]), op('='), go(node[2]).n, span('mx-q', ' in '), go(node[3], last).n], 0, true);
        case 'imp': case 'arrow': {
          var parts = [], x = node;
          while (x[0] === node[0]) { parts.push(x[1]); x = x[2]; }
          parts.push(x);
          if (node[0] === 'arrow') {
            var flat = [];
            parts.forEach(function (q, i) { if (i) flat.push(op('→')); flat.push(wrap(go(q, i === parts.length - 1), 3, i === parts.length - 1)); });
            return R(flat, 2);
          }
          return chain(parts, '⇒', 2, last);
        }
        case 'a': return app(node, last);
      }
      return R([span('mx-raw', JSON.stringify(node))], 16);
    }
    function app(node, last) {
      var head = node[1], args = node[2], o = mxOp(head);
      if (head[0] === 'c' && head[3] && args.length) return go(args[args.length - 1], last);   // a coercion
      if (o) {
        if (o.hide && args.length) return go(args[args.length - 1], last);
        if ((o.inf === '∧' || o.inf === '∨') && args.length === 2) {
          var conj = [], y = node;
          while (y[0] === 'a' && mxOp(y[1]) === o && y[2].length === 2) { conj.push(y[2][0]); y = y[2][1]; }
          conj.push(y);
          return chain(conj, o.inf, o.p, last);
        }
        if (o.inf && args.length === 2) {
          var a = args[0], b = args[1], sym = o.inf;
          if (o.leq && a[0] === 'succ') { a = a[1]; sym = '<'; }      // m.+1 <= n is m < n
          else if (o.leq && a[0] === 'n' && a[1] === '1') { a = ['n', '0']; sym = '<'; }   // 0 < n is how 1 <= n is written
          var l = o.a === 'l' ? o.p : o.p + 1, r = o.a === 'r' ? o.p : o.p + 1;
          return R([wrap(go(a), l), op(sym, o.word), wrap(go(b, last), r, last)], o.p);
        }
        if (o.pre && args.length === 1) {
          var inner = args[0], io = mxOp(mxHead(inner));
          if (o.pre === '¬' && io && mxArgs(inner).length === 2 && (io.inf === '=' || io.mem)) {
            var ia = mxArgs(inner);
            if (io.mem) return R([wrap(go(ia[0]), 8), op('∉'), wrap(go(memOf(ia[1])), 8)], 7);
            return R([wrap(go(ia[0]), 8), op('≠'), wrap(go(ia[1]), 8)], 7);
          }
          return R([span('mx-op', o.pre), wrap(go(inner, last), o.p, last)], o.p);
        }
        if (o.post && args.length === 1) return R([wrap(go(args[0]), o.p), span('mx-op', o.post)], o.p);
        if (o.pow && args.length === 2) return R([wrap(go(args[0]), 14), el('sup', { class: 'mx-sup' }, go(args[1]).n)], 13);
        if (o.fn) return apply(span('mx-c', o.fn, head[1]), args);
        if (o.abs && args.length >= 1) return R([span('mx-paren', '|'), go(memOf(args[args.length - 1])).n, span('mx-paren', '|')], 16);
        if (o.mem && args.length === 2) return R([wrap(go(args[0]), 8), op('∈'), wrap(go(memOf(args[1])), 8)], 7);
        if (o.ex && args.length === 1 && args[0][0] === 'fun') {
          var f = args[0], bs = f[1].slice(), body = f[2];
          // ∃ x, ∃ y, P is written ∃ x, y, P
          while (body[0] === 'a' && mxOp(body[1]) && mxOp(body[1]).ex && body[2].length === 1 && body[2][0][0] === 'fun') {
            bs = bs.concat(body[2][0][1]); body = body[2][0][2];
          }
          return quantified(bs, '∃', body);
        }
        if (o.big) { var b2 = big(args); if (b2) return b2; }
      }
      if (head[0] === 'a') return app(['a', head[1], head[2].concat(args)], last);   // (f x) y
      var h = head[0] === 'c' ? global(head) : head[0] === 'v' ? span('mx-v', head[1]) : wrap(go(head), 16);
      return apply(h, args);
    }
    // `mem s` is how a collection is seen as a predicate: the collection is what is meant.
    function memOf(node) {
      var hd = mxHead(node);
      if (hd && hd[0] === 'c' && shortName(hd[1]) === 'mem' && mxArgs(node).length) return mxArgs(node)[mxArgs(node).length - 1];
      return node;
    }
    return go(tree, true).n;
  }
  // A definition as a formula: what it is, and what it stands for.
  function formulaBlock(math, t, self, name) {
    var box = el('div', { class: 'mx-block' });
    var nameNode = el('span', { class: 'mx-c self', text: shortName(name), title: name });
    box.appendChild(el('div', { class: 'mx-line' }, nameNode.cloneNode(true), el('span', { class: 'mx-op', text: ' : ' }), formula(math.type, t, self)));
    if (math.body) {
      var body = math.body, head = [nameNode];
      if (body[0] === 'fun') {
        // The parameters a use of it writes: implicit ones are left out, as they are where it is used.
        var shownParams = body[1].filter(function (b, i) { return !(math.implicit || [])[i]; });
        if (shownParams.length) {
          head.push(el('span', { class: 'mx-paren', text: '(' }),
            shownParams.map(function (b, i) { return [i ? el('span', { class: 'mx-sep', text: ', ' }) : null, el('span', { class: 'mx-v', text: b[0] })]; }),
            el('span', { class: 'mx-paren', text: ')' }));
        }
        body = body[2];
      }
      box.appendChild(el('div', { class: 'mx-line' }, head, el('span', { class: 'mx-op', text: ' ≔ ' }), formula(body, t, self)));
    }
    return box;
  }

  function code(texts, t, self) {
    if (S.mode === 'math' && texts.math && texts.math.type) {
      var item = t && self ? t.items.filter(function (i) { return i.key === self; })[0] : null;
      return formulaBlock(texts.math, t, self, item ? item.name : (texts.name || ''));
    }
    var text = S.mode === 'kernel' ? texts.kernel : S.mode === 'explicit' ? (texts.explicit || texts.pretty) : texts.pretty;
    // A definition with no formula (an inductive type, a match) is printed as Rocq prints it.
    text = (text || '').replace(/\s+$/, '');
    var pre = el('pre', { class: 'code' + (S.mode === 'kernel' ? ' kernel' : '') });
    if (S.mode === 'kernel') pre.textContent = text; else paint(pre, text, { t: t || null, self: self || null });
    var gloss = glossFor(text, false);
    return gloss ? [pre, gloss] : pre;
  }
  // `plain`: the lines are not Rocq (a policy file, a file list).
  function diffBlock(lines, plain) {
    var pre = el('pre', { class: 'code diff' });
    lines = lines.slice();
    while (lines.length && !lines[lines.length - 1].trim()) lines.pop();
    lines.forEach(function (line) {
      var c = line.charAt(0), hunk = line.slice(0, 2) === '@@';
      var row = el('span', { class: c === '+' ? 'add' : c === '-' ? 'del' : hunk ? 'hunk' : null });
      if (plain || hunk || !line) row.textContent = line || ' ';
      else { row.appendChild(document.createTextNode(c)); paint(row, line.slice(1)); }
      pre.appendChild(row);
    });
    return pre;
  }
  function modeSwitch() {
    function b(mode, label, title) {
      return el('button', { type: 'button', class: S.mode === mode ? 'on' : null, 'aria-pressed': S.mode === mode ? 'true' : 'false',
                            title: title, onclick: function () { S.mode = mode; render(); } }, label);
    }
    return [el('label', { class: 'check inline', title: 'Under every block of Rocq, list the words and signs used in it and what they mean' },
        el('input', { type: 'checkbox', checked: S.explain, disabled: S.mode === 'kernel', onchange: function (e) {
          S.explain = e.target.checked;
          try { localStorage.setItem('rocq-pacta-explain', S.explain ? '1' : '0'); } catch (x) { /* private mode */ }
          render(true);
        } }), 'explain Rocq'),
      el('label', { class: 'check inline', title: 'Show each name as short as it can be while no other name on this page ends the same way. Hover a name for the full one.' },
        el('input', { type: 'checkbox', checked: S.shortNames, disabled: S.mode === 'kernel', onchange: function (e) {
          S.shortNames = e.target.checked;
          try { localStorage.setItem('rocq-pacta-full-names', S.shortNames ? '0' : '1'); } catch (x) { /* private mode */ }
          render(true);
        } }), 'short names'),
      el('label', { class: 'check inline', title: 'In the readable view, draw <= -> /\\ \\/ forall exists \\in as ≤ → ∧ ∨ ∀ ∃ ∈. Hover a symbol for what is written.' },
        el('input', { type: 'checkbox', checked: S.math, disabled: S.mode !== 'pretty', onchange: function (e) {
          S.math = e.target.checked;
          try { localStorage.setItem('rocq-pacta-math', S.math ? '1' : '0'); } catch (x) { /* private mode */ }
          render(true);
        } }), 'math symbols'),
      el('span', { class: 'seg' },
        b('math', 'Formula', 'Drawn as mathematics: f(x, y), Σ, ≤, ∈. Implicit arguments and coercions left out, as a mathematician would write it'),
        b('pretty', 'Readable', 'With the notations the theorem\'s own file uses: F <= R, A + 1'),
        b('explicit', 'Expanded', 'Every notation, implicit argument and coercion spelled out: is_true (leq F R)'),
        b('kernel', 'Kernel term', 'The canonical form that is hashed: a sign-off covers exactly these characters'))];
  }

  // ---- reading marks
  //
  // "I have read this." A mark is tied to the kernel form that was read, so
  // it lapses when the definition changes and holds for every theorem that
  // rests on the same definition. What is read folds to one line: what is
  // left to read is what is still open on the page.

  function markable(i) { return (i.role === 'spec' || i.role === 'outside_spec' || i.role === 'subject') && !!i.content; }
  function isRead(i) { return !!(i.read && i.read.state === 'read'); }
  function isChanged(i) { return !!(i.read && i.read.state === 'changed'); }
  function readShort(r) { return r.read + '/' + r.of + ' read'; }
  function readLong(r) { return r.read + ' of ' + plural(r.of, 'definition') + ' read' + (r.changed ? ', ' + r.changed + ' changed since' : ''); }

  // `then`: what to do once the marks are stored.
  function setMarks(t, items, read, then) {
    if (S.busy.read || !items.length) return;
    S.busy.read = true;
    var ok = false;
    api('/api/read', { items: items.map(function (i) { return { key: i.key, content: i.content }; }), read: read }).then(function (r) {
      items.forEach(function (i) { if (i.key in r.marks) i.read = r.marks[i.key]; });
      if (r.theorems[t.name]) t.reading = r.theorems[t.name];
      S.state.read_stamp = r.read_stamp;
      S.state.theorems.forEach(function (x) { if (r.theorems[x.name]) x.reading = r.theorems[x.name]; });
      S.result.read = r.refused.length ? { ok: false, text: plural(r.refused.length, 'definition') + ' changed after this page was loaded and ' + (r.refused.length === 1 ? 'was' : 'were') + ' not marked. Reload the page.' } : null;
      ok = !r.refused.length;
    }, function (e) { S.result.read = { ok: false, text: e.message }; }).then(function () {
      S.busy.read = false;
      if (ok && then) then(); else render(true);
    });
  }
  // Marks made in another window of the desk.
  function syncMarks(t) {
    api('/api/reading?name=' + encodeURIComponent(t.name)).then(function (d) {
      if (S.detail !== t) return;
      t.items.forEach(function (i) { if (i.key in d.marks) i.read = d.marks[i.key]; });
      t.reading = d.reading;
      render();
    }, function () { /* the next poll tries again */ });
  }
  // What there is to read, in the order of the cards: as the server sent
  // them, by row of the architecture, then by module, then as written in
  // the file.
  function deckDefs(t) {
    if (!t._defs) {
      t._defs = [];
      ['subject', 'spec', 'outside_spec'].forEach(function (role) {
        t._defs = t._defs.concat(t.items.filter(function (i) { return i.role === role; }));
      });
    }
    return t._defs;
  }
  function readingOrder(t) { return deckDefs(t).filter(markable); }


  // ---- evidence: examples, probes, unnoticed alternatives
  function exampleRow(t, e) {
    return el('div', { class: 'ex' + (e.negative ? ' neg' : '') },
      el('span', { class: 'tag', title: e.negative ? 'An example of what is rejected' : 'An example of what holds', text: e.negative ? 'not' : 'e.g.' }),
      el('div', null, el('span', { class: 'mono name', text: e.short }), ' ', e.file ? editorLink(e.file, e.line) : null,
        rocq('code', e.statement || '', { t: t })));
  }
  function alternativeRow(m) {
    return el('div', { class: 'alt' },
      el('div', { class: 'what' }, el('b', { text: 'Unnoticed alternative' }),
        el('small', { text: m.operator }), editorLink(m.file, m.line)),
      diffBlock(['-' + m.before, '+' + m.after]));
  }
  function survivorsOf(t, key) {
    var m = t.evidence && t.evidence.mutants;
    return m ? m.survived.filter(function (r) { return r.key === key; }) : [];
  }
  function itemEvidence(t, i) {
    var ev = t.evidence;
    if (!ev || !ev.available) return null;
    var list = ev.by_item[i.key] || [], alts = survivorsOf(t, i.key);
    if (!list.length && !alts.length) return null;
    function row(e) { return exampleRow(t, e); }
    var shown = list.slice(0, 3).map(row);
    if (list.length > 3) shown.push(fold('ex|' + t.name + '|' + i.key, plural(list.length - 3, 'more example'), function () { return list.slice(3).map(row); }));
    return el('div', { class: 'evi' }, shown, alts.map(alternativeRow));
  }
  function evidenceCard(t) {
    var ev = t.evidence;
    if (!ev) return null;
    var rows = el('dl', { class: 'kv' });
    function row(label, value) { add(rows, [el('dt', { text: label }), el('dd', null, value)]); }
    if (!ev.available) {
      row('Evidence', el('span', { class: 'muted', text: 'Not collected' + (ev.error ? ': ' + ev.error : '.') }));
      return el('div', { class: 'card' }, rows);
    }
    var probe = ev.probe;
    row('Premises', probe.vacuous ? chip('contradict each other', 'assume')
      : !ev.conditional ? el('span', { class: 'muted', text: 'none' })
      : ev.witnessed ? 'shown to hold by an example' : plural(ev.premises, 'premise') + ' · no contradiction found, no example either');
    row('Statement', probe.trivial ? chip('provable by trivial automation', 'claim') : 'not provable by trivial automation');
    if (ev.uses.length) row('Applied in', fold('uses|' + t.name, plural(ev.uses.length, 'example'), function () { return ev.uses.map(function (e) { return exampleRow(t, e); }); }));
    var cov = ev.coverage;
    row('Examples', cov.of === 0 ? el('span', { class: 'muted', text: 'nothing to read besides the statement' })
      : cov.with === cov.of ? 'every definition to read has one (' + cov.of + ')'
      : fold('cov|' + t.name, cov.with + ' of ' + plural(cov.of, 'definition') + ' to read ' + (cov.with === 1 ? 'has' : 'have') + ' one',
          function () { return el('p', { class: 'hint mono', text: 'Without: ' + cov.without.map(shortName).join(', ') + (cov.of - cov.with > cov.without.length ? ', …' : '') }); }));
    var m = ev.mutants;
    if (!m || !m.tried) row('Alternatives', [el('span', { class: 'muted', text: 'not tried yet: each definition is changed slightly, to see whether any proof or example notices' }),
      mutateControl(t.name, false)]);
    else row('Alternatives', [plural(m.tried, 'small change') + ' tried · ' + m.noticed + ' noticed (' + m.by_example + ' by an example) · ',
      m.survived.length ? chip(m.survived.length + ' unnoticed', 'claim') : 'none unnoticed',
      m.stale ? el('span', { class: 'muted', text: ' · run before the sources last changed' }) : null,
      m.survived.length ? fold('alts|' + t.name, 'Show', function () { return m.survived.map(alternativeRow); }) : null,
      mutateControl(t.name, true)]);
    if (ev.ignored.length) row('Not counted', ev.ignored.slice(0, 4).map(function (e) { return el('div', { class: 'muted', text: e.short + ': ' + e.problem }); }));
    if (ev.lost && ev.lost.length) row('Since sign-off', el('span', { class: 'warnline', text: ev.lost.join('; ') }));
    return el('div', { class: 'card' }, rows,
      ev.notes.map(function (n) { return el('div', { class: 'note ' + n.level, text: n.text }); }));
  }

  // ---- mutation testing from the page
  //
  // A person starts it: on a real project one change can mean rebuilding
  // dozens of files, so it must not take the machine without being asked.
  // It runs in the background, one run at a time; Stop lets the changes
  // already being built finish and keeps them.

  function mutateControl(theorem, again) {
    var m = S.state.mutate || { status: 'idle' }, mine = m.theorem === theorem || m.theorem === null;
    var box = el('div', { class: 'mutrun' });
    if (m.status === 'running' || m.status === 'stopping') {
      if (!mine && theorem !== null) return el('div', { class: 'mutrun muted', text: 'A run for ' + (m.theorem ? shortName(m.theorem) : 'every audited theorem') + ' is going on.' });
      add(box, [el('span', { class: 'spin' }),
        ' ' + (m.status === 'stopping' ? 'Stopping after the changes being built… ' : 'Trying small changes') +
          (m.of ? ': ' + m.done + ' of ' + m.of + ' done' : ': preparing') +
          (m.last ? ' · last: ' + shortName(m.last.name) + ' ' + m.last.outcome : ''),
        m.status === 'running' ? el('button', { type: 'button', class: 'btn small', onclick: function () { api('/api/mutate/stop', {}).then(poll); } }, 'Stop') : null]);
      return box;
    }
    if (mine && (m.status === 'done' || m.status === 'stopped') && m.summary) {
      add(box, el('div', { class: 'muted', text: (m.status === 'stopped' ? 'Stopped. ' : 'Done. ') + plural(m.summary.ran, 'change') + ' tried now; ' +
        (m.summary.pending ? m.summary.pending + ' not tried yet.' : 'all have been tried.') }));
    }
    if (mine && m.status === 'error') add(box, el('div', { class: 'warnline', text: 'The run failed: ' + m.error }));
    // Nothing left to try until the sources change: no button that would do nothing.
    if (mine && m.summary && m.summary.pending === 0 && m.status !== 'error') return box;
    add(box, el('button', { type: 'button', class: 'btn go' + (theorem ? ' small' : ''), title: 'Each change rebuilds the changed file and everything that depends on it, in the background.',
      onclick: function () { api('/api/mutate', { theorem: theorem, max: 40 }).then(poll, function (e) { notify('The changes could not be tried.', e.message); }); } },
      again ? 'Try the next 40' : 'Try 40 changes'));
    return box;
  }

  // A fold that survives re-rendering. Its content is built only when open:
  // a real statement rests on hundreds of definitions, and a page that lays
  // all of them out is neither fast nor readable.
  function fold(key, summary, build, startOpen) {
    var open = key in S.groups ? S.groups[key] : !!startOpen;
    return el('details', { class: 'fold', id: 'fold:' + key, open: open ? true : null,
                           ontoggle: function (e) { if (e.target.open !== open) { S.groups[key] = e.target.open; render(); } } },
      el('summary', null, summary), open ? build() : null);
  }
  var GROUP_AT = 12;      // a list longer than this is shown folded
  function linesOf(i) { return ((i.pretty || '').replace(/\s+$/, '').split('\n')).length; }
  function semanticDiff(d) {
    var out = [];
    function block(lines, fallback) {
      if (lines && lines.length) return diffBlock(lines);
      if (fallback && fallback.length) return [el('p', { class: 'hint', text: 'Prints the same; the difference is below notation level. With notations expanded:' }), diffBlock(fallback)];
      return el('p', { class: 'hint', text: 'No visible difference in the text: the classification or a kernel flag changed.' });
    }
    if (d.statement) out.push(el('div', { class: 'card warn' }, el('div', { class: 'title' }, el('b', { text: 'Statement changed' })), block(d.statement.diff, d.statement.diff_explicit)));
    d.changed.forEach(function (e) {
      out.push(el('div', { class: 'card warn' },
        el('div', { class: 'title' }, el('b', { text: 'Changed' }), el('span', { class: 'mono', text: e.name }),
          e.old_role && e.old_role !== e.role ? el('small', { text: 'was ' + (ROLE[e.old_role] || e.old_role) + ', now ' + (ROLE[e.role] || e.role) }) : null),
        block(e.diff, e.diff_explicit)));
    });
    d.added.forEach(function (e) {
      out.push(el('div', { class: 'card warn' },
        el('div', { class: 'title' }, el('b', { text: 'Added' }), el('span', { class: 'mono', text: e.name }), el('small', { text: ROLE[e.role] || e.role })),
        e.role !== 'trusted' && e.text ? rocq('code', e.text.replace(/\s+$/, '')) : null));
    });
    d.removed.forEach(function (e) {
      out.push(el('div', { class: 'card' }, el('div', { class: 'title' }, el('b', { text: 'Removed' }), el('span', { class: 'mono', text: e.name }))));
    });
    d.assumptions_added.forEach(function (a) {
      out.push(el('div', { class: 'card assume' }, el('div', { class: 'title' }, el('b', { text: 'New assumption' }), el('span', { class: 'mono', text: a }))));
    });
    d.assumptions_removed.forEach(function (a) {
      out.push(el('div', { class: 'card' }, el('div', { class: 'title' }, el('b', { text: 'No longer assumed' }), el('span', { class: 'mono', text: a }))));
    });
    return out;
  }

  // ---- finding one's way
  //
  // A statement can rest on hundreds of definitions. Each is a card with an
  // address of its own; the find box and a click on any name in the text go
  // to that card, and Back returns to the one that was being read.

  function itemOf(t, key) {
    for (var k = 0; k < t.items.length; k++) if (t.items[k].key === key) return t.items[k];
    return null;
  }
  // A definition of a trusted library is fetched when someone asks to see it.
  function trustedData(key) {
    if (S.openedData[key]) return S.openedData[key];
    if (!S.opened[key]) {
      S.opened[key] = true;
      api('/api/item?key=' + encodeURIComponent(key)).then(function (d) { S.openedData[key] = d; render(); },
        function (e) { S.openedData[key] = { failed: e.message }; render(); });
    }
    return null;
  }
  function goTo(t, key) {
    var box = document.getElementById('find-def');
    S.find.q = '';
    if (box) { box.value = ''; box.blur(); }
    deckGo(theoremHref(t.name, key), true);
  }

  function findMatches(t, q) {
    q = q.trim().toLowerCase();
    var out = [];
    if (!q) return out;
    t.items.forEach(function (i) {
      var name = i.name.toLowerCase(), short = shortName(name), rank = -1, via = null;
      if (short === q) rank = 0; else if (short.indexOf(q) === 0) rank = 1; else if (short.indexOf(q) > 0) rank = 2;
      else {
        // A constructor is found through its type.
        (i.printed || []).forEach(function (pr) {
          var last = shortName(pr);
          if (rank < 0 && last.toLowerCase() !== short && last.toLowerCase().indexOf(q) >= 0) { rank = 3; via = last; }
        });
        if (rank < 0 && name.indexOf(q) >= 0) rank = 4;
      }
      if (rank >= 0) out.push({ i: i, rank: rank, via: via });
    });
    out.sort(function (a, b) { return a.rank - b.rank || (a.i.name < b.i.name ? -1 : a.i.name > b.i.name ? 1 : 0); });
    return out;
  }
  var FIND_CAP = 12;
  // Typing redraws the list of matches only, so the caret stays put.
  function drawFind() {
    var pop = document.getElementById('find-results'), box = document.getElementById('find-def'), t = S.detail;
    if (!pop || !t || !t.items) return;
    while (pop.firstChild) pop.removeChild(pop.firstChild);
    if (document.activeElement !== box || !S.find.q.trim()) return;
    var all = findMatches(t, S.find.q), shown = all.slice(0, FIND_CAP);
    S.find.sel = Math.max(0, Math.min(S.find.sel, shown.length - 1));
    if (!shown.length) { pop.appendChild(el('div', { class: 'none', text: 'Nothing this statement rests on has that in its name.' })); return; }
    shown.forEach(function (m, k) {
      pop.appendChild(el('div', { class: 'hit' + (k === S.find.sel ? ' on' : ''),
                                  onmousedown: function (e) { e.preventDefault(); goTo(t, m.i.key); } },
        el('span', { class: 'mono', text: m.via || shortName(m.i.name) }),
        el('small', { text: (m.via ? 'of ' + shortName(m.i.name) + ' · ' : '') + pathOf(m.i.name) }),
        el('span', { class: 'spacer' }), el('small', { text: ROLE[m.i.role] || m.i.role })));
    });
    if (all.length > shown.length) pop.appendChild(el('div', { class: 'none', text: (all.length - shown.length) + ' more. Keep typing.' }));
  }
  function findKey(e) {
    var t = S.detail;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      S.find.sel = Math.max(0, S.find.sel + (e.key === 'ArrowDown' ? 1 : -1));
      drawFind();
    } else if (e.key === 'Enter') {
      e.preventDefault();
      var m = findMatches(t, S.find.q)[S.find.sel];
      if (m) goTo(t, m.i.key);
    } else if (e.key === 'Escape') {
      S.find.q = ''; e.target.value = ''; e.target.blur();
    }
  }
  // ---------------------------------------------------------------- deck
  //
  // An audit is read one card at a time. Nothing on these pages scrolls as
  // a whole: there is one card, a line above it that says where it stands
  // in the whole, and a bar below it with the one thing to do next. A card
  // longer than the window scrolls inside itself. Every card is an address
  // (`?at=`): stepping replaces the address and a jump adds one, so Back
  // returns from a jump to the card that was being read.

  function deckGo(href, jump) {
    if (location.hash === href) { render(true); return; }
    if (jump) location.hash = href; else location.replace(href);
  }
  // o: { id, head, cls, top, body, bar, env }
  function deck(o) {
    var env = S.envOpen && o.env;
    return el('div', { class: 'deck' + (env ? ' with-env' : '') },
      el('div', { class: 'deck-main' },
        el('div', { class: 'deck-head' }, o.head),
        el('section', { class: 'deck-card ' + (o.cls || '') },
          o.top ? el('div', { class: 'deck-top' }, o.top) : null,
          el('div', { class: 'deck-body', id: 'deck-body', 'data-stop': o.id, tabindex: '-1' }, o.body)),
        el('div', { class: 'deck-bar' }, o.bar)),
      env ? el('aside', { class: 'envpane' }, envCard(o.env)) : null);
  }
  function titled(title, sub, right) {
    return el('div', { class: 'dt-title' }, el('span', { class: 'dt-name display', text: title }),
      sub ? el('small', { text: sub }) : null, el('span', { class: 'spacer' }), right || null);
  }
  function barButton(label, act, cls, title, hint) {
    return el('button', { type: 'button', class: 'btn ' + (cls || ''), disabled: !act, title: title || null, onclick: act || null }, label, hint ? key(hint) : null);
  }
  function viewMenu() {
    return el('details', { class: 'viewmenu', open: S.viewOpen ? true : null,
                           ontoggle: function (e) { S.viewOpen = e.target.open; placeView(e.target); } },
      el('summary', { class: 'btn small', title: 'How Rocq is shown on the cards' }, 'View'),
      el('div', { class: 'viewpanel' }, modeSwitch()));
  }

  // The panel opens leftwards from the button; where the button sits near the
  // left of the page (a narrow window) that would run under the sidebar.
  function placeView(menu) {
    var panel = menu.querySelector('.viewpanel');
    if (!panel || !menu.open) return;
    panel.classList.remove('from-left');
    var main = document.querySelector('main') || document.body;
    if (panel.getBoundingClientRect().left < main.getBoundingClientRect().left + 4) panel.classList.add('from-left');
  }

  // ---- the cards of a review

  function stopsOf(t) {
    if (t._stops) return t._stops;
    var out = [];
    function stop(id, tab, item) { out.push({ id: id, tab: tab, item: item || null }); }
    if (t.diff) stop('@changes', 'statement');
    stop('@statement', 'statement');
    if (t.parts && (t.named || []).length) stop('@words', 'statement');
    stop('@evidence', 'evidence');
    var defs = deckDefs(t);
    if (defs.length) stop('@outline', 'defs');
    defs.forEach(function (i) { stop(i.key, 'defs', i); });
    stop('@assumptions', 'assumptions');
    stop('@trusted', 'trusted');
    stop('@sign', 'sign');
    t._stops = out;
    return out;
  }
  function stopIndex(t, id) {
    var stops = stopsOf(t);
    for (var k = 0; k < stops.length; k++) if (stops[k].id === id) return k;
    return -1;
  }
  // Where the reader stands. A name that has no card in the sequence (an
  // axiom, a definition of a trusted library) is shown beside it.
  function standing(t) {
    var stops = stopsOf(t), at = route().at, k = at ? stopIndex(t, at) : 0, side = null;
    if (k < 0) {
      var i = itemOf(t, at);
      if (i && i.role === 'axiom') k = stopIndex(t, '@assumptions');
      else if (i) { k = stopIndex(t, '@trusted'); side = i; }
      else k = 0;
    }
    return { stops: stops, k: k, stop: stops[k], side: side };
  }
  function step(t, by) {
    var w = standing(t);
    if (w.side) { deckGo(theoremHref(t.name, '@trusted')); return; }
    var to = w.stops[w.k + by];
    if (to) deckGo(theoremHref(t.name, to.id));
  }
  function nextUnread(t) {
    var order = readingOrder(t), w = standing(t), from = !w.side && w.stop.item ? order.indexOf(w.stop.item) : -1;
    for (var k = 1; k <= order.length; k++) {
      var i = order[(from + k) % order.length];
      if (!isRead(i)) { deckGo(theoremHref(t.name, i.key), true); return; }
    }
  }
  // Enter on a card: a definition not read yet is marked and the next card
  // comes; anything else just moves on.
  function markHere(t, stay) {
    var w = standing(t), i = w.side ? null : w.stop.item;
    if (!i || !markable(i)) { if (!stay) step(t, 1); return; }
    if (stay) { setMarks(t, [i], !isRead(i)); return; }
    if (isRead(i)) { step(t, 1); return; }
    var next = w.stops[w.k + 1];
    setMarks(t, [i], true, function () { deckGo(theoremHref(t.name, next.id)); });
  }

  // Consecutive definitions of one module: a segment of the strip, a tile of the outline.
  function runsOf(t) {
    if (t._runs) return t._runs;
    var runs = [];
    deckDefs(t).forEach(function (i) {
      var last = runs[runs.length - 1];
      if (last && last.lib === i.library && last.role === i.role) last.items.push(i);
      else runs.push({ lib: i.library, role: i.role, row: i.row, items: [i] });
    });
    t._runs = runs;
    return runs;
  }
  function runTarget(g) {
    for (var k = 0; k < g.items.length; k++) if (markable(g.items[k]) && !isRead(g.items[k])) return g.items[k];
    return g.items[0];
  }
  function share(node, part, whole) { node.style.width = (whole ? Math.round(1000 * part / whole) / 10 : 0) + '%'; return node; }

  var ROLE_SAYS = { subject: 'Subject', spec: 'Spec definition', outside_spec: 'Outside the spec, shaping its meaning',
                    trusted: 'Trusted library', axiom: 'Assumption' };

  function reviewHead(t, w) {
    var r = t.reading || { read: 0, of: 0 }, trusted = t.items.filter(function (i) { return i.role === 'trusted'; }).length;
    var tabs = [['statement', 'Statement', null, t.diff ? '@changes' : '@statement'], ['evidence', 'Evidence', null, '@evidence']];
    if (deckDefs(t).length) tabs.push(['defs', 'Definitions', r.of ? r.read + '/' + r.of : String(deckDefs(t).length), '@outline']);
    tabs.push(['assumptions', 'Assumptions', String(t.assumptions.length), '@assumptions'], ['trusted', 'Trusted', String(trusted), '@trusted'],
      ['sign', t.signoff.state === 'signed' ? 'Signed' : 'Sign', null, '@sign']);
    var here = w.side ? null : w.stop.item;
    var strip = runsOf(t).map(function (g) {
      var can = g.items.filter(markable).length, read = g.items.filter(isRead).length, on = here && g.items.indexOf(here) >= 0;
      var seg = el('button', { type: 'button', class: 'dseg' + (on ? ' on' : ''),
        title: g.lib + ' · ' + plural(g.items.length, 'definition') + (can ? ' · ' + read + ' read' : ''),
        onclick: function () { deckGo(theoremHref(t.name, runTarget(g).key), true); } }, share(el('span', { class: 'fill' }), read, can));
      seg.style.flexGrow = String(g.items.length);
      return seg;
    });
    return [
      el('div', { class: 'deck-title' },
        el('h1', { class: 'mono', title: t.name }, breakable(shortName(t.name))),
        t.where ? editorLink(t.where.file, t.where.line) : null,
        t.where ? el('a', { class: 'btn small', href: proveHref(t.where.file, shortName(t.name)), title: 'Replay its proof on the proof desk', text: 'Proof' }) : null,
        t.proved ? chip('Kernel-checked', 'kernel') : chip('Not proved', 'assume'),
        chip(STATE[t.signoff.state], STATE_TONE[t.signoff.state]),
        el('span', { class: 'spacer' }),
        el('div', { class: 'find' },
          el('input', { type: 'search', id: 'find-def', 'aria-label': 'Find a definition this statement rests on',
                        autocomplete: 'off', spellcheck: 'false', placeholder: 'Find a definition   /', value: S.find.q,
                        oninput: function (e) { S.find.q = e.target.value; S.find.sel = 0; drawFind(); },
                        onkeydown: findKey, onfocus: drawFind, onblur: function () { setTimeout(drawFind, 0); } }),
          el('div', { id: 'find-results', class: 'pop' }))),
      buildBanner(),
      el('div', { class: 'deck-tabs' }, tabs.map(function (x, n) {
        return el('button', { type: 'button', class: 'dtab' + (w.stop.tab === x[0] ? ' on' : ''),
                              onclick: function () { deckGo(theoremHref(t.name, x[3]), true); } },
          el('span', { class: 'n', text: String(n + 1) }), x[1], x[2] !== null ? el('small', { text: x[2] }) : null);
      }), el('span', { class: 'spacer' }),
        r.of && r.read < r.of ? el('button', { type: 'button', class: 'btn small', title: 'The next definition you have not read',
          onclick: function () { nextUnread(t); } }, 'Next unread', key('n')) : null,
        viewMenu()),
      strip.length ? el('div', { class: 'deck-strip', title: 'The definitions to read, module by module, in reading order. The filled part is read.' }, strip) : null
    ];
  }

  function statementStop(t) {
    var body = [];
    if (t.errors.length) body.push(el('div', { class: 'banner assume' }, 'Cannot be signed until these are resolved:', el('ul', null, t.errors.map(function (e) { return el('li', { text: e }); }))));
    if (t.warnings.length) {
      var notes = function () { return el('ul', null, t.warnings.map(function (e) { return el('li', { text: e }); })); };
      body.push(t.warnings.length <= 3 ? el('div', { class: 'banner claim' }, 'Worth a look:', notes())
        : el('div', { class: 'banner claim' }, fold('notes|' + t.name, 'Worth a look: ' + plural(t.warnings.length, 'note'), notes)));
    }
    t.proposals.forEach(function (p) {
      body.push(el('a', { class: 'card claim', href: '#/proposal/' + encodeURIComponent(p.id) },
        el('div', { class: 'title' }, el('b', { text: 'Proposal ' + p.id + ' would change this theorem\'s trust base' })),
        el('div', { class: 'says', text: 'The agent says (not verified)' }), el('div', { class: 'quote', text: p.message || '(no message)' })));
    });
    var plain = plainParts(t);
    if (plain) body.push(plain, el('div', { class: 'cq-label', text: 'As Rocq prints it' }));
    body.push(code(t.statement, t, null));
    if (S.guide && t.signoff.state !== 'signed') {
      body.push(el('div', { class: 'banner info tip' },
        el('span', null, el('b', { text: 'One card at a time. ' }), key('↵'), ' goes on, and marks a definition as read on the way; ',
          key('←'), ' ', key('→'), ' move without marking; ', key('n'), ' jumps to the next definition you have not read. The last card is where you sign.'),
        el('button', { type: 'button', class: 'btn small', onclick: hideGuide }, 'Got it')));
    }
    return { top: titled(plain ? 'What it says' : 'Statement', plural(t.review_lines, 'line') + ' to read in all'), body: body };
  }
  function wordsStop(t) {
    return { top: titled('The words it uses', 'each is a definition on a later card'), body: [plainWords(t), plainGloss(t)] };
  }
  function evidenceStop(t) {
    return { top: titled('Evidence', 'not proof'),
      body: [el('p', { class: 'hint', text: 'What suggests that the statement means what you think: examples the kernel checked, two automatic probes, and small changes to the definitions that nothing in the project notices.' }),
             evidenceCard(t)] };
  }
  function changesStop(t) {
    return { cls: 'warn', top: titled('Changed since the last sign-off'),
      body: [el('p', { class: 'hint', text: 'What ' + t.signoff.reviewer + ' signed on ' + when(t.signoff.signed_at) + ', against what the kernel sees now:' }), semanticDiff(t.diff)] };
  }
  function outlineStop(t) {
    var defs = deckDefs(t), runs = runsOf(t), libs = {}, total = 0;
    defs.forEach(function (i) { libs[i.library] = true; total += linesOf(i); });
    var HEAD = { subject: ['Subjects', 'what the theorem is about; only the type is in the trust base'],
                 spec: ['Spec definitions', 'the statement means what these say'],
                 outside_spec: ['Outside the spec, but shaping its meaning', 'not in a human-owned spec module, yet the statement depends on them'] };
    var body = [el('p', { class: 'hint', text: plural(defs.length, 'definition') + ' in ' + plural(Object.keys(libs).length, 'module') + ', ' + plural(total, 'line') +
      '. One card each, in reading order, top-down: a module comes before the modules it uses. A module here takes you to its first unread definition.' })];
    ['subject', 'spec', 'outside_spec'].forEach(function (role) {
      var mine = runs.filter(function (g) { return g.role === role; });
      if (!mine.length) return;
      body.push(el('div', { class: 'cq-label' }, HEAD[role][0], el('small', { text: HEAD[role][1] })));
      if (role === 'outside_spec' && t.candidates && t.candidates.length) {
        body.push(el('p', { class: 'hint', text: 'The statement names ' + t.candidates.join(', ') + ' directly. If the theorem verifies ' + (t.candidates.length === 1 ? 'it' : 'them') + ' rather than relies on ' + (t.candidates.length === 1 ? 'it' : 'them') + ', declare that under "subjects" in trust.json: then only the type is trusted.' }));
      }
      body.push(el('div', { class: 'otiles' }, mine.map(function (g) {
        var can = g.items.filter(markable).length, read = g.items.filter(isRead).length;
        var lines = g.items.reduce(function (n, i) { return n + linesOf(i); }, 0);
        return el('button', { type: 'button', class: 'otile' + (can && read === can ? ' full' : ''), title: g.lib,
                              onclick: function () { deckGo(theoremHref(t.name, runTarget(g).key), true); } },
          el('span', { class: 'rowno', title: typeof g.row === 'number' ? 'Row ' + (g.row + 1) + ' of the architecture on the project page' : null, text: typeof g.row === 'number' ? String(g.row + 1) : '·' }),
          el('span', { class: 'mono', text: g.lib }),
          el('small', { text: plural(g.items.length, 'definition') + ' · ' + plural(lines, 'line') + (can && read === can ? ' · read' : read ? ' · ' + read + ' read' : '') }),
          el('span', { class: 'bar' }, share(el('span'), read, can)));
      })));
    });
    return { top: titled('What there is to read', t.reading && t.reading.of ? readLong(t.reading) : null), body: body };
  }
  function defStop(t, i) {
    var can = markable(i), read = can && isRead(i), changed = can && isChanged(i);
    var top = [el('div', { class: 'dt-over' },
        typeof i.row === 'number' ? el('span', { class: 'rowno', title: 'Row ' + (i.row + 1) + ' of the architecture on the project page: it uses only modules in later rows', text: String(i.row + 1) }) : null,
        el('span', { class: 'mono', text: pathOf(i.name) }), el('span', { class: 'spacer' }),
        el('span', { text: ROLE_SAYS[i.role] || 'Trusted library' })),
      el('div', { class: 'dt-title' }, el('span', { class: 'dt-name', title: i.name, text: shortName(i.name) }),
        el('small', { text: KIND[i.kind] || i.kind }),
        i.flags && i.flags.length ? chip('kernel check disabled: ' + i.flags.join(', '), 'assume') : null,
        changed ? chip('changed since you read it', 'claim') : null,
        read ? chip('✓ read', 'human', null, 'Read ' + when(i.read.at)) : null,
        el('span', { class: 'spacer' }), whereButton(i.where))];
    return { cls: read ? 'read' : i.role === 'outside_spec' ? 'warn' : i.role === 'trusted' ? 'trusted' : '', top: top,
             body: [i.said ? saidNode(i.said) : null, code(i, t, i.key), sourceBlock(i.where), itemEvidence(t, i)] };
  }
  function assumptionsStop(t) {
    var by = t.items.filter(function (i) { return i.role === 'axiom'; }), body = [];
    t.assumptions.forEach(function (a) {
      var held = by.filter(function (i) { return i.name === a.name; })[0];
      body.push(el('div', { class: 'card assume' },
        el('div', { class: 'title' }, el('span', { class: 'mono', title: a.name, text: shortName(a.name) }),
          el('small', { text: (ASSUMED[a.kind] || a.kind) + ' · ' + pathOf(a.name) }),
          a.prove ? el('a', { class: 'btn small', href: proveHref(a.prove.file, a.prove.lemma), text: 'Prove it' }) : null,
          el('span', { class: 'spacer' }), held ? whereButton(held.where) : null),
        held ? code(held, t, held.key) : null, held ? sourceBlock(held.where) : null));
    });
    if (!body.length) body.push(el('div', { class: 'empty', text: 'None. The proof depends on no axiom.' }));
    return { cls: t.assumptions.length ? 'assume' : '', top: titled('Assumptions', 'what the proof uses without proving'), body: body };
  }
  function trustedStop(t) {
    var trusted = t.items.filter(function (i) { return i.role === 'trusted'; });
    return { top: titled('Trusted libraries', plural(trusted.length, 'definition')),
      body: [el('p', { class: 'hint', text: 'From libraries the policy takes on trust. They are hashed, but you are not asked to read each one. Click a name to see it.' }),
             el('div', { class: 'tags' }, trusted.map(function (i) { return el('a', { class: 'chip', href: theoremHref(t.name, i.key), text: i.name }); }))] };
  }
  function sideStop(t, i) {
    var d = trustedData(i.key);
    if (d && !d.failed) return defStop(t, d);
    return { cls: 'trusted', top: titled(shortName(i.name), 'Trusted library'),
             body: el('p', { class: d ? 'result bad' : 'muted', text: d ? d.failed : 'Loading ' + i.name + ' …' }) };
  }
  function signStop(t) {
    return { cls: t.signoff.state === 'signed' ? 'human' : '', top: titled('Sign-off', STATE[t.signoff.state]),
             body: el('div', { class: 'signgrid' }, signCard(t), proofCard(t)) };
  }

  function reviewBar(t, w) {
    var i = w.side ? null : w.stop.item, can = i && markable(i), read = can && isRead(i), next = w.side ? null : w.stops[w.k + 1];
    var defs = deckDefs(t), n = i ? defs.indexOf(i) + 1 : 0;
    var right = [];
    if (S.result.read && !S.result.read.ok) right.push(el('span', { class: 'result bad', text: S.result.read.text }));
    if (w.side) right.push(barButton('Back to the trusted definitions', function () { step(t, 1); }, 'primary'));
    else if (can && !read) {
      right.push(barButton('Skip', function () { step(t, 1); }, 'quiet', 'Go on without marking it  (→)'));
      right.push(barButton(i && isChanged(i) ? 'Mark read again · next' : 'Mark read · next', S.busy.read ? null : function () { markHere(t); }, 'primary',
        'The mark lapses if the definition changes.', '↵'));
    } else if (can && read) {
      right.push(barButton('Mark unread', S.busy.read ? null : function () { markHere(t, true); }, 'quiet', 'Forget that you read it  (m)'));
      right.push(barButton('Next', function () { step(t, 1); }, 'primary', null, '↵'));
    } else if (next) {
      right.push(barButton(w.stop.id === '@outline' ? 'Start reading' : 'Next', function () { step(t, 1); }, 'primary', null, '↵'));
    }
    return [barButton('← Previous', w.side || w.k > 0 ? function () { step(t, -1); } : null, '', '(←)'),
      el('span', { class: 'deck-pos', text: i ? 'Definition ' + n + ' of ' + defs.length : w.side ? 'Beside the sequence' : 'Card ' + (w.k + 1) + ' of ' + w.stops.length }),
      el('span', { class: 'spacer' }), right];
  }

  function theoremPage(t) {
    if (!t) return el('p', { class: 'muted', text: 'Loading…' });
    var w = standing(t), id = w.side ? w.side.key : w.stop.id, card;
    if (w.side) card = sideStop(t, w.side);
    else if (id === '@changes') card = changesStop(t);
    else if (id === '@statement') card = statementStop(t);
    else if (id === '@words') card = wordsStop(t);
    else if (id === '@evidence') card = evidenceStop(t);
    else if (id === '@outline') card = outlineStop(t);
    else if (id === '@assumptions') card = assumptionsStop(t);
    else if (id === '@trusted') card = trustedStop(t);
    else if (id === '@sign') card = signStop(t);
    else card = defStop(t, w.stop.item);
    return deck({ id: id, head: reviewHead(t, w), cls: card.cls, top: card.top, body: card.body, bar: reviewBar(t, w), env: 'review' });
  }


  function proofCard(t) {
    var axioms = t.assumptions.filter(function (a) { return a.kind === 'axiom'; }).length;
    return el('div', { class: 'card ' + (t.proved ? 'kernel' : 'assume') },
      el('h4', { text: 'Proof' }),
      el('dl', { class: 'kv' },
        el('dt', { text: 'Status' }), el('dd', { text: t.proved ? 'checked by the kernel' : 'no proof (Axiom or Admitted)' }),
        el('dt', { text: 'Axioms' }), el('dd', { text: axioms ? String(axioms) : 'none' }),
        el('dt', { text: 'Ends with' }), el('dd', { text: t.body_kind === 'opaque' ? 'Qed' : t.body_kind === 'transparent' ? 'Defined' : t.body_kind })),
      el('p', { class: 'hint', text: 'The proof script needs no review: the kernel answers for it. You answer for whether what is on the left says what you want.' }));
  }

  function field(key, label, multiline) {
    var attrs = { value: S.form[key] || '', oninput: function (e) { S.form[key] = e.target.value; } };
    return el('label', { class: 'field' }, label, multiline ? el('textarea', attrs) : el('input', Object.assign({ type: 'text' }, attrs)));
  }
  function checkbox(key, label) {
    return el('label', { class: 'check' },
      el('input', { type: 'checkbox', checked: !!S.form[key], onchange: function (e) { S.form[key] = e.target.checked; S.result = {}; render(); } }), label);
  }
  function resultLine(key) {
    var r = S.result[key];
    return r ? el('div', { class: 'result ' + (r.ok ? 'good' : 'bad'), text: r.text }) : null;
  }

  function signCard(t) {
    var s = t.signoff, key = 'sign:' + t.name, pre = key + ':' + t.trust_hash + ':';
    var head = [el('h4', { text: 'Sign-off' }),
      el('dl', { class: 'kv' }, el('dt', { text: 'Trust base' }), el('dd', { class: 'mono', title: t.trust_hash, text: shortHash(t.trust_hash) }))];
    if (s.state === 'signed') {
      return el('div', { class: 'card human' }, head,
        el('p', { class: 'hint', text: 'Signed by ' + s.reviewer + ' on ' + when(s.signed_at) + '. The trust base has not changed since.' }),
        s.note ? el('p', { class: 'hint', text: 'Note: ' + s.note }) : null, resultLine(key));
    }
    var blocked = null;
    if (!t.proved) blocked = 'The theorem is not proved yet.';
    else if (t.errors.length) blocked = 'Resolve the problems listed on the left first.';
    else if (S.state.build.status !== 'ready') blocked = 'The sources are being analysed again. One moment.';
    var defs = t.items.filter(function (i) { return i.role === 'spec' || i.role === 'outside_spec' || i.role === 'subject'; }).length;
    var ticks = ['st', 'defs', 'asm'].every(function (k) { return S.form[pre + k]; });
    var busy = S.busy[key];
    return el('div', { class: 'card' }, head,
      s.state === 'stale' ? el('p', { class: 'hint', text: 'The content changed after the last sign-off (' + s.reviewer + ', ' + when(s.signed_at).slice(0, 10) + '). See the changes on the left.' }) : null,
      blocked ? el('p', { class: 'result bad', text: blocked }) : [
        checkbox(pre + 'st', 'I read the statement and it says what I want'),
        checkbox(pre + 'defs', 'I read the ' + plural(defs, 'definition') + ' and types it rests on'),
        t.reading && t.reading.of ? el('p', { class: 'hint tally' + (t.reading.read < t.reading.of ? ' short' : ''),
          text: 'Your marks: ' + readLong(t.reading) + '.' }) : null,
        checkbox(pre + 'asm', t.assumptions.length ? 'I accept the ' + plural(t.assumptions.length, 'assumption') : 'I confirm the proof rests on no assumption'),
        field('reviewer', 'Reviewer'), field('note:' + t.name, 'Note (optional)', true),
        el('div', { class: 'actions' },
          el('button', { type: 'button', class: 'btn primary', disabled: busy, onclick: function () { sign(t, ticks); } },
            busy ? 'Rebuilding from the sources…' : 'Sign this statement'))],
      resultLine(key),
      el('p', { class: 'hint', text: 'The signature covers the hash of the kernel terms. The server rebuilds from the sources first and records it only if the result is what you are looking at.' }));
  }

  function sign(t, ticks) {
    var key = 'sign:' + t.name;
    if (!ticks) { S.result[key] = { ok: false, text: 'Confirm the three points above first.' }; render(); return; }
    if (!(S.form.reviewer || '').trim()) { S.result[key] = { ok: false, text: 'Enter the reviewer.' }; render(); return; }
    S.busy[key] = true; S.result[key] = null; render();
    api('/api/sign', { theorem: t.name, trust_hash: t.trust_hash, reviewer: S.form.reviewer, note: S.form['note:' + t.name] || '' })
      .then(function () { S.result[key] = { ok: true, text: 'Signed.' }; },
            function (e) { S.result[key] = { ok: false, text: e.message }; })
      .then(function () { S.busy[key] = false; S.state.stamp = null; render(); poll(); });
  }

  // ---------------------------------------------------------------- cases
  //
  // Checking the spec without reading it. A case is a concrete situation
  // (an expression from one of the project's examples) and what should come
  // out of it. The person picks an answer before seeing the spec's, so the
  // answer is theirs; the other answers on offer are what the kernel
  // computes after one small change to a definition, so each is what a spec
  // that is wrong in a likely way would say.
  //
  // Everything shown is data the kernel computed, laid out: a record as a
  // table, a list of yes/no as a row of cells, a number as a number. Nothing
  // is described in words that the project did not write itself.

  // ---- reading a value as Rocq prints it
  //
  // Closed data only: numbers, names, tuples, lists, records, a constructor
  // applied to such. Anything else is shown as the text it is.

  function parseVal(text) {
    var s = text || '', i = 0, n = s.length;
    function ws() { while (i < n && /\s/.test(s[i])) i++; }
    function scope() { if (s[i] === '%') { i++; while (i < n && /[\w']/.test(s[i])) i++; } }
    function fail() { throw new Error('not data'); }
    function atom() {
      ws();
      var c = s[i], m;
      if (s.slice(i, i + 2) === '{|') {
        i += 2;
        var fields = [];
        ws();
        while (s.slice(i, i + 2) !== '|}') {
          m = /^[^\W\d][\w'.]*/.exec(s.slice(i)); if (!m) fail();
          i += m[0].length; ws();
          if (s.slice(i, i + 2) !== ':=') fail();
          i += 2;
          fields.push([m[0], expr()]);
          ws();
          if (s[i] === ';') { i++; ws(); } else if (s.slice(i, i + 2) !== '|}') fail();
        }
        i += 2;
        return { t: 'rec', fields: fields };
      }
      if (c === '[') {
        i += s.slice(i, i + 3) === '[::' ? 3 : 1;
        var items = [];
        ws();
        while (s[i] !== ']') {
          items.push(expr()); ws();
          if (s[i] === ';') { i++; ws(); } else if (s[i] !== ']') fail();
        }
        i++; scope();
        return { t: 'list', items: items };
      }
      if (c === '(') {
        i++;
        var parts = [expr()];
        ws();
        while (s[i] === ',') { i++; parts.push(expr()); ws(); }
        if (s[i] !== ')') fail();
        i++; scope();
        return parts.length === 1 ? parts[0] : { t: 'tuple', items: parts };
      }
      if (c === '"') {
        var j = s.indexOf('"', i + 1); if (j < 0) fail();
        var str = s.slice(i + 1, j); i = j + 1; scope();
        return { t: 'str', v: str };
      }
      m = /^\d+/.exec(s.slice(i));
      if (m) { i += m[0].length; scope(); return { t: 'num', v: m[0] }; }
      m = /^@?[^\W\d][\w'.]*/.exec(s.slice(i));
      if (m && !/^(fun|match|if|let|forall|exists|fix|with|end|then|else|in)$/.test(m[0])) { i += m[0].length; scope(); return { t: 'id', v: m[0].replace(/^@/, '') }; }
      return fail();
    }
    function startsAtom() { ws(); return i < n && (/[\w(\["@]/.test(s[i]) || s.slice(i, i + 2) === '{|'); }
    function app() {
      var head = atom(), args = [];
      while (startsAtom()) args.push(atom());
      if (!args.length) return head;
      if (head.t !== 'id') fail();
      return { t: 'app', head: head.v, args: args };
    }
    function expr() {
      var left = app();
      ws();
      if (s.slice(i, i + 2) === '::' ) {
        i += 2;
        var rest = expr();
        if (rest.t === 'list') return { t: 'list', items: [left].concat(rest.items) };
        if (rest.t === 'id' && /(^|\.)nil$/.test(rest.v)) return { t: 'list', items: [left] };
        fail();
      }
      return left;
    }
    try {
      var v = expr(); ws();
      if (i < n) fail();
      return v;
    } catch (e) { return { t: 'raw', v: s }; }
  }

  function vShort(name) { return name.slice(name.lastIndexOf('.') + 1); }
  function isBool(v) { return v.t === 'id' && (v.v === 'true' || v.v === 'false'); }
  function sameFields(items) {
    if (!items.length || items[0].t !== 'rec') return null;
    var names = items[0].fields.map(function (f) { return f[0]; }).join('|');
    return items.every(function (x) { return x.t === 'rec' && x.fields.map(function (f) { return f[0]; }).join('|') === names; })
      ? items[0].fields.map(function (f) { return f[0]; }) : null;
  }
  function cells(items) {
    return el('span', { class: 'v-cells', title: items.map(function (b) { return b.v; }).join(' ') },
      items.map(function (b) { return el('span', { class: 'v-cell ' + (b.v === 'true' ? 'on' : 'off') }); }));
  }

  // Small enough to be read where it stands.
  function isSimple(v) {
    if (v.t === 'num' || v.t === 'id' || v.t === 'str') return true;
    if (v.t === 'raw') return v.v.length < 60;
    if (v.t === 'app') return v.args.every(isSimple);
    if (v.t === 'tuple') return v.items.every(isSimple);
    if (v.t === 'list') return v.items.length <= 12 && v.items.every(function (x) { return x.t === 'num' || x.t === 'id' || x.t === 'str' || (x.t === 'app' && x.args.every(isSimple)); });
    return false;
  }
  // One line for something large: what it is and how much of it there is.
  function sumVal(v) {
    if (v.t === 'list') return plural(v.items.length, 'item');
    if (v.t === 'rec') return plural(v.fields.length, 'field') + ': ' + v.fields.slice(0, 4).map(function (f) { return vShort(f[0]); }).join(', ') + (v.fields.length > 4 ? ', …' : '');
    if (v.t === 'tuple') return v.items.length + ' parts';
    if (v.t === 'app') return vShort(v.head) + ' …';
    return 'show';
  }
  function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
  // How much there is to look at: a gate schedule of two entries is shown,
  // a network with eight queues on every port starts folded.
  function weight(v) {
    if (v.t === 'list') return v.items.every(isBool) ? 1 : v.items.reduce(function (n, x) { return n + weight(x); }, 0);
    if (v.t === 'rec') return v.fields.reduce(function (n, f) { return n + weight(f[1]); }, 0);
    if (v.t === 'tuple') return v.items.reduce(function (n, x) { return n + weight(x); }, 0);
    if (v.t === 'app') return 1 + v.args.reduce(function (n, x) { return n + weight(x); }, 0);
    return 1;
  }

  // A value as data. Large values nested inside others start folded, with a
  // line that says what they are: a network with eight queues per port is
  // otherwise a wall. `open`: unfold everything (the answers to choose
  // between, where the difference may sit deep inside).
  function drawVal(v, depth, open) {
    depth = depth || 0;
    function inner(x) {
      if (isSimple(x) || open) return drawVal(x, depth + 1, open);
      return el('details', { class: 'v-more', open: weight(x) <= 30 }, el('summary', { text: sumVal(x) }), drawVal(x, depth + 1, open));
    }
    if (v.t === 'num') return el('span', { class: 'v-num', text: v.v });
    if (v.t === 'str') return el('span', { class: 'v-str', text: '"' + v.v + '"' });
    if (v.t === 'raw') return rocq('v-raw', v.v);
    if (v.t === 'id') {
      if (isBool(v)) return el('span', { class: 'v-bool ' + (v.v === 'true' ? 'on' : 'off') }, el('span', { class: 'v-cell ' + (v.v === 'true' ? 'on' : 'off') }), v.v === 'true' ? 'yes' : 'no');
      if (/(^|\.)None$/.test(v.v)) return el('span', { class: 'v-none', title: 'None', text: 'nothing' });
      if (/(^|\.)nil$/.test(v.v)) return el('span', { class: 'v-none', text: 'empty list' });
      if (NAMED && NAMED[v.v] && depth < 6) {
        var held = parseVal(NAMED[v.v]);
        if (isSimple(held)) return el('span', { class: 'v-named' }, el('span', { class: 'v-name', title: v.v, text: vShort(v.v) }), el('span', { class: 'v-x', text: '=' }), drawVal(held, depth + 1, open));
        return el('details', { class: 'v-more fix', open: !!open || weight(held) <= 30 },
          el('summary', null, el('span', { class: 'mono', title: v.v, text: vShort(v.v) }), el('small', { text: sumVal(held) })), drawVal(held, depth + 1, open));
      }
      return el('span', { class: 'v-name', title: v.v, text: vShort(v.v) });
    }
    if (v.t === 'app') {
      if (/(^|\.)Some$/.test(v.head) && v.args.length === 1) return drawVal(v.args[0], depth, open);
      return el('span', { class: 'v-app' }, el('span', { class: 'v-name', title: v.head, text: vShort(v.head) }),
        v.args.map(function (a) { return el('span', { class: 'v-arg' }, inner(a)); }));
    }
    if (v.t === 'tuple') return el('span', { class: 'v-tuple' }, v.items.map(function (x) { return el('span', { class: 'v-part' }, inner(x)); }));
    if (v.t === 'rec') {
      return el('table', { class: 'v-rec' }, el('tbody', null, v.fields.map(function (f) {
        return el('tr', null, el('th', { title: f[0], text: vShort(f[0]) }), el('td', null, inner(f[1])));
      })));
    }
    // a list
    if (!v.items.length) return el('span', { class: 'v-none', text: 'empty list' });
    if (v.items.every(isBool)) return cells(v.items);
    if (v.items.length >= 3 && v.items.every(function (x) { return same(x, v.items[0]); })) {
      return el('span', { class: 'v-times' }, inner(v.items[0]), el('span', { class: 'v-x', text: '× ' + v.items.length }));
    }
    if (v.items.every(function (x) { return x.t === 'num'; })) return el('span', { class: 'v-nums' }, v.items.map(function (x) { return el('span', { class: 'v-num', text: x.v }); }));
    var cols = sameFields(v.items);
    if (cols) {
      return el('div', { class: 'v-scroll' }, el('table', { class: 'v-table' },
        el('thead', null, el('tr', null, cols.map(function (c) { return el('th', { title: c, text: vShort(c) }); }))),
        el('tbody', null, v.items.map(function (r) { return el('tr', null, r.fields.map(function (f) { return el('td', null, inner(f[1])); })); }))));
    }
    return el('div', { class: 'v-list' }, v.items.map(function (x) { return el('div', { class: 'v-li' }, inner(x)); }));
  }
  function showVal(text, open) { return drawVal(parseVal(text), 0, open); }
  var NAMED = null;     // the project's named values that occur in the case being drawn

  // ---- one case

  function caseSituation(c) {
    NAMED = c.fixtures;
    try { return situation(c); } finally { NAMED = null; }
  }
  function situation(c) {
    var call = parseVal(c.asked), rows = [];
    var fn = call.t === 'app' ? call.head : call.t === 'id' ? call.v : null;
    if (!fn || (c.kind === 'claim' && !c.about)) return [el('div', { class: 'cq-label', text: c.kind === 'claim' ? 'The claim, as the project wrote it' : 'The situation, as the project wrote it' }), rocq('v-raw', c.asked)];
    var args = call.t === 'app' ? call.args : [];
    var names = c.about && c.about.params && c.about.params.length === args.length ? c.about.params : null;
    args.forEach(function (a, k) {
      rows.push(el('tr', null,
        el('th', null, names ? el('span', { class: 'mono', text: names[k] }) : el('span', { class: 'muted', text: 'input ' + (k + 1) })),
        el('td', null, c.pattern && k === args.length - 1 - c.pattern.argument
          ? el('span', { class: 'v-any' }, 'goes up one at a time: ' + c.pattern.from + ', ' + (c.pattern.from + 1) + ', ' + (c.pattern.from + 2) + ', … ' + c.pattern.to)
          : drawVal(a))));
    });
    return [el('div', { class: 'cq-label', text: c.kind === 'claim' ? 'The claim: ' + vShort(c.about.name) + ' is true of' : 'In this situation' }),
      el('table', { class: 'cq-given' }, el('tbody', null, rows.length ? rows : el('tr', null, el('td', { class: 'muted', text: 'nothing is given: it is one fixed value' }))))];
  }

  function sweepPicture(c) {
    if (!c.sweep || c.sweep.length < 2) return null;
    var vals = c.sweep.map(function (p) { return parseVal(p[1]); });
    var call = parseVal(c.asked), last = c.about && c.about.params && call.t === 'app' && c.about.params.length === call.args.length
      ? c.about.params[c.about.params.length - 1] : 'the last number';
    var wide = vals.every(function (v) { return v.t === 'list' && v.items.length && v.items.every(isBool); }) &&
               vals.every(function (v) { return v.items.length === vals[0].items.length; });
    var head = el('tr', null, el('th', { text: last }), c.sweep.map(function (p) {
      return el('td', { class: 'k' + (p[0] === c.point ? ' at' : ''), text: String(p[0]) });
    }));
    var body;
    if (wide) {
      body = vals[0].items.map(function (_, r) {
        return el('tr', null, el('th', { text: 'position ' + r }), vals.map(function (v, k) {
          return el('td', { class: (c.sweep[k][0] === c.point ? 'at' : '') }, el('span', { class: 'v-cell ' + (v.items[r].v === 'true' ? 'on' : 'off') }));
        }));
      });
    } else {
      body = [el('tr', null, el('th', { text: 'comes out' }), vals.map(function (v, k) {
        var changed = k > 0 && c.sweep[k][1] !== c.sweep[k - 1][1];
        return el('td', { class: (c.sweep[k][0] === c.point ? 'at ' : '') + (changed ? 'step' : '') },
          isBool(v) ? el('span', { class: 'v-cell ' + (v.v === 'true' ? 'on' : 'off'), title: v.v }) : drawVal(v));
      }))];
    }
    return el('div', { class: 'cq-sweep' },
      el('div', { class: 'cq-label' }, 'The same question for the numbers around it',
        el('small', { text: 'computed by the kernel; the marked column is the case above' })),
      el('div', { class: 'sweepwrap' }, el('table', { class: 'sweep' }, el('tbody', null, head, body))));
  }

  // A claim is answered with yes or no; anything else with a value.
  function optVal(c, o) {
    if (c.kind === 'claim') return el('span', { class: 'v-yn', text: o === 'holds' ? 'Yes, that is so' : 'No, it is not' });
    if (c.kind === 'pattern') {
      var what = c.pattern.param || 'the number';
      if (o === 'never') return el('span', { class: 'v-yn', text: c.pattern.type === 'period' ? 'It should not repeat' : 'It should never change' });
      return c.pattern.type === 'period' ? el('span', { class: 'v-yn' }, 'every ', el('b', { text: o }))
        : el('span', { class: 'v-yn' }, 'from ', el('span', { class: 'mono', text: what }), ' = ', el('b', { text: o }));
    }
    return showVal(o, true);
  }
  // A situation nobody wrote: the example with one number changed.
  function derivedNote(c) {
    var d = c.derived;
    if (!d) return null;
    return el('div', { class: 'cq-note' }, el('b', { text: 'A situation found by search. ' }),
      'It is the project\'s example ', el('span', { class: 'mono', text: c.short }), ' with ',
      d.data ? ['one number inside ', el('span', { class: 'mono', text: vShort(d.data) }), d.param ? [' (', el('span', { class: 'mono', text: d.param }), ')'] : null]
        : d.param ? el('span', { class: 'mono', text: d.param }) : 'one number', ' changed' + (d.was !== null && d.was !== undefined ? ' from ' + d.was : '') + ' to ' + d.value +
      ': here a slightly different definition would answer differently, and no example of the project says which is right.');
  }

  function answerCase(c, choice) {
    if (S.busy.cases) return;
    S.busy.cases = true;
    api('/api/cases/answer', { id: c.id, choice: choice, reviewer: S.form.reviewer || '' }).then(function (d) {
      S.busy.cases = false; S.detail = d; S.result.cases = null; render(true);
    }, function (e) { S.busy.cases = false; S.result.cases = { ok: false, text: e.message }; render(true); });
  }

  function caseCard(c) {
    var a = c.answered, about = c.about;
    var title = about ? vShort(about.name) : c.short;
    var head = el('div', { class: 'cq-head' },
      el('span', { class: 'cq-fn mono', title: about ? about.name : c.short, text: title }),
      about ? el('span', { class: 'cq-mod', text: pathOf(about.name) }) : null,
      el('span', { class: 'spacer' }),
      about && about.theorem ? el('a', { class: 'cq-def', href: theoremHref(about.theorem, about.key), title: 'The definition, for whoever reads Rocq', text: 'definition ↗' }) : null);
    var said = about && about.said ? saidNode(about.said, 'What it is for, as the source says') : null;
    var body = [head, said, derivedNote(c), caseSituation(c)];

    if (!a) {
      if (c.blind) {
        if (c.kind === 'pattern') {
          var pw = c.pattern.param || 'that number';
          body.push(el('div', { class: 'cq-label', text: 'At first the result is' }), el('div', { class: 'cq-start' }, showVal(c.pattern.start, true)));
          body.push(el('div', { class: 'cq-label' }, c.pattern.type === 'period'
            ? 'As ' + pw + ' goes up the result changes, and comes round again. After how many steps should it repeat?'
            : 'From which ' + pw + ' on should it be something else?',
            el('small', { text: 'pick one; what the spec does is shown afterwards' })));
        } else
        body.push(el('div', { class: 'cq-label' }, c.kind === 'claim' ? 'Should that be so?' : 'What should come out?',
          el('small', { text: c.kind === 'claim' ? 'say which; what the project proves is shown afterwards' : 'pick one; the spec\'s own answer is shown afterwards' })));
        body.push(el('div', { class: 'cq-options' }, c.options.map(function (o) {
          return el('button', { type: 'button', class: 'cq-opt', disabled: !!S.busy.cases, onclick: function () { answerCase(c, o); } }, optVal(c, o));
        })));
        body.push(el('div', { class: 'cq-more' },
          c.kind === 'claim' ? null : el('button', { type: 'button', class: 'btn small', disabled: !!S.busy.cases, onclick: function () { answerCase(c, '!'); } }, 'None of these'),
          el('button', { type: 'button', class: 'btn small quiet', disabled: !!S.busy.cases, onclick: function () { answerCase(c, '?'); } }, 'I cannot tell')));
      } else {
        body.push(el('div', { class: 'cq-label' }, 'The spec gives', el('small', { text: 'nothing nearby gives another answer, so there is nothing to choose between' })));
        body.push(el('div', { class: 'cq-options' }, el('div', { class: 'cq-opt shown' }, showVal(c.answer, true))));
        body.push(el('div', { class: 'cq-more' },
          el('span', { class: 'cq-ask', text: 'Is that what should come out?' }),
          el('button', { type: 'button', class: 'btn small mark', disabled: !!S.busy.cases, onclick: function () { answerCase(c, c.answer); } }, 'Yes'),
          el('button', { type: 'button', class: 'btn small', disabled: !!S.busy.cases, onclick: function () { answerCase(c, '!'); } }, 'No'),
          el('button', { type: 'button', class: 'btn small quiet', disabled: !!S.busy.cases, onclick: function () { answerCase(c, '?'); } }, 'I cannot tell')));
      }
      return el('section', { class: 'card cq', id: 'case:' + c.id }, body);
    }

    // Answered: what was chosen, what the spec gives, and what follows from it.
    body.push(el('div', { class: 'cq-label', text: c.kind === 'claim' ? 'Should that be so?' : c.kind === 'pattern' ? (c.pattern.type === 'period' ? 'After how many steps should it repeat?' : 'From which ' + (c.pattern.param || 'number') + ' on should it be something else?') : 'What should come out?' }));
    body.push(el('div', { class: 'cq-options' }, c.options.map(function (o) {
      var spec = o === c.answer, mine = o === a.choice;
      return el('div', { class: 'cq-opt shown' + (spec ? ' spec' : '') + (mine ? ' mine' : '') + (mine && !spec ? ' wrong' : '') },
        optVal(c, o),
        el('div', { class: 'cq-tags' }, spec ? el('span', { class: 'tagv spec', text: c.kind === 'claim' ? 'proved' : 'the spec' }) : null, mine ? el('span', { class: 'tagv mine', text: 'you' }) : null));
    })));
    var verdict;
    if (a.verdict === 'agree') {
      var ruled = 0;
      Object.keys(c.changes || {}).forEach(function (k) { ruled += c.changes[k].length; });
      verdict = el('div', { class: 'banner kernel' }, el('b', { text: 'You and the spec agree.' }),
        c.kind === 'claim' ? ' The project proves it, in the example ' + c.short + ', and the kernel checked that proof.' : '',
        ruled ? ' Your answer tells the spec apart from ' + plural(Object.keys(c.changes).length, 'other reading') + ' of its definitions.' : '');
    } else if (a.verdict === 'unclear') {
      verdict = el('div', { class: 'banner info' }, el('b', { text: 'You could not tell.' }),
        ' That is worth knowing: what is written here does not let someone who knows the subject say what should happen.');
    } else {
      var why = (c.changes || {})[a.choice], m = why && why[0];
      verdict = el('div', { class: 'banner assume' },
        el('b', { text: a.choice === '!' ? 'You said none of these is right.' : 'You expected something else than the spec gives.' }),
        c.kind === 'claim' ? ' The project proves the opposite, in the example ' + c.short + ', and the kernel checked that proof. Either the definitions say something else than you take them to, or the claim means something else than it seems. Show it to whoever maintains the spec.'
          : ' Either the spec is wrong here or this case means something else than it seems. Show it to whoever maintains the spec.',
        m ? el('div', { class: 'cq-why' }, 'The spec would give your answer if this line of ', el('span', { class: 'mono', text: vShort(m.name) }),
          ' (' + m.file + ':' + m.line + ') read differently:', diffBlock(['-' + m.before, '+' + m.after])) : null);
    }
    body.push(verdict);
    if (c.said) body.push(saidNode(c.said, 'Why the project has this case, as its author wrote'));
    body.push(sweepPicture(c));
    if (c.kind === 'pattern' && c.pattern.lemma) {
      body.push(el('div', { class: 'cq-note' }, el('b', { text: 'Computed for ' + (c.pattern.param || 'the numbers') + ' from ' + c.pattern.from + ' to ' + c.pattern.to + ' only. ' }),
        'That it is so for every number is a claim, and nothing has checked it. Written out, for whoever proves things here:',
        rocq('code lemma', c.pattern.lemma)));
    }
    body.push(el('div', { class: 'cq-more' },
      el('span', { class: 'muted', text: (a.who ? a.who + ' · ' : '') + when(a.at) }), el('span', { class: 'spacer' }),
      el('button', { type: 'button', class: 'btn small quiet', disabled: !!S.busy.cases, onclick: function () { answerCase(c, null); } }, 'Answer again')));
    return el('section', { class: 'card cq done ' + a.verdict, id: 'case:' + c.id }, body);
  }

  var casesTimer = null;
  function casesPage(C) {
    var head = [el('h1', { class: 'display', text: 'Check by cases' }),
      el('p', { class: 'statesub', text: 'No Rocq needed. Each question is a concrete situation taken from the project\'s own examples. Pick what should come out; the spec\'s answer is shown after you choose. The other answers on offer are what the definitions would give if one detail of them were different.' })];
    if (!C) return head.concat(el('p', { class: 'muted', text: 'Loading…' }));
    clearTimeout(casesTimer);
    if (C.status === 'working') {
      casesTimer = setTimeout(function () { if (route().page === 'cases') loadDetail(); }, 1500);
      return head.concat(el('div', { class: 'card wait' },
        el('div', { class: 'title' }, el('b', { text: 'Asking the spec' })),
        el('p', { text: 'Every example is put to the definitions as they are, and to each small change of the definitions it rests on. That is a few hundred questions for the kernel, asked once; afterwards the page opens at once.' }),
        el('div', { class: 'reading' }, C.of ? el('progress', { max: String(C.of), value: String(C.done) }) : el('span', { class: 'spin' }),
          el('span', { text: C.of ? C.done + ' of ' + C.of + ' small changes tried' : 'putting the examples to the spec…' }))));
    }
    if (C.status === 'error') return head.concat(el('div', { class: 'banner assume' }, 'The questions could not be worked out.', el('pre', { text: C.error }),
      el('p', { text: 'This is a fault in working them out, not in the project. Try again; if it fails the same way, copy the message above for a report.' }),
      el('div', { class: 'formrow' }, el('button', { type: 'button', class: 'btn', onclick: function () { rebuild(); } }, 'Try again'))));
    if (C.status === 'none') return head.concat(el('div', { class: 'empty', text: C.why }));
    if (!C.total) {
      return head.concat(el('div', { class: 'empty' }, 'The project has no example a question can be made from. Someone who writes Rocq adds one as ',
        el('span', { class: 'mono', text: 'Example name : f inputs = result.' }), ' next to the definition it is about; it appears here as a question.'));
    }
    return casesDeck(C);
  }

  // The questions in an order that does not change as they are answered:
  // the small situations first.
  function caseOrder(C) {
    if (!C._order) {
      C._order = C.cases.slice().sort(function (x, y) {
        function size(c) { var n = c.asked.length; Object.keys(c.fixtures || {}).forEach(function (k) { n += c.fixtures[k].length; }); return n; }
        return size(x) - size(y) || (x.file < y.file ? -1 : x.file > y.file ? 1 : x.line - y.line);
      });
    }
    return C._order;
  }
  function caseHref(id) { return '#/cases?at=' + encodeURIComponent(id); }
  // Where one stands: a question, or the summary after the last.
  function caseAt(C) {
    var list = caseOrder(C), at = route().at, k = -1;
    list.forEach(function (c, j) { if (c.id === at) k = j; });
    if (k < 0 && at !== '@summary') {
      list.some(function (c, j) { if (!c.answered) { k = j; return true; } return false; });
      // Pin the address: once answered, this card must stay where it is.
      try { history.replaceState(history.state, '', k < 0 ? caseHref('@summary') : caseHref(list[k].id)); } catch (e) { /* not allowed here */ }
    }
    return { list: list, k: k < 0 ? list.length : k };
  }
  function caseStep(C, by) {
    var w = caseAt(C), to = w.k + by;
    if (to < 0 || to > w.list.length) return;
    deckGo(to === w.list.length ? caseHref('@summary') : caseHref(w.list[to].id));
  }
  // Onwards: the next question not answered yet, and the summary when there is none.
  function caseOn(C) {
    var w = caseAt(C), n = w.list.length;
    for (var d = 1; d <= n; d++) {
      var c = w.list[(w.k + d) % n];
      if (!c.answered && (w.k + d) % n !== w.k) { deckGo(caseHref(c.id)); return; }
    }
    deckGo(caseHref('@summary'));
  }
  // Of the definitions there are to read: which can an answer here tell
  // from a changed version, which does an example merely run through, and
  // which does no example touch.
  function coverBlock(C) {
    var v = C.coverage;
    if (!v || !v.of) return null;
    function seg(cls, n, title) { if (!n) return null; var s = el('div', { class: 'seg ' + cls, title: n + ' ' + title }); s.style.flexGrow = String(n); return s; }
    function names(list, total) {
      return el('p', { class: 'hint mono', text: list.map(shortName).join(', ') + (total > list.length ? ', … and ' + (total - list.length) + ' more' : '') });
    }
    return [el('div', { class: 'cq-label' }, 'What these questions reach', el('small', { text: 'of the ' + plural(v.of, 'definition') + ' there are to read' })),
      el('div', { class: 'strip thin' }, seg('kernel', v.tested, 'tested'), seg('read', v.reached, 'run through'), seg('open', v.untouched, 'untouched')),
      el('div', { class: 'coverkey' },
        el('span', null, el('b', { text: String(v.tested) }), ' tested: an answer here can tell a changed version of it from the one that is there'),
        el('span', null, el('b', { text: String(v.reached) }), ' run through by an example, but no answer would notice a change'),
        el('span', null, el('b', { text: String(v.untouched) }), ' touched by no example at all')),
      v.untouched ? fold('cover|untouched', 'The ' + v.untouched + ' no example touches', function () { return names(v.untouched_names, v.untouched); }) : null,
      v.reached ? fold('cover|reached', 'The ' + v.reached + ' run through without being tested', function () { return names(v.reached_names, v.reached); }) : null];
  }
  function casesSummary(C) {
    var n = C.counts, list = caseOrder(C);
    function row(c) {
      return el('a', { class: 'sumrow', href: caseHref(c.id) },
        el('span', { class: 'mono', text: c.about ? vShort(c.about.name) : c.short }),
        el('small', { text: c.short + ' · ' + c.file + ':' + c.line }));
    }
    var differ = list.filter(function (c) { return c.answered && c.answered.verdict === 'differ'; });
    var unclear = list.filter(function (c) { return c.answered && c.answered.verdict === 'unclear'; });
    var open = list.filter(function (c) { return !c.answered; });
    return { top: titled('Where the spec stands', (C.total - n.open) + ' of ' + C.total + ' answered'), body: [
      el('div', { class: 'sumnums' },
        el('div', { class: 'sumnum kernel' }, el('b', { text: String(n.agree) }), 'agree with the spec'),
        el('div', { class: 'sumnum assume' }, el('b', { text: String(n.differ) }), 'differ from it'),
        el('div', { class: 'sumnum' }, el('b', { text: String(n.unclear) }), 'could not be told'),
        el('div', { class: 'sumnum' }, el('b', { text: String(n.open) }), 'not answered yet')),
      C.could_rule_out ? el('p', { class: 'sumline' }, 'Answers that agree tell the spec apart from ', el('b', { text: C.ruled_out + ' of ' + C.could_rule_out }),
        ' small changes to its definitions that these cases can detect.') : null,
      coverBlock(C),
      differ.length ? [el('div', { class: 'cq-label' }, 'Where you expected something else', el('small', { text: 'show these to whoever maintains the spec' })), differ.map(row)] : null,
      unclear.length ? [el('div', { class: 'cq-label', text: 'Where you could not tell' }), unclear.map(row)] : null,
      open.length ? [el('div', { class: 'cq-label', text: 'Still to answer' }), open.slice(0, 8).map(row), open.length > 8 ? el('p', { class: 'muted', text: 'and ' + (open.length - 8) + ' more' }) : null] : null,
      el('p', { class: 'pl-note', text: [
        T((C.total - (C.stats.derived || 0)) + ' of the project\'s ' + plural(C.examples, 'example') + ' could be put as a question.'),
        C.stats.claims ? T(C.stats.claims + ' of them as yes or no.') : '',
        C.stats.derived ? T(plural(C.stats.derived, 'more question') + ' came from a search next to the examples, for situations that tell slightly different definitions apart.') : '',
        C.stats.patterns ? T(C.stats.patterns === 1 ? 'One question is about a regularity rather than a single case.'
                                                     : C.stats.patterns + ' questions are about a regularity rather than a single case.') : '',
        T(C.stats.alternatives_tried + ' small changes were tried.'),
        C.stats.out_of_time ? T(C.stats.out_of_time + ' were not, for lack of time.') : '',
        T('A case shows that the spec is right where it was asked; it says nothing about situations no example covers.')
      ].filter(Boolean).join(' ') })] };
  }
  function casesDeck(C) {
    var w = caseAt(C), list = w.list, n = C.counts, answered = C.total - n.open, c = list[w.k] || null;
    var strip = list.map(function (x, j) {
      return el('button', { type: 'button', class: 'dseg even ' + (x.answered ? x.answered.verdict : '') + (j === w.k ? ' on' : ''),
        title: 'Question ' + (j + 1) + (x.answered ? ' · ' + ({ agree: 'agrees with the spec', differ: 'differs from the spec', unclear: 'could not be told' })[x.answered.verdict] : ' · not answered'),
        onclick: function () { deckGo(caseHref(x.id), true); } });
    });
    var head = [
      el('div', { class: 'deck-title' }, el('h1', { class: 'display', text: 'Check by cases' }),
        el('span', { class: 'deck-sub', text: 'No Rocq needed: pick what should come out. The spec\'s own answer is shown after you choose.' })),
      el('div', { class: 'deck-tabs' },
        el('span', { class: 'deck-count' }, el('b', { text: answered + ' of ' + C.total + ' answered' }),
          answered ? ' · ' + n.agree + ' agree' : '', n.differ ? [' · ', el('span', { class: 'bad', text: n.differ + ' differ' })] : null,
          n.unclear ? ' · ' + n.unclear + ' could not be told' : '',
          C.could_rule_out ? ' · ' + C.ruled_out + ' of ' + C.could_rule_out + ' nearby specs ruled out' : ''),
        el('span', { class: 'spacer' }),
        el('button', { type: 'button', class: 'dtab' + (c ? '' : ' on'), onclick: function () { deckGo(caseHref('@summary'), true); } }, 'Summary')),
      el('div', { class: 'deck-strip', title: 'One segment for each question, the small situations first.' }, strip),
      S.result.cases && !S.result.cases.ok ? el('div', { class: 'result bad', text: S.result.cases.text }) : null];
    var card = c ? { cls: c.answered ? 'cqd ' + c.answered.verdict : '', top: null, body: caseCard(c) } : casesSummary(C);
    var left = n.open - (c && !c.answered ? 1 : 0);
    var bar = [barButton('← Previous', w.k > 0 ? function () { caseStep(C, -1); } : null, '', '(←)'),
      el('span', { class: 'deck-pos', text: c ? 'Question ' + (w.k + 1) + ' of ' + list.length : 'Summary' }),
      el('span', { class: 'spacer' }),
      !c ? (n.open ? barButton('Go on answering', function () { caseOn(C); }, 'primary', null, '↵') : null)
        : c.answered ? barButton(left ? 'Next question' : 'See the summary', function () { caseOn(C); }, 'primary', null, '↵')
        : barButton('Skip', function () { caseStep(C, 1); }, 'quiet', 'Leave it for later  (→)')];
    return deck({ id: c ? c.id : '@summary', head: head, cls: card.cls, top: card.top, body: card.body, bar: bar, env: null });
  }

  // ------------------------------------------------------------- proposal

  function impactCards(impact) {
    var out = [];
    impact.forEach(function (e) {
      var before = e.before, after = e.after, body = [], cls = '';
      var title = [el('span', { class: 'mono', text: e.theorem })];
      if (!after) { title.push(el('small', { text: 'no longer audited' })); cls = 'assume'; }
      else if (!before) title.push(el('small', { text: after.proved && !after.errors.length ? 'proved' : 'has problems' }));
      else if (before.trust_hash === after.trust_hash) title.push(chip('Trust base unchanged', 'kernel'));
      else {
        title.push(chip(e.signed_before ? 'Signed trust base would change' : 'Trust base would change', 'claim'));
        cls = 'warn';
        if (e.diff) body.push(semanticDiff(e.diff));
      }
      if (before && after) {
        after.errors.filter(function (x) { return before.errors.indexOf(x) < 0; }).forEach(function (x) {
          body.push(el('div', { class: 'banner assume', text: 'New problem: ' + x }));
        });
        before.errors.filter(function (x) { return after.errors.indexOf(x) < 0; }).forEach(function (x) {
          body.push(el('div', { class: 'banner kernel', text: 'Resolved: ' + x }));
        });
      }
      out.push(el('div', { class: 'card ' + cls }, el('div', { class: 'title' }, title), body));
    });
    return out;
  }

  function proposalPage(p) {
    if (!p) return el('p', { class: 'muted', text: 'Loading…' });
    var key = 'decide:' + p.id, busy = S.busy[key], open = p.status === 'open';
    var left = [
      el('div', { class: 'card claim' },
        el('div', { class: 'says', text: 'The agent says (not verified' + (p.author ? ', from ' + p.author : '') + ')' }),
        el('div', { class: 'quote', text: p.message || '(no message)' })),
      el('h2', { text: 'Why this needs you' }),
      el('ul', null, (p.reasons || []).map(function (r) { return el('li', { text: r }); })),
      el('h2', { text: 'Effect on the audited theorems' }),
      el('p', { class: 'hint', text: 'This part comes from the kernel, not from the agent: the proposal was applied to a copy, rebuilt, and the trust bases compared item by item.' }),
      impactCards(p.impact),
      el('h2', { text: 'Files' }),
      open ? null : el('p', { class: 'hint', text: 'The proposal has been decided; text diffs are no longer shown.' })
    ];
    p.files.forEach(function (f) {
      var mine = f.owner !== 'protected', id = 'file:' + p.id + ':' + f.path, show = !mine || S.opened[id];
      left.push(el('div', { class: 'card ' + (mine ? '' : 'warn') },
        el('div', { class: 'title' }, el('span', { class: 'mono', text: f.path }),
          el('small', { text: (CHANGE[f.kind] || f.kind) + ' · ' + (mine ? 'the agent\'s own file' : 'protected: ' + f.why) }),
          mine && open ? el('button', { type: 'button', class: 'btn small', onclick: function () { S.opened[id] = !S.opened[id]; render(); } },
            show ? 'Hide' : 'Show ' + plural(f.changed_lines, 'changed line')) : null),
        open && show ? (f.diff.length ? diffBlock(f.diff, !/\.v$/.test(f.path)) : el('p', { class: 'hint', text: 'No change in the text.' })) : null));
    });

    var rail;
    if (!open) {
      rail = el('div', { class: 'card ' + (p.status === 'approved' ? 'human' : '') },
        el('h4', { text: PROPOSAL[p.status] || p.status }),
        el('dl', { class: 'kv' },
          el('dt', { text: 'By' }), el('dd', { text: p.decided_by || '—' }),
          el('dt', { text: 'When' }), el('dd', { text: when(p.decided_at) || '—' }),
          el('dt', { text: 'Note' }), el('dd', { text: p.decision_note || '—' })), resultLine(key));
    } else {
      rail = el('div', { class: 'card' },
        el('h4', { text: 'Your decision' }),
        p.base_ok ? null : el('p', { class: 'result bad', text: 'The project changed after this proposal was made, so it cannot be approved as it is. Ask the agent to submit again.' }),
        field('reviewer', 'Reviewer'), field('note:' + p.id, 'Note (optional)', true),
        el('div', { class: 'actions' },
          el('button', { type: 'button', class: 'btn primary', disabled: busy || !p.base_ok, onclick: function () { decide(p, true); } }, 'Approve and apply'),
          el('button', { type: 'button', class: 'btn danger', disabled: busy, onclick: function () { decide(p, false); } }, 'Reject')),
        resultLine(key),
        el('p', { class: 'hint', text: 'Approving writes this change set into the project. It is not a sign-off of the new statement: affected sign-offs go stale and you review and sign again.' }));
    }
    return [
      el('h1', { text: 'Proposal ' + p.id }),
      el('div', { class: 'row' }, chip(PROPOSAL[p.status] || p.status, open ? 'claim' : p.status === 'approved' ? 'human' : ''),
        el('span', { class: 'muted', text: when(p.created_at) + ' · workspace ' + (p.workspace || '?') })),
      el('div', { class: 'split' }, el('div', null, left), el('aside', { class: 'rail' }, rail))
    ];
  }

  function decide(p, approve) {
    var key = 'decide:' + p.id;
    if (!(S.form.reviewer || '').trim()) { S.result[key] = { ok: false, text: 'Enter the reviewer.' }; render(); return; }
    S.busy[key] = true; S.result[key] = null; render();
    api('/api/decide', { id: p.id, approve: approve, reviewer: S.form.reviewer, note: S.form['note:' + p.id] || '' })
      .then(function () { S.result[key] = { ok: true, text: approve ? 'Approved and written to the project. Affected sign-offs are now stale: review the theorem again.' : 'Rejected.' }; },
            function (e) { S.result[key] = { ok: false, text: e.message }; })
      .then(function () { S.busy[key] = false; S.state.stamp = null; render(); poll(); });
  }

  // --------------------------------------------------------------- ledger

  function table(heads, rows, empty) {
    if (!rows.length) return el('div', { class: 'empty', text: empty });
    return el('table', null, el('thead', null, el('tr', null, heads.map(function (h) { return el('th', { text: h }); }))), el('tbody', null, rows));
  }
  function td(content, cls) { return el('td', { class: cls || null }, content); }

  var FILE_CAP = 500;
  function ledgerPage(L) {
    if (!L) return el('p', { class: 'muted', text: 'Loading…' });
    var out = [el('h1', { text: 'Ledger' }), el('p', { class: 'hint', text: 'What is assumed in this project, who signed what, and who owns each file.' })];

    out.push(el('h2', { text: 'Assumptions' }));
    out.push(table(['Name', 'Kind', 'Policy', 'Theorems that depend on it'], L.assumptions.map(function (a) {
      return el('tr', null, td([el('span', { class: 'mono', text: a.name }), a.text ? rocq(null, a.text) : null]),
        td(ASSUMED[a.kind] || a.kind), td(a.kind !== 'axiom' ? chip('never allowed', 'assume') : a.allowed ? chip('allowed', '') : chip('not allowed', 'assume')),
        td(a.theorems.map(function (n) { return el('div', { class: 'mono', text: n }); })));
    }), 'None. No audited theorem depends on an axiom.'));

    out.push(el('h2', { text: 'Sign-offs' }));
    // Four columns, not six: who signed and when is one fact, and the two
    // hashes matter only as "the same or not" (both are in the tooltip).
    out.push(table(['Theorem', 'State', 'Signed by', 'Content since'], L.signoffs.map(function (s) {
      var same = s.signed_hash && s.signed_hash === s.current_hash;
      return el('tr', { class: 'clickable', onclick: function () { location.hash = theoremHref(s.theorem); } },
        td(nameBlock(s.theorem, theoremHref(s.theorem)), 'named'),
        td(chip(STATE[s.state], STATE_TONE[s.state])),
        td(s.reviewer ? [el('div', { text: s.reviewer }), el('div', { class: 'muted', text: when(s.signed_at) })] : '—'),
        td(el('span', { title: 'Hash signed: ' + (s.signed_hash || 'none') + '\nHash now: ' + s.current_hash,
                        class: s.signed_hash ? (same ? '' : 'bad') : 'muted',
                        text: !s.signed_hash ? 'not signed' : same ? 'unchanged' : 'changed' })));
    }), 'No analysis yet.'));
    if (L.signoff_history.length) {
      out.push(el('p', { class: 'hint', text: 'Sign-off history, from the event log:' }));
      out.push(table(['When', 'Theorem', 'Reviewer', 'Hash'], L.signoff_history.slice().reverse().map(function (h) {
        return el('tr', null, td(when(h.ts), 'tight'), td(breakable(h.theorem), 'mono'), td(h.reviewer), td(shortHash(h.trust_hash), 'mono tight'));
      }), ''));
    }

    out.push(el('h2', { text: 'Proposals' }));
    out.push(table(['Id', 'Status', 'Made', 'The agent says (not verified)', 'Decision'], L.proposals.slice().reverse().map(function (p) {
      return el('tr', { class: 'clickable', onclick: function () { location.hash = '#/proposal/' + encodeURIComponent(p.id); } },
        td(el('a', { href: '#/proposal/' + encodeURIComponent(p.id), text: p.id }), 'mono'),
        td(chip(PROPOSAL[p.status] || p.status, p.status === 'open' ? 'claim' : p.status === 'approved' ? 'human' : '')),
        td(when(p.created_at)), td(el('span', { class: 'quote', text: p.message || '' })),
        td(p.decided_by ? p.decided_by + ' · ' + when(p.decided_at) : '—'));
    }), 'No proposals yet.'));

    out.push(el('h2', { text: 'File ownership' }));
    out.push(el('p', { class: 'hint', text: 'When an agent\'s change reaches the gate, this table decides whether it is applied or becomes a proposal.' }));
    function fileTable(files) {
      var rows = files.slice(0, FILE_CAP).map(function (f) {
        return el('tr', null, td(f.path, 'mono'), td(f.module || '—', 'mono'),
          td(f.owner === 'agent' ? chip('goes straight in', 'kernel') : [chip('waits for you', 'assume'), ' ', el('span', { class: 'muted', text: f.why })]));
      });
      return [table(['File', 'Module', 'Owner'], rows, 'The project cannot be parsed right now.'),
              files.length > FILE_CAP ? el('p', { class: 'hint', text: 'Showing the first ' + FILE_CAP + ' of ' + files.length + '.' }) : null];
    }
    // A real project has hundreds of files; the two numbers are what one wants first.
    if (L.files.length <= GROUP_AT) out.push(fileTable(L.files));
    else {
      var mine = L.files.filter(function (f) { return f.owner === 'agent'; });
      var theirs = L.files.filter(function (f) { return f.owner !== 'agent'; });
      out.push(fold('files|agent', [el('b', { text: plural(mine.length, 'file') }), el('small', { text: 'an agent may change: applied at the gate when no signed statement moves' })],
        function () { return mine.length ? fileTable(mine) : el('div', { class: 'empty', text: 'None. Every change by an agent becomes a proposal.' }); }));
      out.push(fold('files|person', [el('b', { text: plural(theirs.length, 'file') }), el('small', { text: 'need a person: a change becomes a proposal' })],
        function () { return fileTable(theirs); }));
    }

    if (L.policy) {
      out.push(el('h2', { text: 'Policy' }));
      out.push(el('div', { class: 'card' }, el('dl', { class: 'kv' },
        el('dt', { text: 'Spec modules' }), el('dd', { class: 'mono', text: L.policy.spec_modules.join(', ') || '—' }),
        el('dt', { text: 'Trusted libraries' }), el('dd', { class: 'mono', text: L.policy.trusted_libraries.join(', ') || '—' }),
        el('dt', { text: 'Allowed axioms' }), el('dd', { class: 'mono', text: L.policy.allowed_axioms.join(', ') || 'none' }),
        el('dt', { text: 'Agent files' }), el('dd', { class: 'mono', text: L.policy.agent_paths.join(', ') || 'none' }),
        el('dt', { text: 'trust.json' }), el('dd', { class: 'mono', text: 'sha256 ' + L.policy.sha256 }))));
    }

    out.push(el('h2', { text: 'Event log' }));
    out.push(el('div', { class: 'banner ' + (L.log.ok ? 'kernel' : 'assume') },
      L.log.ok ? 'The hash chain is intact: ' + plural(L.log.entries, 'entry') + '.' : 'The hash chain is broken: ' + L.log.problem,
      el('pre', { text: 'head ' + L.log.head })));
    out.push(el('p', { class: 'hint', text: 'The chain reveals local edits only. For a stronger guarantee, record the head hash somewhere an agent cannot write.' }));
    if (L.git) out.push(gitCheck());
    return out;
  }

  // Changes that did not come through a workspace: a branch, a pull request,
  // edits made by hand. The same as "rocq-pacta gate --base REF".
  function gitCheck() {
    var g = S.gitcheck;
    function run() {
      g.busy = true; g.error = null; render(true);
      api('/api/git/check', { base: g.base }).then(function (res) { g.busy = false; g.result = res; render(true); },
        function (e) { g.busy = false; g.error = e.message; g.result = null; render(true); });
    }
    var out = [el('h2', { text: 'Changes outside the gate' }),
      el('p', { class: 'hint', text: 'Files that differ from a git revision (committed or not), and which of them only a person may change. Use it on a branch or a pull request before merging.' }),
      el('div', { class: 'formrow' },
        el('label', { class: 'muted', text: 'Compared with' }),
        el('input', { type: 'text', class: 'mono', value: g.base, 'aria-label': 'git revision', spellcheck: 'false',
                      oninput: function (e) { g.base = e.target.value; },
                      onkeydown: function (e) { if (e.key === 'Enter') { e.preventDefault(); run(); } } }),
        el('button', { type: 'button', class: 'btn small go', disabled: g.busy, onclick: run }, g.busy ? 'Checking…' : 'Check'))];
    if (g.error) out.push(el('div', { class: 'banner assume', text: g.error }));
    var r = g.result;
    if (r) {
      out.push(el('div', { class: 'banner ' + (r.protected.length ? 'assume' : 'kernel') },
        r.protected.length ? plural(r.protected.length, 'file') + ' only a person may change ' + (r.protected.length === 1 ? 'differs' : 'differ') + ' from ' + r.base + '.'
          : r.files.length ? 'Nothing a person must approve differs from ' + r.base + '.' : 'No source differs from ' + r.base + '.'));
      if (r.files.length) out.push(table(['File', 'Owner'], r.files.map(function (f) {
        return el('tr', null, td(el('span', { class: 'mono', text: f.path })),
          td(f.owner === 'protected' ? chip('waits for you: ' + f.why, 'assume') : chip('goes straight in', 'kernel')));
      })));
    }
    return out;
  }

  // ---------------------------------------------------------------- agents
  //
  // An agent works in a workspace: a private copy of the project. What it
  // changes reaches the project only through the gate, which applies the
  // files it may change and turns anything else into a proposal for a
  // person. Here a person makes a workspace, sees what is in it, connects an
  // agent to it, and can press submit on the agent's behalf; the gate is
  // the same either way, and the log says who pressed it.

  // Agents, for someone who has never heard the words "workspace" or
  // "gate": what this is for in one sentence, how it works in three steps,
  // what an agent may change in this project (as trust.json says, before
  // anything is set up), and one button to start.
  function agentsPage(D) {
    if (!D) return el('p', { class: 'muted', text: 'Loading…' });
    var out = [el('h1', { text: 'Agents' }),
      el('p', { class: 'lead', text: 'Let an AI assistant write proofs for you, without letting it change what your theorems mean.' })];
    out.push(claudeCard(D));
    out.push(myAgents(D));
    out.push(toolsSection(D));

    var R = D.rules;
    out.push(el('h2', { text: 'How it stays safe' }));
    out.push(el('ol', { class: 'howit' },
      howStep(1, 'Its own copy', 'The agent works in a private copy of the project, a workspace. It never touches the project itself.'),
      howStep(2, 'The proof tools', 'It compiles, sees the goals and tries tactics through rocq-pacta, which logs every step under Activity.'),
      howStep(3, 'A check on the way back', 'What it is allowed to change goes straight in. Anything that could change what a theorem means waits for you.')));
    if (R) {
      var direct = R.agent_paths.length;
      out.push(el('section', { class: 'card rules' },
        el('div', { class: 'title' }, el('b', { text: 'In this project' })),
        el('div', { class: 'rule' }, el('span', { class: 'dot ' + (direct ? 'kernel' : '') }),
          el('div', null, direct
            ? [el('b', { text: 'Goes straight in: ' }), 'changes to ', R.agent_paths.map(function (g, i) { return [i ? ', ' : '', el('code', { text: g })]; }),
               ', as long as the proofs still check and nothing a signed theorem rests on changes.']
            : [el('b', { text: 'Nothing goes straight in. ' }), 'trust.json lists no files under ', el('code', { text: 'agent_paths' }),
               ', so everything an agent submits waits for your approval. To let proof files go straight in, list them there, for example ',
               el('code', { text: '"theories/**/proofs/*.v"' }), '.'])),
        el('div', { class: 'rule' }, el('span', { class: 'dot assume' }),
          el('div', null, el('b', { text: 'Always waits for you: ' }),
            (R.spec_modules.length ? ['the spec ', R.spec_modules.length === 1 ? 'module ' : 'modules ', R.spec_modules.map(function (m, i) { return [i ? ', ' : '', el('code', { title: m, text: modShort(m) })]; }), '; '] : ''),
            'trust.json; the list of source files; any new axiom.'))));
    }

    out.push(sectionHead('Workspaces', null));
    if (!D.workspaces.length) out.push(el('div', { class: 'empty', text: 'None yet. Setting up Claude Code above makes one.' }));
    D.workspaces.forEach(function (w) { out.push(workspaceCard(w)); });
    out.push(fold('other-agent', 'Another agent app (Codex, Gemini CLI, Cursor…): make a workspace and connect it by hand', function () {
      var name = S.form.newWorkspace === undefined ? '' : S.form.newWorkspace;
      function create() {
        S.busy.newWorkspace = true; S.result.newWorkspace = null; render(true);
        api('/api/workspaces/new', { name: (S.form.newWorkspace || '').trim() }).then(function () {
          S.busy.newWorkspace = false; S.form.newWorkspace = ''; loadDetail();
        }, function (e) { S.busy.newWorkspace = false; S.result.newWorkspace = e.message; render(true); });
      }
      return [el('p', { class: 'hint', text: 'Any app that speaks MCP can use the proof tools. Make a workspace for it; its card then shows the configuration to paste.' }),
        el('div', { class: 'formrow newws' },
          el('input', { type: 'text', class: 'mono', value: name, placeholder: 'a name, e.g. codex', 'aria-label': 'Name of the new workspace',
                        oninput: function (e) { S.form.newWorkspace = e.target.value; },
                        onkeydown: function (e) { if (e.key === 'Enter') { e.preventDefault(); create(); } } }),
          el('button', { type: 'button', class: 'btn', disabled: !!S.busy.newWorkspace, onclick: create }, S.busy.newWorkspace ? 'Creating…' : 'Create workspace')),
        S.result.newWorkspace ? el('div', { class: 'banner assume', text: S.result.newWorkspace }) : null];
    }));
    return out;
  }

  // ---- Claude Code, in one click
  //
  // The one agent app set up end to end: the button makes a workspace, writes
  // what Claude Code reads there (the proof tools, this project's rules, the
  // person's agents) and opens Terminal with `claude` running in it.

  function claudeSpace(D) { return D.workspaces.filter(function (w) { return w.claude; })[0] || null; }

  function setUpClaude(D, then) {
    var ws = claudeSpace(D);
    S.busy.claude = true; S.result.claude = null; render(true);
    return api('/api/agents/claude', { workspace: ws ? ws.name : 'claude', open: then !== 'quiet' }).then(function (r) {
      S.busy.claude = false; S.result.claude = r; loadDetail(); return r;
    }, function (e) { S.busy.claude = false; S.result.claude = { error: e.message }; render(true); throw e; });
  }

  function claudeCard(D) {
    var C = D.claude, ws = claudeSpace(D), res = S.result.claude, ses = ws && ws.sessions;
    var card = el('section', { class: 'card hero agentapp' });
    add(card, el('div', { class: 'apphead' },
      el('div', { class: 'appmark', text: 'C' }),
      el('div', { class: 'appname' }, el('b', { text: 'Claude Code' }),
        el('span', { class: 'muted', text: 'Anthropic\'s AI assistant, in your terminal' })),
      el('span', { class: 'spacer' }),
      C.path ? chip('Installed', 'kernel') : chip('Not installed', '')));
    if (!C.path) {
      add(card, el('p', { text: 'Install it once, in a terminal:' }));
      add(card, copyable(null, C.install));
      add(card, el('div', { class: 'actions' },
        el('button', { type: 'button', class: 'btn', onclick: loadDetail }, 'I have installed it'),
        el('a', { class: 'aside', href: 'https://claude.com/claude-code', target: '_blank', rel: 'noopener' }, 'What is Claude Code? ↗')));
      return card;
    }
    add(card, el('p', { class: 'apptext', text: ws
      ? 'Set up in the workspace ' + ws.name + ' with the proof tools, this project\'s rules and your agents.'
      : 'One click makes a workspace for it, gives it the proof tools, this project\'s rules and your agents, and opens it in Terminal.' }));
    add(card, el('div', { class: 'actions' },
      el('button', { type: 'button', class: 'btn primary', disabled: !!S.busy.claude, onclick: function () { setUpClaude(D).catch(function () {}); } },
        S.busy.claude ? 'Opening…' : ws ? 'Open Claude Code' : 'Set up Claude Code and open it'),
      ws ? el('span', { class: 'muted', text: 'Opens Terminal in ' + ws.show }) : el('span', { class: 'muted', text: 'Found at ' + C.show })));
    if (res && res.error) add(card, el('div', { class: 'banner assume', text: res.error }));
    else if (res && res.launched) add(card, el('div', { class: 'banner kernel' },
      el('b', { text: 'Terminal is open with Claude Code in it. ' }),
      'The first time, it asks whether to trust the folder and to use the rocq-pacta tools: say yes to both. Then ask it to prove something, or run one of the agents below.'));
    else if (res && res.command) add(card, el('div', { class: 'banner info' },
      el('div', { text: 'Set up. The terminal could not be opened from here' + (res.why ? ' (' + res.why + ')' : '') + '; run this in one:' }),
      copyable(null, res.command)));
    if (ws) add(card, el('div', { class: 'conn' }, el('span', { class: 'dot ' + (ses && !ses.ended ? 'kernel' : '') }),
      ses ? (ses.ended ? 'Last session' + (ses.client ? ' (' + ses.client + ')' : '') + ' ended · ' + plural(ses.calls, 'tool call') + ', the last ' + since(ses.last_call_at || ses.started_at)
                       : 'Connected' + (ses.client ? ' (' + ses.client + ')' : '') + ' · ' + plural(ses.calls, 'tool call') + (ses.last_tool ? ', the last ' + ses.last_tool + ' ' + since(ses.last_call_at) : ''))
          : 'Not connected yet. The tools appear in Claude Code once it starts in the workspace.'));
    return card;
  }

  // ---- the person's agents
  function myAgents(D) {
    var box = el('div', null, sectionHead('Agents you can run', el('a', { href: '#/agents/build' }, '+ Build your own')));
    var ws = claudeSpace(D);
    add(box, el('div', { class: 'agentgrid' }, D.agents.map(function (a) {
      var count = function (g) { return a.blocks.filter(function (b) { return blockOf(D, b.kind).group === g; }).length; };
      var target = a.blocks.filter(function (b) { return blockOf(D, b.kind).group === 'target'; })[0];
      var busy = S.busy['run:' + a.id];
      function run() {
        S.busy['run:' + a.id] = true; S.result.run = null; render(true);
        var go = function (name) {
          return api('/api/agents/run', { workspace: name, agent: a.id }).then(function (r) {
            S.busy['run:' + a.id] = false; S.result.run = dict(r, { agent: a.name }); render(true);
          });
        };
        (ws ? go(ws.name) : setUpClaude(D, 'quiet').then(function (r) { return go(r.workspace); }))
          .catch(function (e) { S.busy['run:' + a.id] = false; S.result.run = { error: e.message }; render(true); });
      }
      return el('section', { class: 'card agentcard' },
        el('div', { class: 'title' }, el('b', { text: a.name }), a.template ? el('span', { class: 'tag', text: 'ready-made' }) : null),
        el('p', { class: 'muted', text: a.description || '' }),
        el('div', { class: 'small muted', text: (target ? T(blockOf(D, target.kind).title) : '') + ' · ' + plural(count('step'), 'step') + ' · ' + plural(count('rule'), 'rule') }),
        el('div', { class: 'actions' },
          el('button', { type: 'button', class: 'btn small', disabled: !D.claude.path || !!busy, onclick: run,
                         title: D.claude.path ? 'Opens Claude Code in the workspace with this agent at work' : 'Install Claude Code first' },
            busy ? 'Opening…' : 'Run in Claude Code'),
          el('a', { class: 'btn small quiet', href: '#/agents/build?id=' + encodeURIComponent(a.id) }, a.template ? 'Customize' : 'Edit')));
    })));
    var r = S.result.run;
    if (r && r.error) add(box, el('div', { class: 'banner assume', text: r.error }));
    else if (r && r.launched) add(box, el('div', { class: 'banner kernel', text: r.agent + ' is at work in Claude Code, in the workspace ' + r.workspace + '. Its submissions arrive here as changes or proposals.' }));
    else if (r && r.command) add(box, el('div', { class: 'banner info' }, el('div', { text: 'Run this in a terminal:' }), copyable(null, r.command)));
    return box;
  }

  // ---- more proof tools: open-source Rocq tools an agent can be given.
  // Each says what it does, who made it, its licence and which Rocq it
  // works with. One click installs the three that can be installed without
  // changing the switch in a way a person should decide on, after showing
  // what will run; the others give their commands and say why.
  function toolsSection(D) {
    var C = D.catalog, job = S.state.tool_job, inst = S.state.install;
    var box = el('div', null, sectionHead('More proof tools', null),
      el('p', { class: 'hint', text: 'Open-source Rocq tools, beside rocq-pacta\'s own. Turned on, Claude Code gets them too; they work only in the workspace, and nothing they do reaches the project except through the gate.' }));
    var grid = el('div', { class: 'toolgrid' });
    C.tools.forEach(function (t) {
      var plan = S.result['plan:' + t.id], busy = S.busy['tool:' + t.id];
      var running = (job.status === 'running' && job.tool === t.id) ||
        (t.kind === 'opam' && (inst.status === 'running' || inst.status === 'checking') && (inst.packages || []).indexOf(t.opam[0]) >= 0);
      var card = el('section', { class: 'card toolcard' + (t.installed ? ' on' : '') },
        el('div', { class: 'title' }, el('b', { text: t.name }), el('span', { class: 'muted small', text: 'by ' + t.by }), el('span', { class: 'spacer' }),
          t.installed === true ? chip('Installed', 'kernel') : t.installed === null ? chip('Inside Claude Code', '') : chip('Not installed', '')),
        el('p', { text: t.what }),
        el('div', { class: 'small muted' }, t.rocq + ' · ', el('a', { href: t.url, target: '_blank', rel: 'noopener', text: t.license + ' ↗' })),
        t.note ? el('div', { class: 'small muted', text: t.note }) : null);
      var acts = el('div', { class: 'actions' });
      function ask(url, body, key) {
        S.busy['tool:' + t.id] = true; render(true);
        return api(url, body).then(function (r) { S.busy['tool:' + t.id] = false; if (key) S.result[key] = r; S.state.stamp = null; poll(); render(true); return r; },
          function (e) { S.busy['tool:' + t.id] = false; S.result['err:' + t.id] = e.message; render(true); });
      }
      if (running) add(acts, el('span', { class: 'muted' }, el('span', { class: 'spin' }), ' Installing…'));
      else if (t.installed && t.server) {
        add(acts, el('label', { class: 'switchrow' },
          el('input', { type: 'checkbox', checked: t.enabled, disabled: !!busy, onchange: function (e) {
            ask('/api/agents/tool/enable', { id: t.id, on: e.target.checked }); } }),
          'Give it to Claude Code'));
        if (t.kind === 'python') add(acts, el('button', { type: 'button', class: 'btn small quiet', disabled: !!busy,
          onclick: function () { if (confirm('Remove ' + t.name + '? Its private environment is deleted.')) ask('/api/agents/tool/remove', { id: t.id }); } }, 'Remove'));
      } else if (!t.installed && (t.kind === 'python' || t.kind === 'opam')) {
        if (!plan) add(acts, el('button', { type: 'button', class: 'btn small', disabled: !!busy,
          onclick: function () { S.result['err:' + t.id] = null; ask('/api/agents/tool/plan', { id: t.id }, 'plan:' + t.id); } }, busy ? 'Looking…' : 'Install…'));
      } else if (t.kind === 'manual' || t.kind === 'claude') {
        add(card, fold('toolcmd|' + t.id, t.kind === 'claude' ? 'Install it in Claude Code' : 'Install it yourself', function () {
          return [el('p', { class: 'small', text: 'Why not one click: ' + t.why }),
            t.commands.map(function (c) { return copyable(null, c); })];
        }));
      }
      if (t.lacks && t.lacks.length && !t.installed) add(card, el('div', { class: 'small bad', text: 'Also needs: ' + t.lacks.join('; ') + '.' }));
      if (plan && !t.installed && !running) {
        var pure = plan.kind === 'python' || (plan.opam && plan.opam.pure);
        add(card, el('div', { class: 'plan' },
          plan.kind === 'python'
            ? [el('div', { class: 'small', text: 'Into a private folder of its own (' + plan.venv + '); nothing else on this machine changes. This runs:' }),
               el('pre', { class: 'code small', text: plan.commands.join('\n') })]
            : plan.opam && plan.opam.pure
              ? el('div', { class: 'small', text: 'opam adds ' + (plan.opam.actions || []).map(function (a) { return a.name + ' ' + (a.version || ''); }).join(', ') + ' to the switch ' + C.switch + ' and changes nothing installed.' })
              : plan.opam && plan.opam.error
                ? [el('div', { class: 'small bad', text: 'opam could not work out the install:' }), el('pre', { class: 'code small', text: plan.opam.error }),
                   /No package named|not found/i.test(plan.opam.error)
                     ? [el('div', { class: 'small', text: 'CoqHammer is in the Rocq released repository; add it to opam once, then try again:' }),
                        copyable(null, 'opam repo add coq-released https://coq.inria.fr/opam/released')] : null]
                : [el('div', { class: 'small bad', text: 'opam would also change what is installed, so it is not done from here:' }),
                   el('ul', { class: 'small changes' }, (plan.opam.actions || []).filter(function (a) { return a.kind !== 'install'; }).map(function (a) {
                     return el('li', { text: a.kind + ' ' + a.name + ' ' + (a.version || '') + (a.to ? ' → ' + a.to : '') });
                   })),
                   el('div', { class: 'small', text: 'Other projects in this switch would see that change. The command, if you decide to run it yourself:' })],
          plan.opam && !plan.opam.pure && !plan.opam.error && plan.opam.command ? copyable(null, plan.opam.command) : null,
          el('div', { class: 'actions' },
            pure ? el('button', { type: 'button', class: 'btn small primary', disabled: !!busy, onclick: function () {
              S.result['plan:' + t.id] = null; ask('/api/agents/tool/install', { id: t.id }); } }, 'Install') : null,
            el('button', { type: 'button', class: 'btn small quiet', onclick: function () { S.result['plan:' + t.id] = null; render(true); } }, 'Cancel'))));
      }
      if (job.tool === t.id && job.status === 'running') add(card, el('pre', { class: 'code small joblog', text: job.lines.slice(-8).join('\n') }));
      if (job.tool === t.id && job.status === 'failed') add(card, el('div', { class: 'banner assume' },
        el('div', { text: 'The install failed' + (job.error ? ': ' + job.error : '') + '. Nothing was left behind; you can try again.' }),
        el('pre', { text: job.lines.slice(-12).join('\n') })));
      if (S.result['err:' + t.id]) add(card, el('div', { class: 'banner assume', text: S.result['err:' + t.id] }));
      if (acts.firstChild) add(card, acts);
      add(grid, card);
    });
    add(box, grid);
    add(box, fold('not-here', 'Other Rocq agents, and why they are not here', function () {
      return el('ul', { class: 'nothere' }, C.not_here.map(function (n) {
        return el('li', null, el('a', { href: n.url, target: '_blank', rel: 'noopener', text: n.name + ' ↗' }), ': ' + n.why);
      }));
    }));
    return box;
  }

  function dict(a, b) { var o = {}; Object.keys(a).forEach(function (k) { o[k] = a[k]; }); Object.keys(b).forEach(function (k) { o[k] = b[k]; }); return o; }
  function blockOf(D, kind) { return D.blocks.filter(function (b) { return b.kind === kind; })[0] || { group: '', title: kind }; }

  // ---- building an agent, by dragging blocks
  //
  // An agent is a list of blocks: what to work on, the steps, the rules. The
  // palette on the left holds every block; drag one onto the agent (or click
  // it) to add it, drag within the agent to reorder, × to remove. What the
  // agent will be told is shown as it is built.

  var GROUPS = [['target', 'What to work on'], ['step', 'Steps'], ['rule', 'Rules']];

  function builderPage(D, id) {
    if (!D) return el('p', { class: 'muted', text: 'Loading…' });
    var B = S.builder;
    if (!B || B.for !== id) {
      var base = D.agents.filter(function (a) { return a.id === id; })[0];
      B = S.builder = { for: id, preview: null,
        agent: base ? { id: base.template ? '' : base.id, name: base.template ? base.name + ' (mine)' : base.name,
                        description: base.description || '', blocks: base.blocks.map(function (b) { return dict(b, {}); }) }
                    : { id: '', name: '', description: '', blocks: [] } };
      preview();
    }
    var A = B.agent;
    function preview() {
      api('/api/agents/preview', { agent: A }).then(function (r) { B.preview = r; render(); }, function () {});
    }
    function changed() { preview(); render(true); }
    function addBlock(kind, at) {
      var spec = blockOf(D, kind), b = { kind: kind };
      if (spec.param === 'times') b.times = 3; else if (spec.param) b[spec.param] = '';
      if (at === undefined) A.blocks.push(b); else A.blocks.splice(at, 0, b);
      changed();
    }
    function save(thenRun) {
      B.busy = true; B.problem = null; render(true);
      api('/api/agents/save', { agent: A }).then(function (r) {
        B.busy = false; S.builder = null;
        if (thenRun) S.result.run = null;
        location.hash = '#/agents';
      }, function (e) { B.busy = false; B.problem = e.message; render(true); });
    }

    var palette = el('aside', { class: 'palette' }, GROUPS.map(function (g) {
      return [el('h3', { text: g[1] }), D.blocks.filter(function (b) { return b.group === g[0]; }).map(function (b) {
        return el('div', { class: 'block ' + b.group, draggable: 'true', tabindex: '0', title: b.text + (b.needs ? '  (needs ' + b.needs + ')' : ''),
          ondragstart: function (e) { e.dataTransfer.setData('text/plain', 'new:' + b.kind); e.dataTransfer.effectAllowed = 'copy'; },
          onclick: function () { addBlock(b.kind); },
          onkeydown: function (e) { if (e.key === 'Enter') addBlock(b.kind); } },
          el('span', { class: 'grip', text: '⋮⋮' }), b.title, b.needs ? el('span', { class: 'tag', text: b.needs }) : null);
      })];
    }));

    function drop(e, at) {
      e.preventDefault();
      var what = e.dataTransfer.getData('text/plain');
      if (what.indexOf('new:') === 0) addBlock(what.slice(4), at);
      else if (what.indexOf('move:') === 0) {
        var from = +what.slice(5), b = A.blocks.splice(from, 1)[0];
        A.blocks.splice(at > from ? at - 1 : at, 0, b); changed();
      }
    }
    var lane = el('div', { class: 'lane' + (A.blocks.length ? '' : ' empty'),
      ondragover: function (e) { e.preventDefault(); }, ondrop: function (e) { drop(e, A.blocks.length); } });
    if (!A.blocks.length) add(lane, el('p', { class: 'muted', text: 'Drag blocks here, or click them. Start with what to work on.' }));
    A.blocks.forEach(function (b, i) {
      var spec = blockOf(D, b.kind);
      var param = spec.param === 'file'
        ? el('select', { onchange: function (e) { b.file = e.target.value; changed(); } },
            el('option', { value: '', text: 'the file you point it at' }),
            D.files.map(function (f) { return el('option', { value: f, text: f, selected: b.file === f ? true : null }); }))
        : spec.param === 'lemma' ? el('input', { type: 'text', class: 'mono', value: b.lemma || '', placeholder: 'lemma name',
            oninput: function (e) { b.lemma = e.target.value; }, onchange: changed })
        : spec.param === 'times' ? el('span', null, 'up to ', el('input', { type: 'number', min: '1', max: '20', value: String(b.times || 3), class: 'num',
            onchange: function (e) { b.times = +e.target.value || 3; changed(); } }), ' times')
        : null;
      add(lane, el('div', { class: 'placed ' + spec.group, draggable: 'true',
        ondragstart: function (e) { e.dataTransfer.setData('text/plain', 'move:' + i); e.dataTransfer.effectAllowed = 'move'; },
        ondragover: function (e) { e.preventDefault(); }, ondrop: function (e) { e.stopPropagation(); drop(e, i); } },
        el('span', { class: 'grip', text: '⋮⋮' }), el('span', { class: 'n', text: String(i + 1) }),
        el('div', { class: 'what' }, el('b', { text: spec.title }), param),
        el('button', { type: 'button', class: 'x', 'aria-label': 'Remove ' + spec.title, title: 'Remove',
          onclick: function () { A.blocks.splice(i, 1); changed(); } }, '×')));
    });

    var P = B.preview;
    return [el('h1', { text: A.id || id !== 'new' ? 'Edit an agent' : 'Build an agent' }),
      el('p', { class: 'hint', text: 'Put together what it works on, how, and what it must never do. It runs in Claude Code, in a workspace, behind the gate.' }),
      el('div', { class: 'formrow agentname' },
        el('input', { type: 'text', value: A.name, placeholder: 'Name, e.g. Close the network lemmas', 'aria-label': 'Name of the agent',
                      oninput: function (e) { A.name = e.target.value; }, onchange: changed }),
        el('input', { type: 'text', value: A.description, placeholder: 'One line: what it does', 'aria-label': 'What the agent does',
                      oninput: function (e) { A.description = e.target.value; } })),
      el('div', { class: 'builder' }, palette,
        el('div', { class: 'canvas' }, lane,
          el('div', { class: 'actions' },
            el('button', { type: 'button', class: 'btn primary', disabled: !!B.busy, onclick: function () { save(false); } }, B.busy ? 'Saving…' : 'Save agent'),
            el('a', { class: 'btn quiet', href: '#/agents', onclick: function () { S.builder = null; } }, 'Cancel')),
          B.problem ? el('div', { class: 'banner assume', text: B.problem }) : null,
          el('h3', { text: 'What it will be told' }),
          P && P.instructions ? el('pre', { class: 'code told', text: P.instructions })
            : el('p', { class: 'muted', text: (P && P.problem) || 'Add blocks to see it.' })))];
  }

  function howStep(n, title, text) {
    return el('li', null, el('span', { class: 'n', text: String(n) }), el('b', { text: title }), el('p', { text: text }));
  }

  function workspaceCard(w) {
    var a = S.agents[w.name] || (S.agents[w.name] = { busy: null, check: null, submitted: null, error: null, message: '' });
    var protectedCount = w.changes.filter(function (c) { return c.owner === 'protected'; }).length;
    function call(what, url, body) {
      a.busy = what; a.error = null; render(true);
      return api(url, body).then(function (res) { a.busy = null; return res; },
        function (e) { a.busy = null; a.error = e.message; render(true); throw e; });
    }
    var card = el('section', { class: 'card ws' },
      el('div', { class: 'title' }, el('b', { class: 'mono', text: w.name }),
        el('span', { class: 'spacer' }),
        w.changes.length ? chip(plural(w.changes.length, 'change') + (protectedCount ? ', ' + T(protectedCount + ' need approval') : ''), protectedCount ? 'claim' : '')
          : el('span', { class: 'muted', text: 'no changes yet' })),
      el('div', { class: 'wspath mono', title: w.path, text: w.show }));
    if (w.error) add(card, el('div', { class: 'banner assume', text: w.error }));
    if (w.changes.length) add(card, table(['File', 'Change', 'Owner'], w.changes.map(function (c) {
      return el('tr', null, td(el('span', { class: 'mono', text: c.path })), td(c.kind),
        td(c.owner === 'protected' ? chip('waits for you: ' + c.why, 'assume') : chip('goes straight in', 'kernel')));
    })));

    // What the gate would do, then doing it.
    var acts = el('div', { class: 'formrow' },
      el('button', { type: 'button', class: 'btn small go', disabled: !!a.busy || !w.changes.length,
        title: 'Build the workspace where the agent cannot write and say what submitting would do. Nothing is applied.',
        onclick: function () { call('check', '/api/workspaces/check', { name: w.name }).then(function (res) { a.check = res; render(true); }, function () {}); } },
        a.busy === 'check' ? 'Checking…' : 'Preview'),
      el('input', { type: 'text', value: a.message, placeholder: 'what changed and why, for the reviewer', 'aria-label': 'Message for the reviewer',
                    disabled: !w.changes.length, oninput: function (e) { a.message = e.target.value; } }),
      el('button', { type: 'button', class: 'btn small primary', disabled: !!a.busy || !w.changes.length,
        title: 'Run the gate now, on the agent\'s behalf: what the agent may change is applied, the rest becomes a proposal.',
        onclick: function () { call('submit', '/api/workspaces/submit', { name: w.name, message: a.message }).then(function (res) { a.submitted = res; a.check = null; a.message = ''; loadDetail(); }, function () {}); } },
        a.busy === 'submit' ? 'Submitting…' : 'Submit for the agent'));
    // Nothing to submit: no controls that could not be used.
    if (w.changes.length) add(card, acts);
    if (a.error) add(card, el('div', { class: 'banner assume', text: a.error }));
    if (a.check) add(card, gateNote(a.check.would, a.check));
    if (a.submitted) add(card, gateNote(a.submitted.outcome, a.submitted));

    // Until the agent has done anything, connecting it is the next step:
    // the instructions are open, not behind a fold.
    add(card, fold('mcp|' + w.name, 'Connect an agent to this workspace', function () {
      // Claude Code in three steps; any other client folded below. The agent
      // must start in the workspace, so that the files it writes land there.
      return [el('ol', { class: 'connect' },
          el('li', null, el('div', { text: 'In a terminal, go to the workspace:' }), copyable(null, 'cd ' + shellQuote(w.path))),
          el('li', null, el('div', { text: 'Give Claude Code the proof tools, once:' }), copyable(null, w.mcp.claude)),
          el('li', null, el('div', null, 'Start ', el('code', { text: 'claude' }), ' there and ask it to prove something, for example: ',
            el('i', { text: '"Prove the lemmas marked Admitted, then submit."' })))),
        fold('mcp-other|' + w.name, 'Another MCP client', function () {
          return [copyable('Add this server to its configuration', w.mcp.json), copyable('Or run the server yourself (stdio)', w.mcp.command)];
        })];
    }, !w.changes.length));
    return card;
  }

  function shellQuote(text) { return /^[\w@%+=:,./-]+$/.test(text) ? text : "'" + text.replace(/'/g, "'\\''") + "'"; }

  // A command or a configuration to paste somewhere else, with a Copy button.
  function copyable(label, text) {
    return el('div', { class: 'copyable' }, label ? el('div', { class: 'muted small', text: label }) : null,
      el('pre', { class: 'mono', text: text }),
      el('button', { type: 'button', class: 'btn small quiet', onclick: function (e) {
        var b = e.target;
        if (navigator.clipboard) navigator.clipboard.writeText(text).then(function () { b.textContent = 'Copied'; setTimeout(function () { b.textContent = 'Copy'; }, 1500); });
      } }, 'Copy'));
  }

  // ---- libraries the project needs
  //
  // Found from the sources before anything compiles, so a project that
  // cannot be built says what it lacks instead of one compiler error at a
  // time. An install changes the opam switch, which other projects share:
  // it is always previewed, and offered here only when it adds packages and
  // changes none that are installed. Anything else is a command for the
  // person to run, or not.

  // ---- what to do about a problem
  //
  // A failure is never the end of the page: it comes with the steps a person
  // can take from here, worked out by the server (remedy.py): a button that
  // does it, a place to go, or a command to copy.

  function notify(title, detail) { S.notice = { title: title, detail: detail }; render(true); }
  function noticeBanner() {
    return el('div', { class: 'banner assume notice' }, el('b', { text: S.notice.title }),
      S.notice.detail ? el('pre', { text: S.notice.detail }) : null,
      el('button', { type: 'button', class: 'btn small quiet', onclick: function () { S.notice = null; render(true); } }, 'Dismiss'));
  }
  function rebuild() {
    S.rebuilding = true; render(true);
    var done = function () { S.rebuilding = false; poll(); };
    api('/api/deps/recheck', {}).then(done, function (e) { S.rebuilding = false; notify('A new build could not be started.', e.message); });
  }

  function reopen(name) {
    if (unsavedProof() && !confirm('The proof on the proof desk has steps that are not saved. Reopening in another switch closes it and they are lost. Reopen anyway?')) return;
    S.reopenAsked = name; render(true);
    api('/api/reopen', { switch: name }).then(function (r) {
      S.reopenAsked = null; S.reopening = { switch: name, at: Date.now(), command: r.command }; render(true);
    }, function (e) { S.reopenAsked = null; notify('The page could not be reopened in ' + name + '.', e.message); });
  }
  function reopenButton(name, primary) {
    return el('button', { type: 'button', class: 'btn' + (primary ? ' primary' : ''), disabled: !!S.reopenAsked,
      title: 'Restarts this page with the Rocq and libraries of the opam switch ' + name + '; the address stays the same',
      onclick: function () { reopen(name); } }, S.reopenAsked === name ? 'Reopening…' : 'Reopen in ' + name);
  }
  function reopeningPanel() {
    var r = S.reopening, late = Date.now() - r.at > 60000;
    return el('div', { class: 'boot' },
      working('Reopening ' + (S.state && S.state.project ? S.state.project.name : 'the project') + ' in the opam switch ' + r.switch +
        '. The page reconnects by itself; the first build there compiles the project, which takes as long as building it.'),
      late ? [el('p', { text: 'It has not answered for a minute. It may have stopped while starting; run this in a terminal to start it and see why:' }),
              copyable(null, r.command)] : null);
  }

  var PROBLEM_TITLE = {
    compile: 'The project does not compile', missing: 'The project cannot be compiled: libraries are missing',
    toolchain: 'Rocq or rocq-pacta\'s plugin cannot run here', policy: 'trust.json cannot be used',
    project: 'The project file cannot be read', internal: 'rocq-pacta failed', other: 'The project does not build'
  };

  function problemCard(pr) {
    var card = el('section', { class: 'card problem' });
    add(card, el('div', { class: 'title' }, el('b', { text: PROBLEM_TITLE[pr.kind] || PROBLEM_TITLE.other })));
    if (pr.kind === 'compile') add(card, el('p', { class: 'where' }, el('span', { class: 'mono', text: pr.file }), ', line ' + pr.line + ':'));
    else if (pr.kind === 'missing') add(card, el('p', { class: 'where', text: 'The compiler stopped at the first one it could not find:' }));
    add(card, el('pre', { class: 'code msg', text: pr.message }));
    add(card, el('h3', { text: 'What you can do' }));
    var list = el('ol', { class: 'todo' }), lead = true;
    pr.steps.forEach(function (st) {
      add(list, stepRow(st, pr, lead && st.do === 'reopen'));
      if (st.do === 'reopen') lead = false;
    });
    add(card, list);
    var others = (pr.environments || []).filter(function (e) { return !e.current; });
    if (others.length) add(card, fold('switches', 'The Rocq switches on this machine', function () { return envTable(pr.environments); }));
    return card;
  }

  function stepRow(st, pr, primary) {
    var row = el('li', null), acts = el('div', { class: 'stepacts' });
    if (st.do === 'reopen') {
      add(row, el('div', null, 'Reopen it in the opam switch ', el('b', { class: 'mono', text: st.switch }), ' (Rocq ' + st.rocq + ')' +
        (st.here ? '; this page runs Rocq ' + st.here : '') + '.'));
      add(row, el('div', { class: 'muted small', text: 'Why: ' + st.why + '.' }));
      add(acts, reopenButton(st.switch, primary));
    } else if (st.do === 'source') {
      add(row, el('div', { text: st.text }));
      add(acts, el('a', { class: 'btn', href: '#/prove?file=' + encodeURIComponent(st.file) }, 'Open the file in the proof desk'));
      if (editorHref(st.file, st.line)) add(acts, el('a', { class: 'btn', href: editorHref(st.file, st.line) }, 'Open in your editor ↗'));
    } else if (st.do === 'audit') {
      add(row, el('div', { text: st.text }));
      add(acts, el('a', { class: 'btn', href: '#/audit' }, 'Choose what to audit'));
    } else if (st.do === 'file') {
      add(row, el('div', { text: st.text }));
      add(acts, editorHref(st.file, 1) ? el('a', { class: 'btn', href: editorHref(st.file, 1) }, 'Open ' + st.file + ' ↗')
        : el('span', { class: 'mono small', text: (S.state.project.show || S.state.project.path) + '/' + st.file }));
    } else if (st.do === 'open') {
      add(row, el('div', { text: st.text }));
      add(acts, el('a', { class: 'btn', href: '#/open' }, 'Open another project'));
    } else if (st.do === 'report') {
      add(row, el('div', { text: st.text }));
      add(acts, copyable(null, pr.message));
    } else if (st.do === 'rebuild') {
      add(row, el('div', { text: st.text }));
      add(acts, el('button', { type: 'button', class: 'btn', disabled: !!S.rebuilding, onclick: rebuild }, S.rebuilding ? 'Starting…' : 'Build again'));
    } else if (st.do === 'switches') {
      add(row, el('div', { text: st.text + ' The switches on this machine are listed below.' }));
    } else {
      add(row, el('div', { text: st.text }));
    }
    if (acts.firstChild) add(row, acts);
    return row;
  }

  function envTable(envs) {
    return el('div', { class: 'envlist' }, envs.map(function (e) {
      var state = !e.runs ? 'rocq-pacta cannot run here: ' + e.why_not
        : e.missing.length ? 'lacks ' + e.missing.join(', ') : 'has every library the project loads';
      return el('div', { class: 'envrow' },
        el('div', null, el('b', { class: 'mono', text: e.switch }), el('span', { class: 'muted', text: '  Rocq ' + (e.rocq || '?') + (e.current ? ' · this page runs here' : '') })),
        el('div', { class: 'small' + (e.runs && !e.missing.length ? '' : ' muted'), text: state }),
        e.evidence.length ? el('div', { class: 'small muted', text: e.evidence.join('; ') }) : null,
        e.runs && !e.current ? el('div', null, reopenButton(e.switch, false)) : null);
    }));
  }

  // The switches, for a card that has no build problem to carry them (a
  // project not set up is never built): asked for once per project.
  function knownEnvs() {
    var b = S.state.build, path = S.state.project.path;
    if (b.problem && b.problem.environments) return b.problem.environments;
    if (S.envs && S.envs.for === path) return S.envs.list;
    if (!S.envsAsking) {
      S.envsAsking = true;
      api('/api/environments').then(function (r) { S.envsAsking = false; S.envs = { for: path, list: r.environments }; render(); },
        function () { S.envsAsking = false; S.envs = { for: path, list: [] }; });
    }
    return null;
  }

  function installing() {
    var inst = S.state && S.state.install;
    return !!inst && (inst.status === 'checking' || inst.status === 'running');
  }
  function lacking() {
    return !!(S.deps && S.deps.data && S.deps.data.missing.length);
  }
  // How long ago something started, in minutes: "just now", "3 min ago".
  function since(iso) {
    var s = iso ? (Date.now() - new Date(iso).getTime()) / 1000 : 0;
    return s < 45 ? 'just now' : duration(s) + ' ago';
  }
  // Something under way: a spinner beside one line of what it is doing.
  function working(text) {
    return el('div', { class: 'working' }, el('span', { class: 'spin' }), el('span', { text: text.replace(/^ /, '') }));
  }
  function pkgWords(names) {
    return names.length <= 3 ? names.join(', ') : names.slice(0, 2).join(', ') + ' and ' + (names.length - 2) + ' more';
  }

  function depsPanel() {
    var st = S.state, key = st.stamp;
    if (!S.deps || S.deps.key !== key) {
      if (!S.depsLoading) {
        S.depsLoading = true;
        api('/api/deps').then(function (d) { S.depsLoading = false; S.deps = { key: key, data: d }; render(); },
          function () { S.depsLoading = false; S.deps = { key: key, data: null }; });
      }
      if (!S.deps) return null;
    }
    var d = S.deps.data, inst = st.install || { status: 'idle' }, b = st.build;
    if (!d) return null;
    var tc = d.toolchain && d.toolchain.ok === false ? d.toolchain : null;
    var busy = installing();
    // What came of an install stays until it is put away, or until another starts.
    var outcome = (inst.status === 'done' || inst.status === 'failed') && S.depsSeen !== inst.started_at;
    if (!d.missing.length && !tc && !busy && !outcome) return null;
    var pick = S.depsPick || (S.depsPick = {});
    d.suggested.forEach(function (n) { if (!(n in pick)) pick[n] = true; });
    var chosen = d.suggested.filter(function (n) { return pick[n]; });
    var where = d.switch ? ' the opam switch ' + d.switch : ' this opam switch';

    var card = el('section', { class: 'card deps' + (busy ? ' busy' : !d.missing.length && !tc && inst.status === 'done' ? ' good' : '') });
    var title = busy ? 'Installing the missing libraries'
      : d.missing.length ? 'Libraries this project needs'
      : tc ? 'This Rocq is not the one the project asks for'
      : inst.status === 'failed' ? 'The install did not finish' : 'The missing libraries are installed';
    add(card, el('div', { class: 'title' }, el('b', { text: title })));
    if (tc) add(card, el('div', { class: 'banner assume' },
      'The project asks for ', el('span', { class: 'mono', text: tc.package + ' ' + tc.wanted }), '; this switch has ',
      el('b', { class: 'mono', text: tc.have }), '. Installing libraries will not change that: open the project from an opam switch with a matching Rocq.'));

    // ---- an install under way: what it is doing now, and nothing older
    if (busy) {
      var names = inst.packages || [];
      if (inst.status === 'checking') {
        add(card, working(
          ' Asking opam once more what installing ' + pkgWords(names) + ' would change in' + where +
          '. Nothing is installed until it says only new packages are added.'));
      } else {
        var also = (inst.actions || []).map(function (a) { return a.name; }).filter(function (n) { return names.indexOf(n) < 0; });
        add(card, working(
          ' Installing ' + pkgWords(names) + (also.length ? ' (with ' + pkgWords(also) + ', which ' + (also.length === 1 ? 'it needs' : 'they need') + ')' : '') +
          ' into' + where + ' · started ' + since(inst.started_at) + '.'));
        add(card, el('p', { class: 'hint', text: 'Compiling a library can take several minutes; this page follows it, and looks at the project again as soon as the install is done.' }));
        if (inst.lines.length) add(card, el('pre', { class: 'code log', text: inst.lines.join('\n') }));
      }
      return card;
    }

    // ---- what came of the last install
    if (outcome) {
      var put = el('button', { type: 'button', class: 'btn small quiet', onclick: function () { S.depsSeen = inst.started_at; render(true); } }, 'Dismiss');
      var did = 'Installed ' + pkgWords(inst.packages) + ' into' + (inst.switch ? ' the opam switch ' + inst.switch : where) + '. ';
      var them = inst.packages.length === 1 ? 'it' : 'them';
      if (inst.status === 'failed') {
        var retry = el('button', { type: 'button', class: 'btn', disabled: !!S.depsStarting, onclick: function () {
          S.depsStarting = true; S.depsSeen = null; render(true);
          api('/api/deps/install', { packages: inst.packages }).then(function () { S.depsStarting = false; poll(); },
            function (e) { S.depsStarting = false; notify('The install could not start again.', e.message); });
        } }, S.depsStarting ? 'Starting…' : 'Try again');
        add(card, el('div', { class: 'banner assume' },
          'opam stopped' + (inst.code != null ? ' (exit ' + inst.code + ')' : '') + ' while installing ' + pkgWords(inst.packages) +
          '. This page changed nothing else. The end of what opam said:',
          el('pre', { text: (inst.error ? inst.error + '\n' : '') + inst.lines.join('\n') }),
          el('p', { text: 'A download that failed often works the second time. If it fails the same way, run the install in a terminal, where opam says more, then press Check again:' }),
          copyable(null, 'opam install' + (inst.switch ? ' --switch=' + inst.switch : '') + ' ' + inst.packages.join(' ')),
          el('div', { class: 'formrow' }, retry, put)));
      } else if (d.missing.length) {
        add(card, el('div', { class: 'banner assume' }, did + T(d.missing.length === 1 ? 'The sources still load 1 library that is not installed:'
          : 'The sources still load ' + d.missing.length + ' libraries that are not installed:'), put));
      } else if (b.status === 'building') {
        add(card, el('div', { class: 'banner info' }, el('span', { class: 'spin' }),
          ' ' + did + 'Every library the sources load is there now. Building the project with ' + them + ': ' + stageText(b.progress, true)));
      } else if (b.status === 'error') {
        add(card, el('div', { class: 'banner assume' }, did + 'Every library the sources load is there now, but the project still does not build, for another reason: the compiler\'s message is below.', put));
      } else {
        // A project that is not set up is not compiled: say only what is known.
        add(card, el('div', { class: 'banner kernel' }, did + (st.project.configured ? 'The project builds with ' + them + '.'
          : 'Every library the sources load is installed now.'), put));
      }
    }
    if (!d.missing.length) return card;

    // ---- what is missing, and what would provide it
    add(card, el('p', { class: 'hint', text: T(d.missing.length === 1
      ? 'The sources load 1 library that is not installed in' + where + '. The project cannot be compiled until it is.'
      : 'The sources load ' + d.missing.length + ' libraries that are not installed in' + where + '. The project cannot be compiled until they are.') }));
    add(card, el('div', { class: 'deplist' }, d.missing.map(function (g) {
      return el('div', { class: 'dep' },
        el('div', { class: 'deplib' }, el('b', { class: 'mono', text: g.library }),
          el('span', { class: 'muted small', text: ' loaded by ' + g.files.slice(0, 2).join(', ') + (g.files.length > 2 ? ' and ' + (g.files.length - 2) + ' more' : '') })),
        el('div', { class: 'depmods mono small muted', text: g.modules.slice(0, 6).join('  ') + (g.modules.length > 6 ? '  …' : '') }),
        g.packages.length ? el('div', { class: 'deppkgs' }, g.packages.map(function (pkg) {
          return el('label', { class: 'check' },
            el('input', { type: 'checkbox', checked: !!pick[pkg.name],
                          onchange: function (e) { pick[pkg.name] = e.target.checked; render(true); } }),
            el('span', null, el('span', { class: 'mono', text: pkg.name }),
              pkg.constraint ? el('span', { class: 'muted mono small', text: ' ' + pkg.constraint }) : null,
              el('span', { class: 'muted small', text: pkg.source === 'project' ? '  · the project\'s opam file names it' : '  · from the opam repository' })));
        })) : el('div', { class: 'muted small', text: 'No opam package installs it. Install it by hand, or put its sources in the project and list them in the project file.' }));
    })));

    // ---- or a switch that has them already
    var envs = knownEnvs();
    var full = (envs || []).filter(function (e) { return !e.current && e.runs && !e.missing.length; });
    if (full.length) add(card, el('div', { class: 'alt' },
      el('span', { text: 'Or, without installing anything: ' + (full.length === 1 ? 'the opam switch ' : 'the opam switches ') }),
      full.slice(0, 3).map(function (e, i) { return [i ? ', ' : '', el('b', { class: 'mono', text: e.switch }), ' (Rocq ' + e.rocq + ')']; }),
      el('span', { text: (full.length === 1 ? ' has' : ' have') + ' every library the project loads.' }),
      el('div', { class: 'stepacts' }, full.slice(0, 3).map(function (e) { return reopenButton(e.switch, false); }))));

    // ---- installing: opam is asked what it would do as soon as the card
    // shows, so that the one button is Install when that is safe.
    var acts = el('div', { class: 'formrow' }), box = null;
    var planKey = (d.switch || '') + '|' + chosen.slice().sort().join(' ');
    var plan = S.depsPlan && S.depsPlan.key === planKey ? S.depsPlan.data : null;
    if (d.opam && chosen.length && !plan && S.depsAsking !== planKey) {
      S.depsAsking = planKey;
      api('/api/deps/plan', { packages: chosen }).then(function (r) {
        S.depsPlan = { key: planKey, data: r }; if (S.depsAsking === planKey) S.depsAsking = null; render(true);
      }, function (e) {
        S.depsPlan = { key: planKey, data: { error: e.message, actions: [], pure: false } }; if (S.depsAsking === planKey) S.depsAsking = null; render(true);
      });
    }
    if (!d.opam) {
      add(card, el('p', { class: 'hint', text: 'opam is not available to this page, so it cannot install anything. Install the libraries yourself, then press Check again.' }));
    } else if (!chosen.length) {
      add(card, el('p', { class: 'hint', text: d.suggested.length ? 'Choose at least one package to install.' : 'No opam package is known to provide what is missing.' }));
    } else if (!plan) {
      add(card, working(
        ' Asking opam what installing ' + pkgWords(chosen) + ' would change in' + where + '. Nothing is installed yet; this takes about ten seconds.'));
    } else {
      var changes = plan.actions.filter(function (a) { return a.kind !== 'install'; });
      box = el('div', { class: 'plan' });
      if (plan.error) add(box, el('div', { class: 'banner assume' }, 'opam cannot install ' + (chosen.length === 1 ? 'it' : 'these') + ' as things are:', el('pre', { text: plan.error }),
        el('p', { text: 'Often opam\'s package lists are old: update them, then press Check again. If opam still refuses, the versions this switch has may not fit the package; a switch that already has the libraries is the other way (below, when there is one).' }),
        copyable(null, 'opam update')));
      else if (plan.pure) add(box, el('p', { class: 'hint', text: 'opam would only add new packages; nothing installed now changes:' }));
      if (plan.actions.length) add(box, el('div', { class: 'planlist' }, plan.actions.map(function (a) {
        return el('div', { class: 'planrow' }, chip(a.kind, a.kind === 'install' ? 'kernel' : 'assume'),
          el('span', { class: 'mono', text: a.name }), el('span', { class: 'muted mono small', text: a.version + (a.to ? ' → ' + a.to : '') }));
      })));
      if (!plan.error && !plan.pure && changes.length) {
        add(box, el('div', { class: 'banner assume' }, 'This would ' + changes.map(function (a) { return a.kind + ' ' + a.name; }).join(', ') +
          ': packages already installed, which other projects on this switch may use. The page does not do that. If you mean to, run it yourself:'));
        add(box, copyable(null, plan.command));
      }
      if (plan.pure) {
        var n = plan.actions.length;
        add(acts, el('button', { type: 'button', class: 'btn primary', disabled: !!S.depsStarting,
          title: 'Runs ' + plan.command,
          onclick: function () {
            S.depsStarting = true; S.depsSeen = null; render(true);
            api('/api/deps/install', { packages: plan.packages }).then(function () { S.depsStarting = false; S.depsPlan = null; poll(); },
              function (e) { S.depsStarting = false; S.depsPlan = { key: planKey, data: { error: e.message, actions: [], pure: false } }; render(true); });
          } }, S.depsStarting ? 'Starting the install…' : n === 1 ? 'Install ' + plan.actions[0].name : 'Install ' + plural(n, 'package')));
      }
    }
    if (box) add(card, box);
    add(acts, el('button', { type: 'button', class: 'btn', disabled: !!S.depsRechecking,
      title: 'Look for the libraries again, after installing them yourself',
      onclick: function () {
        S.depsRechecking = true; S.depsPlan = null; render(true);
        var done = function () { S.depsRechecking = false; poll(); };
        api('/api/deps/recheck', {}).then(done, done);
      } }, S.depsRechecking ? 'Checking…' : 'Check again'));
    add(card, acts);
    // Shown once: a plan the page will not run already gives the command.
    var shown = plan && !plan.error && !plan.pure && plan.actions.some(function (a) { return a.kind !== 'install'; });
    if (chosen.length && !shown) {
      var command = 'opam install' + (d.switch ? ' --switch=' + d.switch : '') + ' ' + chosen.join(' ');
      add(card, fold('depscmd', 'Install it yourself', function () {
        return [el('p', { class: 'hint', text: 'In a terminal. Then press Check again.' }), copyable(null, command)];
      }));
    }
    return card;
  }

  // What the gate did, or would do, in one line, then why.
  function gateNote(outcome, r) {
    var text = {
      applied: r.outcome ? 'Applied to the project.' : 'Submitting would apply these changes to the project.',
      proposal: r.outcome ? 'Not applied: proposal ' + r.proposal + ' waits for a person.' : 'Submitting would create a proposal for a person to approve.',
      nothing: 'Nothing to submit: the workspace matches the project.',
      rejected: r.outcome ? 'Rejected: nothing was applied.' : 'Submitting would be rejected.'
    }[outcome] || outcome;
    var tone = outcome === 'applied' ? 'kernel' : outcome === 'rejected' ? 'assume' : outcome === 'proposal' ? 'claim' : 'info';
    return el('div', { class: 'banner ' + tone }, el('b', { text: text }),
      r.error ? el('pre', { text: r.error }) : null,
      r.reasons && r.reasons.length ? el('ul', null, r.reasons.map(function (x) { return el('li', { text: x }); })) : null,
      r.impact && r.impact.length ? el('ul', null, r.impact.map(function (i) {
        return el('li', null, el('span', { class: 'mono', text: shortName(i.theorem) }), ': ',
          i.gone ? 'no longer audited' : i.changed ? (i.signed_before ? 'its trust base changes and the sign-off would no longer hold' : 'its trust base changes')
            : 'trust base unchanged', i.errors.length ? ' · ' + i.errors[0] : '');
      })) : null,
      r.proposal && r.outcome === 'proposal' ? el('a', { href: '#/proposal/' + encodeURIComponent(r.proposal) }, 'Open the proposal →') : null);
  }

  // ------------------------------------------------------------- activity

  function summary(e) {
    var d = e.data || {};
    if (e.event === 'tool_call') return d.tool + (d.is_error ? '  failed' : '  ok') + (d.seconds !== undefined ? '  ' + d.seconds + 's' : '');
    if (e.event === 'submit') return ({ applied: 'applied', proposal: 'proposal ' + (d.proposal || ''), rejected: 'rejected', nothing: 'no changes' })[d.outcome] || d.outcome;
    if (e.event === 'signoff') return shortName(d.theorem || '') + ' · ' + (d.reviewer || '');
    if (e.event === 'proposal_approved' || e.event === 'proposal_rejected') return (d.proposal || '') + ' · ' + (d.reviewer || '');
    if (e.event === 'session_start') return (d.client || 'unknown client') + ' · workspace ' + (d.workspace || '?');
    if (e.event === 'workspace_created') return d.workspace || '';
    if (e.event === 'verify') return d.ok ? 'passed' : 'failed';
    if (e.event === 'case_answered') return shortName(d.example || '') + ' · ' + ({ agree: 'agrees with the spec', differ: 'differs from the spec', unclear: 'could not tell' })[d.verdict] + (d.reviewer ? ' · ' + d.reviewer : '');
    if (e.event === 'words_drafted') return (d.name || '') + ' · ' + (d.file || '') + (d.compiles ? '' : ' · does not compile');
    if (e.event === 'words_added') return (d.name || '') + ' · ' + (d.file || '') + ':' + (d.line || '');
    if (e.event === 'words_planned' || e.event === 'words_plan_added') return (d.name || '') + ' · ' + (d.file || '') + (d.linked ? '' : ' · outline not checked');
    if (e.event === 'words_proof') return plural(d.steps || 0, 'step');
    if (e.event === 'case_answer_withdrawn') return 'an answer was taken back';
    if (e.event === 'policy_created') return 'audits ' + (d.theorems || []).map(shortName).join(', ');
    if (e.event === 'policy_changed') return [(d.added || []).length ? 'now audits ' + d.added.map(shortName).join(', ') : '',
      (d.removed || []).length ? 'no longer audits ' + d.removed.map(shortName).join(', ') : ''].filter(Boolean).join(' · ');
    if (e.event === 'proof_saved') return (d.lemma || '') + ' · ' + (d.file || '') + ' · ' + plural(d.steps || 0, 'step');
    // `ran` is this run; the two counts are the totals after it.
    if (e.event === 'mutation_run') return plural(d.ran || 0, 'small change') + ' tried · so far ' + (d.noticed || 0) + ' noticed, ' + (d.unnoticed || 0) + ' unnoticed';
    return '';
  }

  function activityPage(A) {
    if (!A) return el('p', { class: 'muted', text: 'Loading…' });
    var out = [el('h1', { text: 'Activity' }), el('p', { class: 'hint', text: 'Every tool call, submit, decision and sign-off, newest first. ' + plural(A.total, 'event') + ' in total.' })];
    out.push(el('h2', { text: 'Agent sessions' }));
    out.push(table(['Session', 'Client', 'Workspace', 'From – to', 'Tool calls', 'Submits'], A.sessions.map(function (s) {
      return el('tr', null, td(s.session, 'mono'), td(s.client || '—'), td(s.workspace || '—', 'mono'),
        td(when(s.first) + ' – ' + (s.ended ? when(s.last).slice(11) : 'running')),
        td(s.calls + (s.errors ? ', ' + s.errors + ' failed' : '')), td(s.submits.join(', ') || '—'));
    }), 'No agent has connected over MCP yet.'));

    out.push(el('h2', { text: 'Events' }));
    var rows = [];
    A.entries.forEach(function (e) {
      var id = 'event:' + e.seq, openRow = S.opened[id];
      rows.push(el('tr', { class: 'clickable', onclick: function () { S.opened[id] = !S.opened[id]; render(); } },
        td(String(e.seq), 'mono'), td(when(e.ts)), td(chip(e.actor, ACTOR_TONE[e.actor])),
        td(EVENT[e.event] || e.event), td(el('span', { class: 'mono', text: summary(e) })), td(e.session || '—', 'mono')));
      if (openRow) rows.push(el('tr', null, el('td', { colspan: '6' }, el('pre', { class: 'code', text: JSON.stringify(e.data, null, 2) }))));
    });
    out.push(table(['#', 'When', 'Who', 'Event', 'Summary', 'Session'], rows, 'No events yet.'));
    return out;
  }

  // ------------------------------------------------------------ proof desk
  //
  // A script with a cursor. Steps above the cursor have been run; steps below
  // are waiting. Every step that ran keeps its proof state, so moving the
  // cursor back is instant, and trying something else from an earlier point
  // costs one round trip.


  function proofMatches(O) {
    var q = (S.form.filter || '').trim().toLowerCase(), all = [];
    O.files.forEach(function (f) {
      f.proofs.forEach(function (p) {
        if (S.form.unprovedOnly && p.status === 'proved') return;
        if (q && (p.name + ' ' + f.file + ' ' + f.module).toLowerCase().indexOf(q) < 0) return;
        all.push({ f: f, p: p });
      });
    });
    var order = { admitted: 0, open: 0, proved: 1 };
    all.sort(function (a, b) {
      return order[a.p.status] - order[b.p.status] || (a.f.file < b.f.file ? -1 : a.f.file > b.f.file ? 1 : a.p.line - b.p.line);
    });
    return all;
  }
  // The proofs as the project keeps them: folders, then files, then the
  // proofs in the order they are written. Only what is open is drawn, so a
  // project of thousands of proofs is a few rows until someone looks inside.
  // A folder with one folder in it and nothing else is shown as one row
  // (theories/analysis/facts), not three clicks. Unfinished proofs are also
  // listed at the top: they are what the desk is mostly for.
  function proofList(O) {
    var all = proofMatches(O), q = (S.form.filter || '').trim(), narrowed = !!q || !!S.form.unprovedOnly;
    var open = S.proofOpen = S.proofOpen || {};
    var total = 0, todo = 0;
    O.files.forEach(function (f) { f.proofs.forEach(function (p) { total++; if (p.status !== 'proved') todo++; }); });
    var node = el('div', { id: 'proof-list' });
    add(node, el('p', { class: 'hint' }, plural(total, 'proof') + ' in ' + plural(O.files.length, 'file') + '. ',
      todo ? el('span', { class: 'bad', text: todo + ' unfinished.' }) : el('span', { text: 'All finished.' }),
      narrowed ? ' ' + all.length + (all.length === 1 ? ' match' : ' matches') + (all.length ? '; Enter opens the first.' : '.') : ''));

    // What needs work, first.
    var unfinished = all.filter(function (e) { return e.p.status !== 'proved'; });
    if (unfinished.length && !narrowed) {
      var shown = unfinished.slice(0, 8);
      add(node, el('section', { class: 'card todo-proofs' },
        el('div', { class: 'title' }, el('b', { text: 'Unfinished' }), el('span', { class: 'muted', text: plural(unfinished.length, 'proof') })),
        shown.map(function (e) { return proofRow(e.f, e.p, true); }),
        unfinished.length > shown.length ? el('button', { type: 'button', class: 'linkish small', onclick: function () {
          S.form.unprovedOnly = true; render(true); } }, 'Show all ' + unfinished.length) : null));
    }

    // The tree, built from the files that match.
    var root = { name: '', dirs: {}, files: [], total: 0, todo: 0 };
    var byFile = {};
    all.forEach(function (e) { (byFile[e.f.file] = byFile[e.f.file] || { f: e.f, proofs: [] }).proofs.push(e.p); });
    Object.keys(byFile).sort().forEach(function (path) {
      var parts = path.split('/'), at = root, entry = byFile[path];
      var t = entry.proofs.length, u = entry.proofs.filter(function (p) { return p.status !== 'proved'; }).length;
      root.total += t; root.todo += u;
      parts.slice(0, -1).forEach(function (d) {
        at = at.dirs[d] = at.dirs[d] || { name: d, dirs: {}, files: [], total: 0, todo: 0 };
        at.total += t; at.todo += u;
      });
      at.files.push({ name: parts[parts.length - 1], path: path, f: entry.f, proofs: entry.proofs, total: t, todo: u });
    });
    function squash(d) {       // a/b/c when a and b hold nothing but the next folder
      var keys = Object.keys(d.dirs);
      while (keys.length === 1 && !d.files.length && d.name) {
        var only = d.dirs[keys[0]];
        d = { name: d.name + '/' + only.name, dirs: only.dirs, files: only.files, total: only.total, todo: only.todo };
        keys = Object.keys(d.dirs);
      }
      return d;
    }
    function bar(t, u) {
      var b = el('span', { class: 'pbar', title: (t - u) + ' of ' + t + ' finished' }, el('span', { class: 'done' }));
      b.firstChild.style.width = (t ? 100 * (t - u) / t : 100) + '%';
      return b;
    }
    function counts(t, u) {
      return el('span', { class: 'counts' }, bar(t, u), el('span', { class: 'muted', text: plural(t, 'proof') }),
        u ? el('span', { class: 'bad', text: u + ' unfinished' }) : null);
    }
    var list = el('div', { class: 'ptree', role: 'tree' });
    var firstLevel = true;
    function folder(d, path, depth) {
      d = squash(d);
      var key = 'd:' + path + d.name, isOpen = narrowed || (key in open ? open[key] : depth === 0 && firstLevel);
      add(list, el('div', { class: 'prow dir' + (isOpen ? ' open' : ''), role: 'treeitem', 'aria-expanded': isOpen ? 'true' : 'false', tabindex: '0',
        onclick: function () { open[key] = !isOpen; drawProofList(); },
        onkeydown: function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open[key] = !isOpen; drawProofList(); } } },
        caret(isOpen), icon('folder'), el('span', { class: 'pname', translate: 'no', text: d.name + '/' }), counts(d.total, d.todo)));
      indent(list.lastChild, depth);
      if (isOpen) children(d, path + d.name + '/', depth + 1);
    }
    function children(d, path, depth) {
      Object.keys(d.dirs).sort().forEach(function (k) { folder(d.dirs[k], path, depth); });
      d.files.forEach(function (fl) {
        var key = 'f:' + fl.path, here = route().file === fl.path;
        var isOpen = (narrowed && q) || here || !!open[key];
        add(list, el('div', { class: 'prow file' + (isOpen ? ' open' : '') + (here ? ' here' : ''), role: 'treeitem', 'aria-expanded': isOpen ? 'true' : 'false', tabindex: '0',
          title: fl.f.module,
          onclick: function () { open[key] = !isOpen; drawProofList(); },
          onkeydown: function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open[key] = !isOpen; drawProofList(); } } },
          caret(isOpen), icon('file'), el('span', { class: 'pname mono', text: fl.name }), counts(fl.total, fl.todo)));
        indent(list.lastChild, depth);
        if (isOpen) fl.proofs.slice().sort(function (a, b) { return a.line - b.line; }).forEach(function (p) {
          add(list, indent(proofRow(fl.f, p, false), depth + 2));
        });
      });
    }
    if (!all.length) add(list, el('div', { class: 'empty', text: 'Nothing matches.' }));
    else { children(root, '', 0); }
    add(node, el('div', { class: 'treebar' },
      el('button', { type: 'button', class: 'linkish small', onclick: function () { setAll(root, true); } }, 'Open all folders'),
      el('button', { type: 'button', class: 'linkish small', onclick: function () { S.proofOpen = {}; Object.keys(root.dirs).forEach(function (k) { S.proofOpen['d:' + squash(root.dirs[k]).name] = false; }); drawProofList(); } }, 'Close all')));
    add(node, list);
    function setAll(d, on) {
      (function walk(x, path) {
        Object.keys(x.dirs).forEach(function (k) { var y = squash(x.dirs[k]); open['d:' + path + y.name] = on; walk(y, path + y.name + '/'); });
      })(d, '');
      drawProofList();
    }
    return node;
  }

  function indent(node, depth) { node.style.paddingLeft = (12 + depth * 20) + 'px'; return node; }
  function caret(isOpen) { var c = icon('chev'); c.setAttribute('class', 'ico caret' + (isOpen ? ' open' : '')); return c; }

  // One proof: where it is, what it is, how far it got. A click opens it on the desk.
  function proofRow(f, p, withFile) {
    var go = function () { location.hash = proveHref(f.file, p.name); };
    var ok = p.status === 'proved';
    return el('div', { class: 'prow proof' + (ok ? '' : ' todo'), role: 'treeitem', tabindex: '0',
      onclick: go, onkeydown: function (e) { if (e.key === 'Enter') go(); } },
      el('span', { class: 'dot ' + (ok ? 'kernel' : 'assume') }),
      el('a', { class: 'pname mono', href: proveHref(f.file, p.name), text: p.name, onclick: function (e) { e.stopPropagation(); } }),
      withFile ? el('span', { class: 'muted mono small', text: f.file + ':' + p.line }) : el('span', { class: 'muted small', text: p.kind + ' · line ' + p.line }),
      el('span', { class: 'spacer' }),
      ok ? el('span', { class: 'muted small', text: plural(p.steps, 'step') }) : chip(PROOF_STATUS[p.status] || p.status, 'assume'));
  }
  function drawProofList() {
    var old = document.getElementById('proof-list');
    if (old && old.parentNode && S.detail) old.parentNode.replaceChild(proofList(S.detail), old);
  }

  function proofsPage(O) {
    if (!O) return el('p', { class: 'muted', text: 'Loading…' });
    return [el('h1', { text: 'Proof desk' }),
      el('p', { class: 'hint', text: 'Pick a proof to write or repair by hand. The script already in the file is replayed up to the first step that fails.' }),
      el('div', { class: 'filter' },
        el('input', { type: 'search', id: 'proof-filter', 'aria-label': 'Filter proofs', placeholder: 'Filter by name, file or module   /', value: S.form.filter || '',
                      oninput: function (e) { S.form.filter = e.target.value; drawProofList(); },
                      onkeydown: function (e) {
                        if (e.key !== 'Enter' || !S.detail) return;
                        var first = proofMatches(S.detail)[0];
                        if (first) { e.preventDefault(); e.target.blur(); location.hash = proveHref(first.f.file, first.p.name); }
                      } }),
        el('label', { class: 'check inline' }, el('input', { type: 'checkbox', checked: !!S.form.unprovedOnly,
          onchange: function (e) { S.form.unprovedOnly = e.target.checked; drawProofList(); } }), 'unproved only')),
      proofList(O)];
  }

  function P() { return S.prove; }
  // The proof as it stands on the desk: steps run, the step taken into the
  // box to be worked on, then steps waiting.
  function script(p) {
    var held = p.taken && (p.input || '').trim() ? [p.input.trim()] : [];
    return p.steps.map(function (s) { return s.text.trim(); }).concat(held, p.pending.map(function (s) { return s.trim(); })).join('\n');
  }
  // Steps a person has changed and not saved to the file.
  function unsavedProof() {
    var p = S.prove;
    return !!(p && p.steps && p.opened !== undefined && !p.saved && script(p) !== p.opened);
  }
  function cur() { var p = P(); return p.steps.length ? p.steps[p.steps.length - 1] : p.base; }
  function parentOf() { var p = P(); return p.steps.length > 1 ? p.steps[p.steps.length - 2] : p.steps.length === 1 ? p.base : null; }
  // "No more goals, but there are some goals you gave up" is not a finished proof.
  // Nor is "No more goals" inside a brace that is still open: Qed is refused there.
  function goalsDone(at) { return at.goals !== null && /^No more goals\.\s*$/.test(at.goals); }
  function complete(at) { return goalsDone(at) && !(at.braces > 0); }
  // When a bullet is done Rocq says which one comes next; so can we.
  function nextBullet(at) {
    var m = /Focus next goal with bullet ([-+*]+)\./.exec(at.goals || '');
    if (m) return m[1] + ' ';
    if (goalsDone(at) && at.braces > 0) return '}';
    return /Try unfocusing with "}"/.test(at.goals || '') ? '}' : null;
  }
  function loadContext(p) {
    api('/api/proof/context?file=' + encodeURIComponent(p.file) + '&lemma=' + encodeURIComponent(p.lemma)).then(function (c) {
      if (S.prove !== p) return;
      p.ctx = c;
      drawEnv();
      var old = document.getElementById('prove-context');
      if (old && old.parentNode) old.parentNode.replaceChild(contextNode(), old);
    }, function () { /* context is a help, not a requirement */ });
  }

  function openProof(file, lemma) {
    var key = file + '\n' + lemma;
    if (S.prove && S.prove.key === key && !S.prove.failed) { redraw(); return; }
    var p = S.prove = { key: key, file: file, lemma: lemma, loading: true, failed: null, info: null, base: null,
                        steps: [], pending: [], input: '', history: [], hist: -1, output: null,
                        sugg: { forState: null, items: [], running: false, done: true }, busy: false, saved: null,
                        ctx: null, ctxOpen: false, prefill: '',
                        taken: false,     // the box holds a step lifted out of the waiting list
                        running: false, stop: false };
    render(true);
    loadContext(p);
    api('/api/proof/open', { file: file, lemma: lemma }).then(function (r) {
      if (S.prove !== p) return;
      p.loading = false; p.info = r;
      p.base = { state: r.state, goals: r.goals, count: r.count };
      p.steps = r.steps; p.pending = r.pending;
      p.opened = script(p);     // what the file says: anything else is not saved yet
      if (r.error) {
        p.output = { kind: 'error', title: 'The script in the file stops working here', text: r.error.message };
        p.input = p.pending.shift(); p.taken = true;
      }
      afterMove(); redraw();
    }, function (e) {
      if (S.prove !== p) return;
      p.loading = false; p.failed = e.message; render(true);
    });
  }

  function focusInput() {
    var ta = document.getElementById('prove-input');
    if (!ta) return;
    ta.focus();
    var n = ta.value.length;
    try { ta.setSelectionRange(n, n); } catch (e) { /* not focusable yet */ }
    var here = document.getElementById('prove-cursor');
    if (here && here.scrollIntoView) here.scrollIntoView({ block: 'nearest' });
  }
  function redraw() { if (route().page !== 'prove') return; render(true); focusInput(); }

  function suggNode() {
    var p = P(), at = cur();
    var node = el('div', { class: 'sugg', id: 'prove-sugg' });
    if (!S.suggest || !at.count) return node;
    p.sugg.items.forEach(function (s, i) {
      node.appendChild(el('button', { type: 'button', class: 'chip kernel', title: 'Use it', onclick: function () { adopt(s); } },
        s.tactic + ' closes this goal' + (i === 0 ? '  ⇥' : '')));
    });
    if (p.sugg.running) add(node, el('span', { class: 'muted' }, el('span', { class: 'spin' }), ' trying closers…'));
    else if (!p.sugg.items.length && p.sugg.done) add(node, el('span', { class: 'muted', text: 'none of ' + CLOSERS.join(', ') + ' closes it' }));
    return node;
  }
  // Suggestions arrive while someone is typing: update that strip alone.
  function drawSugg() {
    var old = document.getElementById('prove-sugg');
    if (old && old.parentNode) old.parentNode.replaceChild(suggNode(), old);
  }

  // Called whenever the cursor lands on a different state.
  function afterMove() {
    var p = P(), at = cur();
    if (p.input === p.prefill) p.input = '';
    p.prefill = '';
    var bullet = nextBullet(at);
    if (bullet && !p.input && !p.pending.length) { p.input = bullet; p.prefill = bullet; }
    p.sugg = { forState: at.state, items: [], running: false, done: false };
    if (!S.suggest || !at.count) { p.sugg.done = true; return; }
    var id = at.state, before = at.count, candidates = CLOSERS.slice();
    p.sugg.running = true;
    (function next() {
      if (S.prove !== p || cur().state !== id || p.sugg.forState !== id) return;
      if (p.busy) { p.sugg.running = false; drawSugg(); return; }   // the person's step comes first
      if (!candidates.length) { p.sugg.running = false; p.sugg.done = true; drawSugg(); return; }
      var tactic = candidates.shift() + '.';
      api('/api/proof/step', { state: id, text: tactic, timeout: 1 }).then(function (r) {
        if (S.prove !== p || cur().state !== id) return;
        var st = r.steps[0];
        if (st && !r.error && st.count !== null && st.count < before) {
          p.sugg.items.push({ tactic: tactic, step: st });
          drawSugg();
        }
      }, function () { /* a closer that does not apply is not news */ }).then(next);
    })();
  }

  function consume(step) {
    var p = P();
    p.steps.push(step);
    if (p.pending.length && p.pending[0].trim() === step.text.trim()) p.pending.shift();
    p.saved = null;
  }

  // What is written in the box. `after`, if given, is called once all of it
  // has run as steps, and answers whether a longer move goes on from there.
  function run(text, after) {
    var p = P();
    text = (text || '').trim();
    if (!text || p.busy || p.loading) return;
    if (/^(Qed|Defined)\s*\.?$/.test(text)) { p.input = ''; p.running = false; saveProof(); return; }
    p.busy = true;
    if (p.history[p.history.length - 1] !== text) p.history.push(text);
    p.hist = -1;
    var t0 = Date.now();
    api('/api/proof/step', { state: cur().state, text: text }).then(function (r) {
      p.busy = false;
      r.steps.forEach(consume);
      if (r.output !== undefined) { p.output = { kind: 'query', title: text, text: r.output }; p.input = ''; }
      else if (r.error) { p.output = { kind: 'error', title: r.error.text, text: r.error.message }; p.input = r.rest; }
      else {
        var last = r.steps[r.steps.length - 1];
        p.output = last && last.messages ? { kind: 'info', title: last.text, text: last.messages } : null;
        p.input = ''; p.taken = false;
        p.ms = Date.now() - t0;
        if (after && after()) return;      // the move goes on; it draws when it ends
      }
      p.ms = Date.now() - t0;
      p.running = false;
      if (r.steps.length || !p.sugg.done) afterMove();
      redraw();
    }, function (e) {
      p.busy = false; p.running = false; p.output = { kind: 'error', title: text, text: e.message }; redraw();
    });
  }

  // ---- moving through the script, as in an IDE
  //
  // The script is a list with a cursor in it: the steps above the cursor have
  // been run, the ones below are waiting. Back and Step move the cursor by
  // one; Start and Run all move it to either end; a click on a step moves it
  // there. Going back costs nothing, because the state after every step is
  // kept; going forward runs the steps.
  //
  // The box sits at the cursor, and what is written in it is the next step:
  // Step runs it, exactly as an IDE runs the sentence after its cursor, and
  // only an empty box lets Step take the next waiting step.
  //
  // The box can also hold the next waiting step, lifted out to be changed
  // (`taken`). Before the cursor moves back, such a step returns to the head
  // of the waiting list as it now reads, so that moving never loses or
  // reorders a step. Text that was typed stays in the box and travels with
  // the cursor.
  function written() {
    var p = P();
    return p.input.trim() && p.input !== p.prefill ? p.input : '';
  }
  function settle() {
    var p = P();
    if (p.taken && p.input.trim()) { p.pending.unshift(p.input.trim()); p.input = ''; }
    p.taken = false;
  }

  function undo() {
    var p = P();
    if (!p.steps.length || p.busy) return;
    settle();
    p.pending.unshift(p.steps.pop().text);
    p.output = null; afterMove(); redraw();
  }

  // Forward: one step, all of them, or as far as the step that was clicked.
  // `more()` says, after a step went through, whether to run another. What
  // is written in the box runs first. The move stops at the first step that
  // fails and hands that one to the box; Esc stops a long run between two
  // steps.
  function forward(more) {
    var p = P();
    if (p.busy) return;
    function goOn() { return !p.stop && p.pending.length > 0 && more(); }
    var first = written();
    p.stop = false; p.running = p.pending.length > (first ? 0 : 1) && more();
    if (first) {
      run(first, function () {
        if (!goOn()) return false;
        forward(more);
        return true;
      });
      return;
    }
    if (!p.pending.length) { p.running = false; redraw(); return; }
    var drawn = Date.now();
    (function next() {
      var text = p.pending[0];
      p.busy = true;
      api('/api/proof/step', { state: cur().state, text: text }).then(function (r) {
        if (S.prove !== p) return;
        p.busy = false;
        if (r.error || !r.steps.length) {
          p.pending.shift(); p.input = text; p.taken = true; p.running = false;
          p.output = { kind: 'error', title: text, text: r.error ? r.error.message : 'nothing ran' };
          afterMove(); redraw();
          return;
        }
        r.steps.forEach(consume);
        p.output = null;
        if (goOn()) {
          // A long run shows where it is, a few times a second.
          if (Date.now() - drawn > 120 && route().page === 'prove') { drawn = Date.now(); p.busy = true; render(true); }
          next();
          return;
        }
        p.running = false;
        afterMove(); redraw();
      }, function (e) {
        p.busy = false; p.running = false;
        p.output = { kind: 'error', title: text, text: e.message }; redraw();
      });
    })();
  }
  function stepOne() { forward(function () { return false; }); }
  function runAll() { forward(function () { return true; }); }
  // Up to and including waiting step `j`, however many steps that takes:
  // what is in the box comes first and may itself be one of the waiting ones.
  function runTo(j) {
    var leave = P().pending.length - (j + 1);
    forward(function () { return P().pending.length > leave; });
  }

  function jump(index) {  // cursor right after done step `index` (-1: the start)
    var p = P();
    if (p.busy || (index === p.steps.length - 1 && !p.taken)) return;
    settle();
    var moved = p.steps.splice(index + 1).map(function (s) { return s.text; });
    p.pending = moved.concat(p.pending);
    p.output = null; afterMove(); redraw();
  }
  function toStart() { jump(-1); }

  // Is there a step to run, and how far along is the script. Typing changes
  // both, and the page is not drawn again for every key.
  function canMove() { var p = P(); return !p.busy && !!(p.pending.length || written()); }
  function position() {
    var p = P(), total = p.steps.length + p.pending.length + (written() ? 1 : 0);
    return total ? p.steps.length + ' of ' + total + ' run' : 'no steps yet';
  }
  function syncMoves() {
    var on = canMove(), where = document.getElementById('prove-position');
    ['prove-step', 'prove-all'].forEach(function (id) { var b = document.getElementById(id); if (b) b.disabled = !on; });
    if (where) where.textContent = position();
  }

  // Lift the next waiting step into the box, to change it before it runs.
  // Emptying the box then drops the step.
  function editNext() {
    var p = P();
    if (p.busy || !p.pending.length) return;
    if (p.input.trim() && p.input !== p.prefill) {
      p.output = { kind: 'error', title: 'Edit next step', text: 'The box already holds a step. Run it or clear it first.' };
      redraw(); return;
    }
    p.input = p.pending.shift(); p.prefill = ''; p.taken = true; p.hist = -1;
    redraw();
  }

  // The keys that move the cursor work wherever the focus is on this page.
  function proveKey(e) {
    var p = P();
    if (e.key === 'Escape' && p.running) { p.stop = true; e.preventDefault(); return true; }
    if (!e.altKey || e.metaKey || e.ctrlKey) return false;
    var a = document.activeElement;
    if (a && a.id !== 'prove-input' && (a.tagName === 'INPUT' || a.tagName === 'TEXTAREA')) return false;
    var up = e.key === 'ArrowUp', down = e.key === 'ArrowDown';
    if (up || e.key === 'Home') { e.preventDefault(); if (e.shiftKey || !up) toStart(); else undo(); return true; }
    if (down || e.key === 'End') { e.preventDefault(); if (e.shiftKey || !down) runAll(); else stepOne(); return true; }
    if (e.key === 'Enter') { e.preventDefault(); editNext(); return true; }
    return false;
  }

  function adopt(s) {
    var p = P();
    if (p.busy) return;
    consume(s.step); p.input = ''; p.output = null; afterMove(); redraw();
  }

  function saveProof() {
    var p = P();
    if (p.busy) return;
    if (!complete(cur())) {
      p.output = { kind: 'error', title: 'Save', text: goalsDone(cur()) ? 'A brace is still open. Close it with } first.' : 'There are still open goals. A proof can be saved once it says "No more goals".' };
      redraw(); return;
    }
    p.busy = true; redraw();
    api('/api/proof/save', { state: cur().state }).then(function (r) {
      p.busy = false; p.saved = r; p.pending = []; p.output = null;
      S.state.stamp = null; redraw(); poll(); loadContext(p);
    }, function (e) { p.busy = false; p.output = { kind: 'error', title: 'Save', text: e.message }; redraw(); });
  }

  function onKey(e) {
    var p = P(), ta = e.target;
    if (e.isComposing) return;
    if (e.altKey) return;      // moving through the script: proveKey, for the whole page
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); run(ta.value); return; }
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') { e.preventDefault(); saveProof(); return; }
    if (e.key === 'Tab' && (!ta.value || ta.value === p.prefill) && p.sugg.items.length) { e.preventDefault(); adopt(p.sugg.items[0]); return; }
    if (e.key === 'Escape') { if (p.running) return; p.output = null; redraw(); return; }
    var single = ta.value.indexOf('\n') < 0;
    if (e.key === 'ArrowUp' && single && p.history.length && (p.hist >= 0 || !ta.value)) {
      e.preventDefault();
      p.hist = p.hist < 0 ? p.history.length - 1 : Math.max(0, p.hist - 1);
      p.input = p.history[p.hist]; redraw(); return;
    }
    if (e.key === 'ArrowDown' && single && p.hist >= 0) {
      e.preventDefault();
      p.hist += 1;
      if (p.hist >= p.history.length) { p.hist = -1; p.input = ''; } else p.input = p.history[p.hist];
      redraw();
    }
  }

  // Indentation the way the script will be written to the file.
  function layout(texts) {
    var stack = [], out = [];
    texts.forEach(function (t) {
      var m = /^([-+*]+)/.exec(t.trim());
      if (m) {
        var at = stack.indexOf(m[1]);
        if (at >= 0) stack.length = at + 1; else stack.push(m[1]);
        out.push(stack.length);
      } else out.push(stack.length + 1);
    });
    return out;
  }

  function parseGoals(text) {
    if (!text) return null;
    var lines = text.split('\n'), sep = -1;
    for (var i = 0; i < lines.length; i++) if (/^\s*={5,}\s*$/.test(lines[i])) { sep = i; break; }
    if (sep < 0) return { message: text };
    var hyps = [];
    lines.slice(1, sep).forEach(function (line) {
      if (!line.trim()) return;
      if (/^ {2}\S/.test(line) || !hyps.length) hyps.push(line.replace(/^ {2}/, ''));
      else hyps[hyps.length - 1] += '\n' + line.replace(/^ {2}/, '');
    });
    var rest = lines.slice(sep + 1), cut = rest.length;
    for (var j = 0; j < rest.length; j++) if (/^goal \d+ (\(.*\) )?is:/.test(rest[j])) { cut = j; break; }
    function tidy(ls) { return ls.map(function (l) { return l.replace(/^ {1,2}/, ''); }).join('\n').replace(/\s+$/, ''); }
    return { head: lines[0], hyps: hyps, concl: tidy(rest.slice(0, cut)), others: tidy(rest.slice(cut)) };
  }

  function goalsPane() {
    var at = cur(), g = parseGoals(at.goals);
    if (at.goals === null) return el('div', { class: 'banner info', text: 'No proof is open in this state.' });
    if (/^This subproof is complete/.test(at.goals)) {
      var bullet = nextBullet(at), rest = at.goals.split(/\n\s*\n/).slice(1).join('\n\n').trim();
      return [el('div', { class: 'banner kernel', text: 'This bullet is done.' + (bullet ? ' Next: ' + bullet.trim() + (bullet === '}' ? '' : ' (already typed for you)') : '') }),
              rest ? el('pre', { class: 'others', text: rest }) : null];
    }
    if (goalsDone(at) && at.braces > 0) {
      return el('div', { class: 'banner kernel', text: 'The goals are done. Close the open brace: } (already typed for you)' });
    }
    if (!g || g.message) {
      return el('div', { class: 'banner ' + (complete(at) ? 'kernel' : 'info') },
        complete(at) ? 'No more goals. Press ' + CMD + 'S or type Qed. to check the proof and write it to the file.' : at.goals,
        // Someone who opened a finished proof to understand it wants the other end of it.
        complete(at) && P().steps.length ? el('div', { class: 'walk' }, 'To walk through it: ',
          el('button', { type: 'button', class: 'btn small', onclick: toStart }, '⇈ Start'), ' then ',
          el('b', { text: '↓ Step' }), ' (' + ALT + '↓), one step at a time. ', el('b', { text: '↑ Back' }), ' (' + ALT + '↑) takes a step back; a click on a step goes straight to it.') : null);
    }
    var before = parentOf(), old = {};
    var pg = before ? parseGoals(before.goals) : null;
    var compare = pg && pg.hyps;
    if (compare) pg.hyps.forEach(function (h) { old[h] = true; });
    return [
      el('div', { class: 'goalhead' }, el('b', { text: g.head }),
        compare ? el('span', { class: 'muted', text: 'marked: new or changed by the last step' }) : null),
      el('div', { class: 'hyps' }, g.hyps.length ? g.hyps.map(function (h) {
        return rocq('hyp' + (compare && !old[h] ? ' new' : ''), h);
      }) : el('span', { class: 'muted', text: '(no hypotheses)' })),
      // The thing to prove stays at the bottom, in view, however many hypotheses.
      el('div', { class: 'goalfoot' }, el('div', { class: 'turnstile' }), rocq('concl', g.concl)),
      g.others ? rocq('others', g.others) : null
    ];
  }

  function outputPane() {
    var p = P(), o = p.output;
    if (!o) return null;
    var body;
    if (o.kind === 'query') {
      // "name: type" entries: a click puts the name where you are typing.
      body = el('div', { class: 'results' }, o.text.split(/\n(?=\S)/).map(function (entry) {
        var m = /^([A-Za-z_][\w.']*):/.exec(entry);
        if (!m) return rocq('result-line', entry);
        return paint(el('pre', { class: 'result-line pick', title: 'Insert ' + m[1], onclick: function () {
          p.input = (p.input ? p.input.replace(/\s*$/, ' ') : '') + m[1]; redraw();
        } }), entry);
      }));
    } else body = el('pre', { class: 'code' + (o.kind === 'error' ? ' err' : ''), text: o.text });
    return el('div', { class: 'pane' },
      el('div', { class: 'panehead' }, el('b', { text: o.kind === 'error' ? 'Error' : o.kind === 'query' ? 'Result (click a name to insert it)' : 'Message' }),
        el('span', { class: 'mono muted clip', text: o.title }), el('span', { class: 'spacer' }),
        el('button', { type: 'button', class: 'btn small', onclick: function () { p.output = null; redraw(); }, title: 'Esc' }, 'Dismiss')),
      body);
  }

  // Where this statement sits and what it is for: three short lines, with
  // the full lists one click away. The chain comes from the kernel's
  // dependency graph, not from reading names.
  function nameLink(x, cls) {
    var short = shortName(x.name);
    if (x.file && x.lemma) return el('a', { class: cls || null, href: proveHref(x.file, x.lemma), title: x.name, text: short });
    return el('span', { class: cls || null, title: x.name, text: short });
  }
  function contextNode() {
    var p = P(), c = p && p.ctx, node = el('dl', { class: 'context', id: 'prove-context' });
    if (!c) return node;
    var where = [c.file + ':' + c.line, ' · ', c.module];
    c.scope.forEach(function (s) { where.push(' › ' + s.kind + ' ' + s.name); });
    where.push(' · proof ' + c.position + ' of ' + c.of);
    add(node, [el('dt', { text: 'Where' }), el('dd', null, el('span', { class: 'mono', text: where.join('') }), '  ',
      c.previous ? el('a', { class: 'btn small', href: proveHref(c.file, c.previous), title: c.previous, text: '‹ previous' }) : null, ' ',
      c.next ? el('a', { class: 'btn small', href: proveHref(c.file, c.next), title: c.next, text: 'next ›' }) : null)]);

    var doc = c.doc ? (p.ctxOpen ? c.doc : c.doc.replace(/\s+/g, ' ')) : null;
    if (doc && !p.ctxOpen && doc.length > 180) doc = doc.slice(0, 177) + '…';
    add(node, [el('dt', { text: 'Says' }), el('dd', { class: doc ? 'doc' : 'muted', text: doc || 'No comment is written above this statement.' })]);

    var g = c.graph, why;
    if (!g) why = el('span', { class: 'muted', text: 'Unknown until the project has been analysed once.' });
    else if (g.audited) why = el('span', null, 'This is an audited theorem: a person signs what it says. ',
      el('a', { href: theoremHref(c.kernel_name), text: 'Review it →' }));
    else if (!g.known || !g.needed_by.length) why = el('span', { class: 'muted', text: 'No audited theorem depends on it' + (g.known ? '.' : ' (it is not in the last analysis).') });
    else {
      why = el('div', null);
      (p.ctxOpen ? g.needed_by : g.needed_by.slice(0, 1)).forEach(function (n) {
        var line = el('div', { class: 'chain' });
        // What matters at a glance is the two ends: which theorem, and what
        // uses this lemma directly. A long middle (canonical structures nest
        // deep) is one click away.
        var last = n.chain.length - 1, cut = !p.ctxOpen && n.chain.length > 6;
        n.chain.forEach(function (x, i) {
          if (cut && i > 1 && i < last - 2) {
            if (i === 2) add(line, [el('span', { class: 'sep', text: '←' }),
              el('button', { type: 'button', class: 'btn small', title: 'Show the whole chain',
                             onclick: function () { p.ctxOpen = true; redraw(); } }, plural(last - 4, 'step'))]);
            return;
          }
          if (i) add(line, el('span', { class: 'sep', text: '←' }));
          if (i === 0) add(line, el('a', { href: '#/theorem/' + encodeURIComponent(n.theorem), title: 'Audited theorem ' + n.theorem, text: shortName(x.name) }));
          else if (i === last) add(line, el('span', { class: 'here', text: shortName(x.name) }));
          else add(line, nameLink(x));
        });
        add(why, line);
      });
      if (!p.ctxOpen && g.needed_by.length > 1) add(why, el('span', { class: 'muted', text: 'and ' + plural(g.needed_by.length - 1, 'more audited theorem') }));
    }
    add(node, [el('dt', { text: 'Needed by' }), el('dd', null, why,
      g && !c.graph_current ? el('span', { class: 'muted', text: ' as of the last analysis that succeeded' }) : null)]);

    if (g && g.known) {
      var toggle = el('button', { type: 'button', class: 'btn small', 'aria-expanded': p.ctxOpen ? 'true' : 'false',
        onclick: function () { p.ctxOpen = !p.ctxOpen; redraw(); } }, p.ctxOpen ? 'Less' : 'More');
      var lists = null;
      if (p.ctxOpen) {
        lists = [el('div', { class: 'muted more', text: 'Used directly by' }), el('div', { class: 'list' },
                   g.used_by.length ? g.used_by.map(function (x) { return nameLink(x, 'chip'); }) : el('span', { class: 'muted', text: 'nothing' })),
                 el('div', { class: 'muted', text: 'Its statement and current proof use' }), el('div', { class: 'list' },
                   g.uses.length ? g.uses.map(function (x) { return nameLink(x, 'chip'); }) : el('span', { class: 'muted', text: 'nothing from this project' }))];
      }
      add(node, [el('dt', { text: 'Links' }), el('dd', null,
        el('span', { class: 'muted', text: 'used by ' + g.used_by.length + ' · uses ' + g.uses.length + ' from this project  ' }), toggle, lists)]);
    }
    return node;
  }

  function provePage(r) {
    var p = P();
    if (!p || p.key !== r.id) return el('p', { class: 'muted', text: 'Loading…' });
    var back = el('a', { class: 'btn small', href: '#/prove', text: '← Proofs' });
    if (p.failed) return [el('div', { class: 'provebar' }, back, el('h1', { class: 'mono', text: p.lemma })), el('div', { class: 'banner assume' }, 'This proof cannot be opened.', el('pre', { text: p.failed }))];
    if (p.loading) return [el('div', { class: 'provebar' }, back, el('h1', { class: 'mono', text: p.lemma })), el('div', { class: 'banner info' }, el('span', { class: 'spin' }), ' Building what ' + p.file + ' depends on and starting the toplevel…')];

    var at = cur(), finished = complete(at);
    var all = p.steps.map(function (s) { return s.text; }).concat(p.input ? [p.input] : [], p.pending);
    var depth = layout(all);

    var rows = [paint(el('pre', { class: 'stmt', title: 'Move the cursor to the start', onclick: function () { jump(-1); } }), p.info.statement)];
    p.steps.forEach(function (s, i) {
      rows.push(el('div', { class: 'step done', title: 'Move the cursor here', onclick: function () { jump(i); } },
        el('span', { class: 'num', text: String(i + 1) }),
        rocq('d' + Math.min(depth[i], 8), s.text, { script: true })));
    });
    var lines = Math.min(8, Math.max(1, (p.input.match(/\n/g) || []).length + 1));
    rows.push(el('div', { class: 'step cursor', id: 'prove-cursor' },
      el('span', { class: 'num' }, p.busy ? el('span', { class: 'spin' }) : '▸'),
      el('textarea', { id: 'prove-input', rows: String(lines), spellcheck: 'false', autocomplete: 'off', autocapitalize: 'off',
                       'aria-label': 'Next tactic', placeholder: finished ? 'Qed.' : 'tactic, or Search / Check / Print / About',
                       value: p.input, onkeydown: onKey,
                       oninput: function (e) { p.input = e.target.value; p.hist = -1; if (!p.input) p.taken = false; syncMoves(); } })));
    var off = p.steps.length + (p.input ? 1 : 0);
    p.pending.forEach(function (text, j) {
      rows.push(el('div', { class: 'step pending' + (j === 0 ? ' next' : ''),
                            title: 'Run up to here',
                            // What is in the box comes before every waiting step.
                            onclick: function () { runTo(j); } },
        el('span', { class: 'num', text: j === 0 ? '↓' : '·' }), rocq('d' + Math.min(depth[off + j], 8), text, { script: true }),
        j === 0 ? el('button', { type: 'button', class: 'btn small edit', title: 'Change this step before it runs (' + ALT + '⏎). Emptying the box drops it.',
                                 onclick: function (e) { e.stopPropagation(); editNext(); } }, 'Edit') : null));
    });
    var canGo = canMove();
    function move(label, title, keys, off, act, id) {
      return el('button', { type: 'button', class: 'btn small', id: id || null, disabled: off, onclick: act, title: title + ' (' + keys + ')' }, label);
    }
    var transport = el('div', { class: 'transport', role: 'group', 'aria-label': 'Move through the script' },
      move('⇈ Start', 'Back to the start of the proof', ALT + '⇧↑', p.busy || !p.steps.length, toStart),
      move('↑ Back', 'Take back the last step', ALT + '↑', p.busy || !p.steps.length, undo),
      move('↓ Step', 'Run the next step: what is in the box, or else the next waiting one', ALT + '↓', !canGo, stepOne, 'prove-step'),
      p.running ? el('button', { type: 'button', class: 'btn small', onclick: function () { p.stop = true; }, title: 'Stop after the step that is running (Esc)' }, 'Stop')
                : move('⇊ Run all', 'Run what is in the box and every waiting step; stops at the first that fails', ALT + '⇧↓', !canGo, runAll, 'prove-all'));

    var status = finished ? chip('No more goals', 'kernel') : at.count ? chip(plural(at.count, 'goal'), '')
               : at.goals === null ? chip('no proof open', '') : chip('bullet done', 'kernel');
    var saved = null;
    if (p.saved) {
      var todo = (S.state.unproved || []).filter(function (u) { return !(u.file === p.file && u.name === p.lemma); })[0];
      saved = el('div', { class: 'banner kernel' },
        'Saved to ' + p.saved.file + ':' + p.saved.line + ' (' + plural(p.saved.steps, 'step') + ', ' + p.saved.closer + '). The project is analysed again in the background.  ',
        todo ? el('a', { class: 'btn small', href: proveHref(todo.file, todo.name), text: 'Next unproved: ' + todo.name + ' ›' })
             : el('a', { class: 'btn small', href: '#/', text: 'Nothing left unproved · overview ›' }));
    }

    return [
      el('div', { class: 'provebar' }, back,
        el('h1', { class: 'mono', text: p.lemma }), editorLink(p.file, p.info.line), status,
        p.ms !== undefined ? el('span', { class: 'muted', title: 'Round trip of the last step', text: p.ms + ' ms' }) : null,
        el('span', { class: 'spacer' }),
        el('label', { class: 'check inline', title: 'Try ' + CLOSERS.join(', ') + ' on every new goal' },
          el('input', { type: 'checkbox', checked: S.suggest, onchange: function (e) { S.suggest = e.target.checked; afterMove(); redraw(); } }), 'try closers'),
        el('button', { type: 'button', class: 'btn primary small', disabled: p.busy, onclick: saveProof, title: CMD + 'S' }, 'Save proof')),
      saved,
      contextNode(),
      el('div', { class: 'prove' + (S.envOpen ? ' with-env' : '') },
        el('section', { class: 'pane script' },
          el('div', { class: 'panehead' }, el('b', { text: 'Script' }),
            el('span', { class: 'muted', id: 'prove-position', text: position() }),
            el('span', { class: 'spacer' }), transport,
            p.pending.length && !p.busy ? el('button', { type: 'button', class: 'btn small quiet', title: 'Forget the waiting steps',
                                                       onclick: function () { p.pending = []; redraw(); } }, 'Drop waiting') : null),
          el('div', { class: 'steps' }, rows),
          finished ? null : sayRow(),
          el('div', { class: 'keys', text: 'Enter run · ⇧Enter new line · ' + ALT + '↓ step · ' + ALT + '↑ back · ' + ALT + '⇧↓ run all · ' + ALT + '⇧↑ start · ' + ALT + '⏎ edit next · ⇥ take closer · ↑ history · ' + CMD + 'S save' })),
        el('section', { class: 'right' },
          el('div', { class: 'pane goals' }, el('div', { class: 'panehead' }, el('b', { text: 'Goal' })), goalsPane(), suggNode()),
          outputPane()),
        S.envOpen ? el('aside', { class: 'envpane' }, envCard('prove')) : null)
    ];
  }

  // ---------------------------------------------------------------- write
  //
  // A statement said in plain words becomes Rocq. The writer (Claude Code,
  // asked once, without tools) asks first when the words can be read in
  // more than one way; its draft is compiled where it would go before it is
  // shown; and nothing reaches the file until the person adds it. What the
  // writer wrote is shown the way everything an agent says is shown.

  function writeAsk() {
    var w = S.write;
    if (w.busy || !w.words.trim() || !w.file) return;
    w.busy = true; w.fail = null; w.added = null; render(true);
    api(w.large ? '/api/words/plan' : '/api/words/spec', { words: w.words, file: w.file, answers: w.answers.filter(function (a) { return a.answer; }) }).then(function (d) {
      w.busy = false;
      if (d.questions) {
        w.questions = d.questions; w.draft = null; w.plan = null; w.error = null;
        d.questions.forEach(function (q) { w.answers.push({ question: q.question, options: q.options, answer: '' }); });
      } else if (d.plan) { w.questions = null; w.plan = d.plan; w.linked = d.linked; w.error = d.error; w.planned = { broken: !!d.broken, searched: d.searched, known: d.known }; }
      else { w.questions = null; w.draft = d.draft; w.error = d.error; }
      render(true);
    }, function (e) { w.busy = false; w.fail = e.message; render(true); });
  }
  function writeAdd() {
    var w = S.write, d = w.draft;
    if (w.busy || !d || w.error) return;
    w.busy = true; w.fail = null; render(true);
    api('/api/words/add', { file: w.file, kind: d.kind, name: d.name, rocq: d.rocq }).then(function (r) {
      w.busy = false; w.added = r; w.draft = null; w.questions = null; w.answers = []; w.words = '';
      S.state.stamp = null; poll(); render(true);
    }, function (e) { w.busy = false; w.fail = e.message; render(true); });
  }
  function writeAddPlan() {
    var w = S.write, pl = w.plan;
    if (w.busy || !pl || (w.planned && w.planned.broken)) return;
    w.busy = true; w.fail = null; render(true);
    api('/api/words/plan/add', { file: w.file, items: pl.items, name: pl.name, rocq: pl.rocq, proof: pl.proof, linked: w.linked }).then(function (r) {
      w.busy = false; w.added = r; w.plan = null; w.questions = null; w.answers = []; w.words = '';
      S.state.stamp = null; poll(); render(true);
    }, function (e) { w.busy = false; w.fail = e.message; render(true); });
  }
  // The outline of a larger result: what it stands on, what is new, what is
  // left to prove, and the result. A person reads the result and the new
  // definitions; the lemmas are the kernel's business.
  function planCard(w) {
    var pl = w.plan, defs = pl.items.filter(function (i) { return i.kind === 'definition'; }),
        lemmas = pl.items.filter(function (i) { return i.kind === 'lemma'; }), broken = w.planned && w.planned.broken;
    function reading(text) {
      return text ? el('div', { class: 'said' }, el('div', { class: 'says', text: 'How the writer reads it (nothing verifies this: the Rocq above is what counts)' }),
        el('div', { class: 'quote', text: text, translate: 'no' })) : null;
    }
    function part(n, title, note, body) {
      return el('div', { class: 'wr-part' }, el('div', { class: 'wr-parthead' }, el('span', { class: 'rowno', text: String(n) }), el('b', { text: title }),
        note ? el('small', { text: note }) : null), body);
    }
    var n = 0;
    return el('div', { class: 'card claim wr' },
      el('div', { class: 'title' }, el('span', { class: 'mono', text: pl.name }), el('small', { text: 'a result and what it stands on' }),
        el('span', { class: 'spacer' }), el('small', { text: 'written by Claude Code' })),
      part(++n, 'The result', 'read this', [rocq('code', pl.rocq), reading(pl.says)]),
      defs.length ? part(++n, 'New definitions', 'read these too: the result means what they say', defs.map(function (d) {
        return [rocq('code', d.rocq), reading(d.says)];
      })) : null,
      part(++n, 'Left to prove', lemmas.length ? plural(lemmas.length, 'lemma') + ', admitted for now; no need to review them: the kernel will' : null,
        lemmas.length ? lemmas.map(function (l) {
          return el('div', { class: 'wr-lemma' }, rocq('code', l.rocq), l.says ? el('div', { class: 'wr-says', text: l.says, translate: 'no' }) : null);
        }) : el('p', { class: 'hint', text: 'Nothing: the result follows from what the project already has.' })),
      part(++n, 'Already in the project', pl.existing.length ? null : 'nothing was reused',
        pl.existing.length ? el('div', { class: 'tags' }, pl.existing.map(function (e) {
          return el('span', { class: 'chip', title: e.text + (e.said ? '\n' + e.said : '') }, el('span', { class: 'mono', text: e.name }), ' ',
            el('small', { class: 'mono', text: e.file + ':' + e.line }));
        })) : null),
      broken ? el('div', { class: 'banner assume' }, el('b', { text: 'Rocq does not accept this outline. ' }), 'The writer was told and tried again; this is what Rocq still says:', el('pre', { text: w.error }))
        : w.linked ? el('div', { class: 'banner kernel' }, el('b', { text: 'Rocq checked the outline. ' }),
            lemmas.length ? 'With the lemmas admitted, the proof of the result goes through: if they hold, it holds.' : 'The proof of the result goes through as it is.',
            fold('wr|proof', 'The proof of the result', function () { return rocq('code', pl.proof.join('\n')); }))
        : el('div', { class: 'banner claim' }, el('b', { text: 'The statements compile, but nothing shows the lemmas are enough. ' }),
            'No proof of the result from them went through, so it would be added unproved as well. What Rocq said to the last attempt:', el('pre', { text: w.error })),
      el('div', { class: 'formrow' },
        el('span', { class: 'muted', text: 'Read the result' + (defs.length ? ' and the new definitions' : '') + '. If it is not what you meant, say it differently above.' }),
        el('span', { class: 'spacer' }),
        el('button', { type: 'button', class: 'btn', disabled: w.busy, onclick: function () { w.plan = null; w.error = null; writeAsk(); } }, 'Write it again'),
        broken ? null : el('button', { type: 'button', class: 'btn primary', disabled: w.busy, onclick: writeAddPlan },
          w.busy ? [el('span', { class: 'spin' }), ' Adding…'] : 'Add all of it to the file')));
  }
  function writeAgain() {
    var w = S.write;
    w.plan = null; w.planned = null;
    w.draft = null; w.error = null; w.questions = null; w.answers = []; w.added = null; w.fail = null;
    render(true);
    var box = document.getElementById('write-words');
    if (box) box.focus();
  }
  function writePage(W) {
    var w = S.write;
    var head = [el('h1', { text: 'Write' }),
      el('p', { class: 'hint', text: 'Say what should be true, in your own words. It is written in Rocq, compiled where it would go, and shown to you before anything is added to the project.' })];
    if (!W) return head.concat(el('p', { class: 'muted', text: 'Loading…' }));
    if (!W.writer.ok) {
      return head.concat(el('div', { class: 'banner info' }, el('span', { text: W.writer.why }), ' ',
        el('a', { class: 'btn small', href: '#/agents', text: 'Agents' })));
    }
    if (!w.file || W.files.indexOf(w.file) < 0) w.file = W.spec_files[0] || W.files[0] || null;
    var asking = w.answers.filter(function (a) { return !a.answer; });
    var out = head.slice();

    // 1. the words
    out.push(el('div', { class: 'card wr' },
      el('div', { class: 'wr-mode' },
        el('label', { class: 'wr-label', 'for': 'write-words', text: 'What should be true?' }), el('span', { class: 'spacer' }),
        el('span', { class: 'seg' },
          el('button', { type: 'button', class: w.large ? null : 'on', 'aria-pressed': w.large ? 'false' : 'true', disabled: w.busy,
                         title: 'One definition or one theorem, added unproved', onclick: function () { if (w.large) { w.large = false; writeAgain(); } } }, 'One statement'),
          el('button', { type: 'button', class: w.large ? 'on' : null, 'aria-pressed': w.large ? 'true' : 'false', disabled: w.busy,
                         title: 'A result with the lemmas it needs: what the project has is reused, and Rocq checks that the lemmas are enough',
                         onclick: function () { if (!w.large) { w.large = true; writeAgain(); } } }, 'A larger result'))),
      el('textarea', { id: 'write-words', class: 'wr-words', rows: '4', spellcheck: 'true',
                       placeholder: 'For example: sorting a list twice gives the same list as sorting it once.',
                       value: w.words, oninput: function (e) { w.words = e.target.value; } }),
      el('div', { class: 'formrow' },
        el('label', { 'for': 'write-file', text: 'It goes into' }),
        el('select', { id: 'write-file', class: 'mono', onchange: function (e) { w.file = e.target.value; } },
          W.files.map(function (f) { var o = el('option', { value: f, text: f, translate: 'no' }); if (f === w.file) o.selected = true; return o; })),
        el('span', { class: 'spacer' }),
        w.draft || w.plan || w.questions ? el('button', { type: 'button', class: 'btn quiet', disabled: w.busy, onclick: writeAgain }, 'Start over') : null,
        w.draft || w.plan || asking.length ? null : el('button', { type: 'button', class: 'btn primary', disabled: w.busy, onclick: writeAsk },
          w.busy ? [el('span', { class: 'spin' }), ' Writing and compiling…'] : w.large ? 'Lay it out in Rocq' : 'Write it in Rocq')),
      w.fail ? el('div', { class: 'result bad' }, el('pre', { text: w.fail }),
        el('div', { class: 'formrow' },
          el('button', { type: 'button', class: 'btn small', disabled: w.busy, onclick: w.draft && !w.error ? writeAdd : writeAsk }, 'Try again'),
          el('a', { class: 'btn small quiet', href: '#/agents', text: 'Check Claude Code on the Agents page' }))) : null));

    // 2. what has to be settled first
    if (w.answers.length && !w.draft && !w.plan) {
      out.push(el('div', { class: 'card wr' },
        el('div', { class: 'wr-label', text: 'Before it is written: which do you mean?' }),
        el('p', { class: 'hint', text: 'Your words can be read in more than one way, and the readings give different Rocq.' }),
        w.answers.map(function (a) {
          return el('div', { class: 'wr-q' }, el('div', { class: 'wr-question', text: a.question, translate: 'no' }),
            el('div', { class: 'wr-options' }, (a.options || []).map(function (o) {
              return el('button', { type: 'button', class: 'cq-opt' + (a.answer === o ? ' spec' : ''), translate: 'no', disabled: w.busy,
                                    onclick: function () { a.answer = o; render(true); } }, o);
            })));
        }),
        el('div', { class: 'formrow' }, el('span', { class: 'spacer' }),
          el('button', { type: 'button', class: 'btn primary', disabled: w.busy || asking.length > 0, onclick: writeAsk },
            w.busy ? [el('span', { class: 'spin' }), ' Writing and compiling…'] : 'Go on'))));
    }

    // 3. the draft
    if (w.draft) {
      var d = w.draft;
      out.push(el('div', { class: 'card claim wr' },
        el('div', { class: 'title' }, el('span', { class: 'mono', text: d.name }),
          el('small', { text: d.kind === 'theorem' ? 'a theorem, to be proved' : 'a definition' }),
          el('span', { class: 'spacer' }), el('small', { text: 'written by Claude Code' })),
        rocq('code', d.added || d.rocq),
        d.says ? el('div', { class: 'said' },
          el('div', { class: 'says', text: 'How the writer reads it (nothing verifies this: the Rocq above is what counts)' }),
          el('div', { class: 'quote', text: d.says, translate: 'no' })) : null,
        w.error ? el('div', { class: 'banner assume' }, el('b', { text: 'Rocq does not accept it. ' }), 'The writer was told and tried again; this is what Rocq still says:',
            el('pre', { text: w.error }))
          : el('div', { class: 'banner kernel' }, el('b', { text: 'Rocq accepts it' }), ' where it would go, at the end of ', el('span', { class: 'mono', text: w.file }), '. ',
            d.kind === 'theorem' ? 'It is added unproved (Admitted): stating it proves nothing.' : ''),
        el('div', { class: 'formrow' },
          el('span', { class: 'muted', text: w.error ? 'Say it differently above, and write it again.' : 'Read the Rocq. If it is not what you meant, say it differently above.' }),
          el('span', { class: 'spacer' }),
          el('button', { type: 'button', class: 'btn', disabled: w.busy, onclick: function () { w.draft = null; w.error = null; writeAsk(); } }, 'Write it again'),
          w.error ? null : el('button', { type: 'button', class: 'btn primary', disabled: w.busy, onclick: writeAdd },
            w.busy ? [el('span', { class: 'spin' }), ' Adding…'] : 'Add to the file'))));
    }

    if (w.plan) out.push(planCard(w));

    // 4. done
    if (w.added && w.added.unproved) {
      var u = w.added;
      out.push(el('div', { class: 'result good' }, 'Added to ', el('span', { class: 'mono', text: u.file }), '. ',
        u.unproved.length ? [plural(u.unproved.length, 'lemma') + ' left to prove: ', u.unproved.map(function (name) {
          return [el('a', { class: 'mono', href: proveHref(u.file, name), text: name }), ' '];
        }), el('a', { class: 'btn small', href: '#/agents', text: 'or let an agent prove them' })] : 'Nothing is left to prove.'));
    } else if (w.added) {
      var a = w.added;
      out.push(el('div', { class: 'result good' }, 'Added to ', el('span', { class: 'mono', text: a.file + ':' + a.line }), '. ',
        a.kind === 'theorem' ? ['It is unproved. ', el('a', { href: proveHref(a.file, a.name), text: 'Prove it on the proof desk →' })] : null));
    }
    return out;
  }

  // What a person says about the proof, as waiting steps: each is run by
  // Rocq like any other step, and the ones that fail stop the run.
  function sayIt() {
    var p = P();
    var said = (p.say || '').trim();
    if (!said || p.saying || p.busy) return;
    p.saying = true; p.saidBack = null; redraw();
    var bad = p.output && p.output.kind === 'error' ? (p.output.title || '') + '\n' + (p.output.text || '') : '';
    api('/api/words/proof', { statement: p.info.statement, file: p.file, done: p.steps.map(function (s) { return s.text; }),
                              goals: cur().goals || '', words: said, error: bad }).then(function (r) {
      p.saying = false;
      settle();
      p.pending = r.steps.concat(p.pending);
      p.saidBack = { says: r.says, steps: r.steps.length };
      if (r.steps.length) p.say = '';
      redraw();
    }, function (e) { p.saying = false; p.saidBack = { says: e.message, steps: 0, failed: true }; redraw(); });
  }
  function sayRow() {
    var p = P();
    return el('div', { class: 'sayrow' },
      el('input', { type: 'text', id: 'prove-say', 'aria-label': 'Say the next steps in words', autocomplete: 'off',
                    placeholder: 'or say it: by induction on l, then simplify', value: p.say || '', disabled: !!p.saying,
                    oninput: function (e) { p.say = e.target.value; },
                    onkeydown: function (e) { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); sayIt(); } } }),
      el('button', { type: 'button', class: 'btn small', disabled: !!p.saying || p.busy, onclick: sayIt,
                     title: 'Claude Code writes the tactics; they wait in the script, and Rocq runs them one by one when you step' },
        p.saying ? [el('span', { class: 'spin' }), ' Writing…'] : 'Write the steps'),
      p.saidBack ? el('div', { class: 'saidback' + (p.saidBack.failed ? ' bad' : '') },
        p.saidBack.failed ? null : el('b', { text: p.saidBack.steps ? plural(p.saidBack.steps, 'step') + ' waiting below. ' : 'No steps were written. ' }),
        el('span', { text: p.saidBack.says, translate: 'no' })) : null);
  }

  // ----------------------------------------------------------------- boot

  // ----------------------------------------------------------- navigation
  //
  // Every address remembers how far down its page was read, so Back lands
  // where the reader left, also after a jump to a definition far away. The
  // browser cannot do this by itself: the page is drawn after its data came.

  try { history.scrollRestoration = 'manual'; } catch (e) { /* older browsers */ }
  var saving = null;
  // Not just how far down: which definition was at the top of the window, and
  // where. A jump can open a module above the place one was reading, and the
  // same number of pixels would then land somewhere else.
  function anchor() {
    var main = document.querySelector('.main');
    if (!main) return null;
    var x = main.getBoundingClientRect().left + 60, from = inset.top + inset.bar;
    for (var dy = 12; dy < 420; dy += 34) {
      var hit = document.elementFromPoint(x, from + dy);
      var node = hit && hit.closest ? hit.closest('[id^="def:"], [id^="sec:"]') : null;
      if (node) return { id: node.id, top: Math.round(node.getBoundingClientRect().top) };
    }
    return null;
  }
  function saveScroll() {
    try { history.replaceState({ y: window.scrollY, h: location.hash, a: anchor() }, ''); } catch (e) { /* not allowed here */ }
  }
  function restore(st) {
    var node = st.a ? document.getElementById(st.a.id) : null;
    if (node) window.scrollBy(0, node.getBoundingClientRect().top - st.a.top);
    else window.scrollTo(0, st.y);
  }
  window.addEventListener('scroll', function () {
    if (saving) return;
    var h = location.hash;
    saving = setTimeout(function () { saving = null; if (location.hash === h) saveScroll(); }, 200);
  }, { passive: true });
  document.addEventListener('click', saveScroll, true);     // before a link is followed
  window.addEventListener('popstate', function (e) {
    var st = e.state;
    S.restore = st && st.h === location.hash && typeof st.y === 'number' ? st : null;
  });
  window.addEventListener('hashchange', function () {
    // The full address opened in a tab that already shows this page: only the
    // part after "#" changed, so the browser did not load the page again and
    // the key has to be picked up here.
    if (takeToken()) {
      S.problem = null; S.state = null; S.detail = null; S.detailFor = null; S.restore = null;
      render(true);
      poll();
      return;
    }
    var r = route(), key = routeKey(r), back = S.restore;
    S.restore = null;
    if ((r.page === 'theorem' && S.detailFor === key && S.detail && S.detail.items) ||
        (r.page === 'cases' && S.detailFor === key && S.detail && S.detail.status === 'ready')) {
      // The same deck, another card.
      S.result.read = null;
      render(true);
      return;
    }
    S.detailFor = null; S.find.q = '';
    if (r.page === 'audit' && S.setup.view && S.setup.view.configured && !auditChanged()) {
      // Coming to the list afresh: start from the file as it is now.
      S.setup.view = null; S.setup.seeded = false; S.setup.draft = null; S.setup.done = null;
    }
    render(true);
    loadDetail().then(function () {
      if (routeKey(route()) !== key || r.page === 'prove') return;
      if (back) restore(back);
      else window.scrollTo(0, 0);
    });
  });
  // "/" goes to the box that finds things on this page. On a deck the arrows
  // move between cards; in a review Enter goes on (marking a definition as
  // read on the way), "m" marks without moving and "n" goes to the next
  // definition not read yet.
  document.addEventListener('keydown', function (e) {
    if (route().page === 'prove' && S.prove && S.prove.info && !S.prove.loading && !S.prove.failed && !e.isComposing && proveKey(e)) return;
    if (e.metaKey || e.ctrlKey || e.altKey || typing()) return;
    if (e.key === '/') {
      var box = document.getElementById('find-def') || document.getElementById('proof-filter');
      if (box) { e.preventDefault(); box.focus(); box.select(); }
      return;
    }
    if (e.key === '?' && S.state) { e.preventDefault(); showGuide(); return; }
    var page = route().page, tag = e.target && e.target.tagName;
    var onControl = tag === 'BUTTON' || tag === 'A' || tag === 'SUMMARY' || tag === 'SELECT';
    var fwd = e.key === 'ArrowRight' || e.key === 'j', bwd = e.key === 'ArrowLeft' || e.key === 'k';
    if (page === 'cases' && S.detail && S.detail.status === 'ready' && S.detail.total) {
      if (fwd || bwd) { e.preventDefault(); caseStep(S.detail, fwd ? 1 : -1); }
      else if (e.key === 'Enter' && !onControl) { e.preventDefault(); caseOn(S.detail); }
      return;
    }
    var t = page === 'theorem' && S.detail && S.detail.items ? S.detail : null;
    if (!t) return;
    if (fwd || bwd) { e.preventDefault(); step(t, fwd ? 1 : -1); }
    else if (e.key === 'n') { e.preventDefault(); nextUnread(t); }
    else if (onControl) return;
    else if (e.key === 'Enter' && !S.busy.read) { e.preventDefault(); markHere(t); }
    else if (e.key === 'm' && !S.busy.read) { e.preventDefault(); markHere(t, true); }
  });
  poll();
  setInterval(poll, 2500);
})();
