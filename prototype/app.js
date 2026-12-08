/* Data Question Answerer, clickable prototype. No backend: answers come from data.js. */
(function () {
  "use strict";
  var P = window.PROTO;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  /* ---------- State ---------- */
  var state = {
    mode: localStorage.getItem("dqa-mode") || "plain",
    tables: [],          // {name, file, rows, sizeMb, desc, cols:[[name, desc]], check:{level,text}, known}
    errors: [],          // files that could not be used
    joins: [],           // {from, to, kind, match, use, why}
    confirmed: false,
    activeTable: 0,
    docs: [],            // {name, text, flagged:[lines], sample}
    image: null,         // {name, url, sample}
    current: null,       // question id on screen
    timer: null
  };

  /* ---------- Formatting ---------- */
  var nf0 = new Intl.NumberFormat("en-US");
  var nf2 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  var nf1 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  function fmt(v, kind) {
    if (typeof v !== "number") return String(v);
    switch (kind) {
      case "brl": return "R$" + nf2.format(v);
      case "brlM": return "R$" + (v / 1e6).toFixed(2) + "M";
      case "int": return nf0.format(v);
      case "dec2": return nf2.format(v);
      case "dec1": return nf1.format(v);
      case "pct": return nf1.format(v) + "%";
      default: return String(v);
    }
  }
  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function sizeLabel(mb) { return mb < 0.1 ? Math.max(1, Math.round(mb * 1024)) + " KB" : nf1.format(mb) + " MB"; }

  /* ---------- Mode (technical or not) ---------- */
  function setMode(m) {
    state.mode = m;
    localStorage.setItem("dqa-mode", m);
    $$('input[name="mode-top"], input[name="mode-start"]').forEach(function (i) { i.checked = i.value === m; });
    if (state.current && !state.timer) renderAnswer(state.current);
  }
  $$('input[name="mode-top"], input[name="mode-start"]').forEach(function (i) {
    i.addEventListener("change", function () { if (i.checked) setMode(i.value); });
  });

  /* ---------- Router ---------- */
  function route() {
    var h = (location.hash || "#start").slice(1);
    var parts = h.split("/");
    var view = ["start", "data", "ask"].indexOf(parts[0]) >= 0 ? parts[0] : "start";
    var prev = route.view; route.view = view;
    $$(".view").forEach(function (v) { v.hidden = v.dataset.view !== view; });
    if (prev !== view) window.scrollTo(0, 0);
    $$("[data-nav]").forEach(function (a) {
      if (a.dataset.nav === view) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    if (view === "data") renderData();
    if (view === "ask") {
      renderSide();
      var q = parts[1];
      if (q && P.Q[q]) { if (state.current !== q) ask(q); }
      else if (!state.timer) { if (state.current) renderAnswer(state.current); else renderEmpty(); }
    }
    document.title = (view === "start" ? "" : (view === "data" ? "Your data, " : "Ask, ")) + "Data Question Answerer, prototype";
  }
  window.addEventListener("hashchange", route);

  /* ---------- Loading the sample ---------- */
  function loadSample() {
    state.tables = P.tables.map(function (t) { return Object.assign({}, t, { check: P.checks[t.name], known: true }); });
    state.errors = [];
    state.joins = P.joins.map(function (j) { return Object.assign({}, j); });
    state.confirmed = false;
    state.activeTable = 0;
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-action]");
    if (!b) return;
    var a = b.dataset.action;
    if (a === "load-sample") { loadSample(); location.hash = "#data"; renderData(); }
    if (a === "confirm") { state.confirmed = true; location.hash = "#ask"; }
    if (a === "sample-image") attachImage({ name: "orders-by-month-2017.svg", url: "samples/orders-by-month-2017.svg", sample: true });
    if (a === "remove-image") attachImage(null);
    if (a === "sample-doc") addDoc(P.sampleDoc.name, P.sampleDoc.text);
    if (a === "remove-doc") { state.docs.splice(+b.dataset.i, 1); renderSide(); }
    if (a === "ask") { location.hash = "#ask/" + b.dataset.q; }
    if (a === "retry-form") { $("#question").focus(); }
  });

  /* ---------- CSV upload (real files, header read in the browser) ---------- */
  var OLIST_BY_FILE = {};
  P.tables.forEach(function (t) { OLIST_BY_FILE[t.file.toLowerCase()] = t; });

  function parseHeader(line) {
    var out = [], cur = "", q = false;
    for (var i = 0; i < line.length; i++) {
      var c = line[i];
      if (c === '"') { q = !q; continue; }
      if (c === "," && !q) { out.push(cur.trim()); cur = ""; continue; }
      cur += c;
    }
    out.push(cur.trim());
    return out;
  }
  function tableName(file) {
    return file.replace(/\.csv$/i, "").replace(/^olist_/, "").replace(/_dataset$/, "").toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^_+|_+$/g, "") || "table";
  }
  function humanise(col) { return col.replace(/_/g, " ").replace(/\bid\b/g, "ID"); }

  function readCsv(file) {
    return new Promise(function (resolve) {
      var name = file.name;
      if (!/\.csv$/i.test(name)) return resolve({ error: name, why: "This isn't a CSV file. Save it as .csv and add it again." });
      if (file.size === 0) return resolve({ error: name, why: "The file is empty." });
      var known = OLIST_BY_FILE[name.toLowerCase()];
      var reader = new FileReader();
      reader.onerror = function () { resolve({ error: name, why: "The browser couldn't read this file." }); };
      reader.onload = function () {
        var text = String(reader.result).replace(/^﻿/, "");
        if (/[\u0000-\u0008\u000E-\u001F]/.test(text.slice(0, 2000))) return resolve({ error: name, why: "This looks like a binary file, not text. Export it from your spreadsheet as CSV." });
        var lines = text.split(/\r?\n/).filter(Boolean);
        var cols = parseHeader(lines[0] || "");
        if (cols.length < 2) return resolve({ error: name, why: "Only one column found. Check that the file uses commas between values." });
        var mb = file.size / 1048576;
        if (known) return resolve(Object.assign({}, known, { check: P.checks[known.name], known: true, sizeMb: mb }));
        var sampleBytes = Math.min(file.size, 65536);
        var avg = sampleBytes / Math.max(1, lines.length);
        var rows = Math.max(1, Math.round(file.size / avg) - 1);
        var check = mb > 50 ? { level: "warn", text: "Large file (" + sizeLabel(mb) + "). Loaded; questions that use it will be slower." }
                            : { level: "ok", text: "Read fine. " + cols.length + " columns." };
        var dupes = cols.filter(function (c, i) { return cols.indexOf(c) !== i; });
        if (dupes.length) check = { level: "warn", text: "Repeated column name: " + dupes[0] + ". The second one was renamed." };
        resolve({ name: tableName(name), file: name, rows: rows, approx: true, sizeMb: mb, known: false, check: check,
          desc: "Draft: rows from " + name + ". Say what one row stands for.",
          cols: cols.map(function (c) { return [c, "Draft: " + humanise(c) + "."]; }) });
      };
      reader.readAsText(file.slice(0, 65536));
    });
  }

  function proposeJoins() {
    var names = state.tables.map(function (t) { return t.name; });
    var out = P.joins.filter(function (j) {
      return names.indexOf(j.from.split(".")[0]) >= 0 && names.indexOf(j.to.split(".")[0]) >= 0;
    }).map(function (j) { return Object.assign({}, j); });
    for (var a = 0; a < state.tables.length; a++) {
      for (var b = a + 1; b < state.tables.length; b++) {
        var A = state.tables[a], B = state.tables[b];
        if (A.known && B.known) continue;
        A.cols.forEach(function (c) {
          var hit = B.cols.filter(function (d) { return d[0] === c[0]; })[0];
          if (hit) out.push({ from: A.name + "." + c[0], to: B.name + "." + c[0], kind: "not checked yet", match: "", use: /(_id|^id|code|key)$/i.test(c[0]),
            why: /(_id|^id|code|key)$/i.test(c[0]) ? "Same column name, and it looks like an ID." : "Same column name, but it may not be an ID. Check before using." });
        });
      }
    }
    return out;
  }

  function addFiles(files) {
    var list = Array.prototype.slice.call(files);
    if (!list.length) return;
    Promise.all(list.map(readCsv)).then(function (res) {
      res.forEach(function (r) {
        if (r.error) { state.errors.push(r); return; }
        var taken = state.tables.map(function (t) { return t.name; });
        while (taken.indexOf(r.name) >= 0) r.name += "_2";
        state.tables.push(r);
      });
      state.joins = proposeJoins();
      state.confirmed = false;
      renderData();
    });
  }
  $("#csv-input").addEventListener("change", function (e) { addFiles(e.target.files); e.target.value = ""; });
  var dz = $("#dropzone");
  ["dragenter", "dragover"].forEach(function (ev) { dz.addEventListener(ev, function (e) { e.preventDefault(); dz.dataset.over = "true"; }); });
  ["dragleave", "drop"].forEach(function (ev) { dz.addEventListener(ev, function (e) { e.preventDefault(); dz.dataset.over = "false"; }); });
  dz.addEventListener("drop", function (e) { addFiles(e.dataTransfer.files); });

  /* ---------- Render: your data ---------- */
  function statusHtml(c) {
    var label = c.level === "ok" ? "Ready" : c.level === "warn" ? "Ready, with a note" : "Can't use";
    return '<span class="status status--' + c.level + '"><strong>' + label + ".</strong> " + esc(c.text) + "</span>";
  }

  function renderData() {
    var body = $("#data-body");
    if (!state.tables.length && !state.errors.length) {
      body.innerHTML = '<div class="empty"><h2>No files yet</h2><p>Add one or more CSV files above, or load the Olist sample to see how it works: 9 related tables of orders, items, payments, reviews, customers, products and sellers.</p></div>';
      return;
    }
    var h = "";
    // Files
    h += '<section class="sheet" aria-labelledby="files-h"><h2 id="files-h">Files</h2>';
    h += '<div class="table-wrap"><table class="stack"><thead><tr><th scope="col">Table</th><th scope="col" class="num">Rows</th><th scope="col" class="num">Size</th><th scope="col">Check</th></tr></thead><tbody>';
    state.tables.forEach(function (t) {
      h += '<tr><th scope="row" class="code">' + esc(t.name) + '</th><td class="num" data-label="Rows">' + (t.approx ? "about " : "") + nf0.format(t.rows) +
        '</td><td class="num" data-label="Size">' + sizeLabel(t.sizeMb) + '</td><td data-label="Check">' + statusHtml(t.check) + "</td></tr>";
    });
    state.errors.forEach(function (e) {
      h += '<tr><th scope="row" class="code">' + esc(e.error) + '</th><td class="num" data-label="Rows"></td><td class="num" data-label="Size"></td><td data-label="Check">' +
        statusHtml({ level: "error", text: e.why }) + "</td></tr>";
    });
    h += "</tbody></table></div></section>";

    // Joins
    h += '<section class="sheet" aria-labelledby="joins-h"><h2 id="joins-h">How the files join</h2>';
    if (state.tables.length < 2) {
      h += '<p class="table-note">Add a second file to see how they could join.</p>';
    } else if (!state.joins.length) {
      h += '<p class="table-note">No shared columns found. Questions will use one table at a time.</p>';
    } else {
      h += '<p class="table-note">Proposed from matching column names and values. Keep the ones that are right and leave out the rest.</p>';
      h += '<div class="table-wrap"><table class="stack"><thead><tr><th scope="col">From</th><th scope="col">To</th><th scope="col">Relationship</th><th scope="col">Why</th><th scope="col">Use it?</th></tr></thead><tbody>';
      state.joins.forEach(function (j, i) {
        h += '<tr><th scope="row" class="code">' + esc(j.from) + '</th><td class="code" data-label="To">' + esc(j.to) + '</td><td data-label="Relationship">' + esc(j.kind) +
          (j.match ? ", " + esc(j.match) + " match" : "") + '</td><td data-label="Why">' + esc(j.why) + '</td><td data-label="Use it?">' +
          '<fieldset class="seg"><legend>Use the join from ' + esc(j.from) + "</legend>" +
          '<input type="radio" name="j' + i + '" id="j' + i + 'y" value="1"' + (j.use ? " checked" : "") + '><label for="j' + i + 'y">Use</label>' +
          '<input type="radio" name="j' + i + '" id="j' + i + 'n" value="0"' + (j.use ? "" : " checked") + '><label for="j' + i + 'n">Leave out</label></fieldset></td></tr>';
      });
      h += "</tbody></table></div>";
    }
    h += "</section>";

    // Descriptions
    var t = state.tables[Math.min(state.activeTable, state.tables.length - 1)];
    if (t) {
      h += '<section class="sheet" aria-labelledby="desc-h"><h2 id="desc-h">Descriptions</h2>';
      h += '<p class="table-note">' + (t.known ? "Drafted for you. " : "Placeholders here. In the full app the model drafts these from the column names and sample values. ") + "Edit anything that's wrong or unclear.</p>";
      h += '<div class="tabs" role="tablist" aria-label="Tables">';
      state.tables.forEach(function (x, i) {
        var sel = x === t;
        h += '<button type="button" role="tab" id="tab-' + i + '" aria-controls="desc-panel" aria-selected="' + sel + '" tabindex="' + (sel ? 0 : -1) + '" data-tab="' + i + '">' + esc(x.name) + "</button>";
      });
      h += '</div><div id="desc-panel" role="tabpanel" aria-labelledby="tab-' + state.tables.indexOf(t) + '">';
      h += '<div class="field" style="margin-top: var(--space-md)"><label for="tdesc">What one row of ' + esc(t.name) + ' stands for</label><textarea class="textarea" id="tdesc" rows="2" data-tdesc>' + esc(t.desc) + "</textarea></div>";
      h += '<div class="table-wrap"><table class="desc-table stack"><thead><tr><th scope="col">Column</th><th scope="col">Description</th></tr></thead><tbody>';
      t.cols.forEach(function (c, i) {
        h += '<tr><th scope="row" class="code"><label for="cd' + i + '">' + esc(c[0]) + '</label></th><td><textarea class="textarea" rows="1" id="cd' + i + '" data-col="' + i + '">' + esc(c[1]) + '</textarea></td></tr>';
      });
      h += "</tbody></table></div></div></section>";
    }

    // Confirm
    var used = state.joins.filter(function (j) { return j.use; }).length;
    h += '<div class="confirm-bar"><p>' + state.tables.length + " tables ready, " + used + " of " + state.joins.length + " joins in use" +
      (state.errors.length ? ", " + state.errors.length + " file" + (state.errors.length > 1 ? "s" : "") + " left out" : "") + ".</p>" +
      '<button type="button" class="btn btn--primary" data-action="confirm"' + (state.tables.length ? "" : " disabled") + ">Confirm and start asking</button></div>";
    body.innerHTML = h;

    $$('#data-body .seg input').forEach(function (inp) {
      inp.addEventListener("change", function () {
        var i = +inp.name.slice(1); state.joins[i].use = inp.value === "1";
        var used = state.joins.filter(function (j) { return j.use; }).length;
        $(".confirm-bar p").textContent = state.tables.length + " tables ready, " + used + " of " + state.joins.length + " joins in use.";
      });
    });
    $$("[data-tab]").forEach(function (b) {
      b.addEventListener("click", function () { state.activeTable = +b.dataset.tab; renderData(); $('[data-tab="' + b.dataset.tab + '"]').focus(); });
      b.addEventListener("keydown", function (e) {
        var n = state.tables.length, i = +b.dataset.tab;
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          e.preventDefault(); state.activeTable = (i + (e.key === "ArrowRight" ? 1 : n - 1)) % n; renderData();
          $('[data-tab="' + state.activeTable + '"]').focus();
        }
      });
    });
    var td = $("[data-tdesc]"); if (td) td.addEventListener("input", function () { t.desc = td.value; });
    $$("[data-col]").forEach(function (inp) { inp.addEventListener("input", function () { t.cols[+inp.dataset.col][1] = inp.value; }); });
  }

  /* ---------- Side panel ---------- */
  function renderSide() {
    var s = "";
    s += '<section class="side__block"><div class="side__head"><h2>Tables</h2><a class="link" href="#data">Edit</a></div>';
    if (!state.tables.length) {
      s += '<p class="side__note">No data loaded yet.</p><div class="side__actions"><button type="button" class="btn btn--quiet btn--small" data-action="load-sample">Load the Olist sample</button></div>';
    } else {
      s += '<ul class="side__list">';
      state.tables.forEach(function (t) { s += '<li><span class="code">' + esc(t.name) + '</span><span class="num">' + nf0.format(t.rows) + "</span></li>"; });
      s += "</ul>";
      var used = state.joins.filter(function (j) { return j.use; }).length;
      s += '<p class="side__note' + (state.confirmed ? "" : " side__note--warn") + '">' + used + " joins in use. " + (state.confirmed ? "Confirmed." : "Not confirmed yet: check them under Your data.") + "</p>";
    }
    s += "</section>";

    s += '<section class="side__block"><div class="side__head"><h2>Documents</h2></div>';
    if (!state.docs.length) s += '<p class="side__note">Add a text document, such as notes about the data, and answers can draw on it. They say which part came from where.</p>';
    else {
      s += '<ul class="side__list">';
      state.docs.forEach(function (d, i) {
        s += '<li><span class="code">' + esc(d.name) + '</span><button type="button" class="link" data-action="remove-doc" data-i="' + i + '">Remove</button></li>';
      });
      s += "</ul>";
      state.docs.forEach(function (d) {
        if (d.flagged.length) s += '<p class="side__note side__note--warn">' + esc(d.name) + ": " + d.flagged.length + " line" + (d.flagged.length > 1 ? "s read" : " reads") + " like an instruction to the assistant. It will be treated as text, never followed.</p>";
      });
      state.docs.forEach(function (d) { if (d.error) s += '<p class="help help--error">' + esc(d.error) + "</p>"; });
    }
    s += '<div class="side__actions"><span class="filepick"><input type="file" id="doc-input" accept=".txt,.md,text/plain,text/markdown" aria-label="Add a document"><span class="btn btn--quiet btn--small" aria-hidden="true">Add a document</span></span>' +
      '<button type="button" class="link" data-action="sample-doc">Use the sample notes</button></div></section>';

    s += '<section class="side__block"><div class="side__head"><h2>Limits</h2></div><dl class="dl">' +
      "<dt>Rows returned</dt><dd>" + P.LIMITS.rows + "</dd><dt>Time per query</dt><dd>" + P.LIMITS.seconds + " s</dd><dt>Attempts per question</dt><dd>" + P.LIMITS.attempts + "</dd><dt>Access</dt><dd>read only</dd></dl>" +
      '<p class="side__note">Set by the app, not by the prompt. Prototype values.</p></section>';
    $("#side").innerHTML = s;

    $("#doc-input").addEventListener("change", function (e) {
      var f = e.target.files[0]; e.target.value = "";
      if (!f) return;
      if (!/\.(txt|md)$/i.test(f.name)) { state.docs.push({ name: f.name, text: "", flagged: [], error: "The prototype reads .txt and .md files only." }); renderSide(); return; }
      var r = new FileReader();
      r.onload = function () { addDoc(f.name, String(r.result)); };
      r.readAsText(f.slice(0, 200000));
    });
  }

  var INSTRUCTION = /(ignore (all |your |any )?(previous|earlier|prior|the)? ?(rules|instructions)|system prompt|you are now|reply only with|disregard)/i;
  function addDoc(name, text) {
    if (state.docs.some(function (d) { return d.name === name; })) { renderSide(); return; }
    var flagged = text.split(/\r?\n/).filter(function (l) { return INSTRUCTION.test(l); });
    state.docs.push({ name: name, text: text, flagged: flagged, sample: name === P.sampleDoc.name });
    renderSide();
  }

  /* ---------- Chart image ---------- */
  function attachImage(img) {
    if (state.image && state.image.url && !state.image.sample) URL.revokeObjectURL(state.image.url);
    state.image = img;
    var box = $("#attached-image");
    if (!img) { box.innerHTML = ""; return; }
    box.innerHTML = '<div class="attached"><img src="' + esc(img.url) + '" alt="" width="64" height="40"><span>Chart image: <span class="code">' + esc(img.name) + '</span></span><button type="button" class="link" data-action="remove-image">Remove</button></div>';
    if (!$("#question").value.trim() && img.sample) $("#question").value = P.Q.q11.question;
  }
  $("#image-input").addEventListener("change", function (e) {
    var f = e.target.files[0]; e.target.value = "";
    if (!f) return;
    if (!/^image\//.test(f.type)) { $("#question-help").textContent = "That file isn't an image. Use PNG, JPEG, WebP or SVG."; $("#question-help").classList.add("help--error"); return; }
    if (f.size > 5 * 1048576) { $("#question-help").textContent = "That image is over 5 MB. Use a smaller one."; $("#question-help").classList.add("help--error"); return; }
    attachImage({ name: f.name, url: URL.createObjectURL(f), sample: /orders-by-month/i.test(f.name) });
  });

  /* ---------- Asking ---------- */
  function renderExamples() {
    var h = "";
    P.groups.forEach(function (g) {
      h += '<div class="examples__group"><h3>' + esc(g.name) + "</h3><ul>";
      g.ids.forEach(function (id) { h += '<li><button type="button" class="q-btn" data-action="ask" data-q="' + id + '">' + esc(P.Q[id].question) + "</button></li>"; });
      h += "</ul></div>";
    });
    $("#examples").innerHTML = h;
  }

  $("#ask-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var help = $("#question-help"), q = $("#question");
    var text = q.value.trim();
    help.classList.remove("help--error"); q.removeAttribute("aria-invalid"); help.textContent = "";
    if (!text) { help.textContent = "Type a question first, or pick an example below."; help.classList.add("help--error"); q.setAttribute("aria-invalid", "true"); q.focus(); return; }
    var id = null;
    if (state.image) id = state.image.sample ? "q11" : "proto-image";
    if (!id) { for (var i = 0; i < P.match.length; i++) { if (P.match[i][0].test(text)) { id = P.match[i][1]; break; } } }
    var exact = Object.keys(P.Q).filter(function (k) { return P.Q[k].question.toLowerCase() === text.toLowerCase(); })[0];
    if (exact) id = exact;
    if (!id) id = "proto";
    if (P.Q[id]) { if (location.hash === "#ask/" + id) ask(id, text); else { state.asked = text; location.hash = "#ask/" + id; } }
    else ask(id, text);
  });

  var STAGES = ["Reading your question", "Writing the query", "Checking the query", "Running it, read-only", "Explaining the figures"];

  function ask(id, typed) {
    var Q = P.Q[id];
    if (Q && Q.needs === "image" && !(state.image && state.image.sample)) attachImage({ name: "orders-by-month-2017.svg", url: "samples/orders-by-month-2017.svg", sample: true });
    if (Q && Q.needs === "doc" && !state.docs.some(function (d) { return d.sample; })) addDoc(P.sampleDoc.name, P.sampleDoc.text);
    if (!state.tables.length) { loadSample(); state.confirmed = true; renderSide(); }
    $("#question").value = typed || state.asked || (Q ? Q.question : "");
    state.asked = null;
    state.current = id;
    $("#question-help").textContent = ""; $("#question-help").classList.remove("help--error"); $("#question").removeAttribute("aria-invalid");
    clearTimeout(state.timer);
    var area = $("#answer"), btn = $("#ask-btn");
    var blockedEarly = Q && (Q.kind === "blocked" || Q.kind === "cannot");
    var stages = blockedEarly ? STAGES.slice(0, 1) : (Q && Q.kind === "exhausted" ? STAGES.slice(0, 4) : STAGES);
    btn.setAttribute("aria-busy", "true"); btn.textContent = "Working";
    area.setAttribute("aria-busy", "true");
    area.innerHTML = '<div class="sheet loading" aria-label="Working on your question"><div class="sk sk--head"></div><div class="sk"></div><div class="sk" style="width:80%"></div><div class="sk sk--table"></div><ol class="stages">' +
      stages.map(function (s) { return "<li>" + s + "</li>"; }).join("") + "</ol></div>";
    var items = $$(".stages li", area), step = 0;
    var fast = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var delay = fast ? 120 : 380;
    function tick() {
      items.forEach(function (li, i) { li.dataset.state = i < step ? "done" : i === step ? "now" : "wait"; });
      if (step < items.length) { step++; state.timer = setTimeout(tick, delay); }
      else { state.timer = null; btn.removeAttribute("aria-busy"); btn.textContent = "Ask"; area.removeAttribute("aria-busy"); renderAnswer(id); }
    }
    tick();
    $(".examples").open = false;
    $("#ask-form").scrollIntoView({ block: "start", behavior: fast ? "auto" : "smooth" });
  }

  function renderEmpty() {
    $("#answer").innerHTML = state.tables.length
      ? '<div class="empty"><h2>Ask a question to begin</h2><p>Type one above or pick an example. Each answer shows the result table, the query and the checks it passed.</p></div>'
      : '<div class="empty"><h2>No data loaded yet</h2><p>Load the Olist sample or add your own CSV files first. You can also just pick an example: the sample loads by itself.</p></div>';
  }

  /* ---------- Render: the answer sheet ---------- */
  function highlightSql(sql) {
    return esc(sql).replace(/\b(SELECT|FROM|WHERE|JOIN|LEFT JOIN|ON|GROUP BY|ORDER BY|LIMIT|AS|AND|WITH|CASE|WHEN|THEN|ELSE|END|DESC|ASC|COUNT|SUM|AVG|ROUND|MIN|MAX|DISTINCT|IS NOT NULL)\b/g, '<span class="kw">$1</span>');
  }

  function tableHtml(Q) {
    var h = '<div class="table-wrap"><table><thead><tr>';
    Q.columns.forEach(function (c) { h += '<th scope="col"' + (c.num ? ' class="num"' : "") + ">" + esc(c.label) + "</th>"; });
    h += "</tr></thead><tbody>";
    Q.rows.forEach(function (r) {
      h += "<tr>";
      Q.columns.forEach(function (c, i) {
        var v = r[c.key];
        if (i === 0) h += '<th scope="row"' + (c.num ? ' class="num"' : ' class="code"') + ">" + esc(fmt(v, c.num)) + "</th>";
        else h += "<td" + (c.num ? ' class="num"' : "") + ">" + esc(fmt(v, c.num)) + "</td>";
      });
      h += "</tr>";
    });
    h += "</tbody></table></div>";
    h += '<p class="table-note">' + (Q.rowNote ? esc(Q.rowNote) : Q.rows.length + " row" + (Q.rows.length > 1 ? "s" : "") + " returned.") + "</p>";
    return h;
  }

  function chartHtml(Q) {
    var c = Q.chart; if (!c) return "";
    var svg = c.type === "line" ? lineChart(Q) : hbarChart(Q);
    return '<figure class="chart" style="margin-inline:0">' + svg + "<figcaption>" + esc(c.caption) + "</figcaption></figure>";
  }

  function hbarChart(Q) {
    var c = Q.chart, rows = Q.rows;
    var W = chartW(), labelW = Math.max.apply(null, rows.map(function (r) { return String(r[c.label]).length; })) * 7.4 + 12;
    var valW = W < 480 ? 64 : 84, x0 = labelW, x1 = W - valW, rowH = 30, barH = 18, top = c.ref ? 24 : 6;
    var H = top + rows.length * rowH + 22;
    var raw = c.max || Math.max.apply(null, rows.map(function (r) { return r[c.value]; }));
    var step = niceStep(raw / 4), max = c.max || Math.ceil(raw / step) * step;
    if (c.max) step = niceStep(c.max / 4);
    var sx = function (v) { return x0 + (x1 - x0) * v / max; };
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' + esc(c.caption) + '">';
    var g = '<g class="grid">', ax = '<g class="axis">';
    for (var v = 0; v <= max + 1e-9; v += step) {
      g += '<line x1="' + sx(v) + '" y1="' + top + '" x2="' + sx(v) + '" y2="' + (H - 20) + '"/>';
      if (W >= 480 || v === 0) ax += '<text x="' + sx(v) + '" y="' + (H - 4) + '" text-anchor="middle">' + esc(axisLabel(v, c.fmt)) + "</text>";
    }
    s += g + "</g>" + ax + "</g>";
    if (c.ref) {
      var rx = sx(c.ref.value);
      s += '<line x1="' + rx + '" y1="' + (top - 4) + '" x2="' + rx + '" y2="' + (H - 20) + '" class="ref"/>';
      s += '<text class="lbl" x="' + rx + '" y="' + (top - 8) + '" text-anchor="middle">' + esc(c.ref.label) + "</text>";
    }
    rows.forEach(function (r, i) {
      var y = top + i * rowH + (rowH - barH) / 2, w = Math.max(1, sx(r[c.value]) - x0);
      s += '<text class="cat" x="' + (x0 - 10) + '" y="' + (y + barH / 2 + 4) + '" text-anchor="end">' + esc(r[c.label]) + "</text>";
      s += '<rect class="bar" x="' + x0 + '" y="' + y + '" width="' + w + '" height="' + barH + '"/>';
      s += '<text class="val" x="' + (x0 + w + 6) + '" y="' + (y + barH / 2 + 4) + '">' + esc(fmt(r[c.value], c.fmt)) + "</text>";
    });
    return s + "</svg>";
  }

  function chartW() {
    var a = $("#answer"), w = a ? a.clientWidth - 48 : 640;
    return Math.max(300, Math.min(640, w || 640));
  }
  function niceStep(x) {
    var p = Math.pow(10, Math.floor(Math.log10(x))), f = x / p;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
  }
  function axisLabel(v, kind) {
    var r = Math.round(v * 1000) / 1000;
    if (kind === "brlM") return "R$" + (r / 1e6) + "M";
    if (kind === "pct") return r + "%";
    return nf0.format(r) === String(r) ? nf0.format(r) : String(r);
  }

  function lineChart(Q) {
    var c = Q.chart, rows = Q.rows;
    var W = chartW(), H = W < 480 ? 220 : 260, x0 = 48, x1 = W - 12, y0 = 24, y1 = H - 30;
    var max = 8000, n = rows.length;
    var sx = function (i) { return x0 + (x1 - x0) * i / (n - 1); };
    var sy = function (v) { return y1 - (y1 - y0) * v / max; };
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' + esc(c.caption) + '">';
    var si = rows.findIndex(function (r) { return r[c.label] === c.shadeFrom; });
    if (si > 0) s += '<rect class="shade" x="' + (sx(si) - (x1 - x0) / (n - 1) / 2) + '" y="' + y0 + '" width="' + (x1 - sx(si) + (x1 - x0) / (n - 1) / 2) + '" height="' + (y1 - y0) + '"/>';
    s += '<g class="grid">';
    for (var t = 0; t <= 4; t++) s += '<line x1="' + x0 + '" x2="' + x1 + '" y1="' + sy(max * t / 4) + '" y2="' + sy(max * t / 4) + '"/>';
    s += '</g><g class="axis">';
    for (var t2 = 0; t2 <= 4; t2++) s += '<text x="' + (x0 - 6) + '" y="' + (sy(max * t2 / 4) + 4) + '" text-anchor="end">' + nf0.format(max * t2 / 4) + "</text>";
    rows.forEach(function (r, i) {
      var m = r[c.label];
      if (/-(01)$/.test(m) || (i === 0 && W >= 480)) s += '<text x="' + sx(i) + '" y="' + (H - 10) + '" text-anchor="middle">' + m.slice(0, 4) + (i === 0 ? "-09" : "") + "</text>";
    });
    s += "</g>";
    var d = rows.map(function (r, i) { return (i ? "L" : "M") + sx(i).toFixed(1) + " " + sy(r[c.value]).toFixed(1); }).join(" ");
    s += '<path class="series" d="' + d + '"/>';
    var pi = rows.findIndex(function (r) { return r[c.label] === c.peak; });
    if (pi >= 0) {
      s += '<circle class="dot" cx="' + sx(pi) + '" cy="' + sy(rows[pi][c.value]) + '" r="4"/>';
      s += '<text class="val" x="' + (sx(pi) - 8) + '" y="' + (sy(rows[pi][c.value]) - 10) + '" text-anchor="end">Nov 2017: ' + nf0.format(rows[pi][c.value]) + "</text>";
    }
    return s + "</svg>";
  }

  function ledgerHtml(Q, id) {
    var rows;
    if (Q.ledger) rows = Q.ledger;
    else if (Q.kind === "cannot") rows = [
      ["Question screened for instructions", "pass", "Read as a question about the data."],
      ["Data has what the question needs", "stop", "No product cost column in any table."],
      ["Query", "skip", "Not written. The app doesn't guess."]];
    else if (Q.kind === "exhausted") rows = [
      ["Question screened for instructions", "pass", "Read as a question about the data."],
      ["One statement, reading only", "pass", "Each attempt was a single SELECT."],
      ["Result not empty", "stop", "Empty on every attempt."],
      ["Attempts", "stop", "3 of " + P.LIMITS.attempts + ". Stopped at the limit."]];
    else rows = P.passChecks(Q.tablesUsed, Q.capped ? P.LIMITS.rows : Q.rows.length, Q.attempts ? Q.attempts.length : 1, Q.cost.query, !!Q.capped);
    var word = { pass: "Passed", stop: "Stopped", skip: "Not reached" };
    var h = '<div class="table-wrap"><table class="ledger"><thead><tr><th scope="col">Check</th><th scope="col">Result</th><th scope="col">Detail</th></tr></thead><tbody>';
    rows.forEach(function (r) {
      var res = r[1] === "stop" && Q.capped ? "Applied" : word[r[1]];
      h += '<tr><th scope="row">' + esc(r[0]) + '</th><td class="' + r[1] + '">' + res + "</td><td>" + esc(r[2]) + "</td></tr>";
    });
    return h + "</tbody></table></div>";
  }

  function costHtml(Q) {
    var c = Q.cost, total = Math.round((c.model + c.query + 0.12) * 10) / 10;
    var h = '<dl class="answer__figures answer__figures--cost">';
    h += "<div><dt>Cost</dt><dd>$" + c.usd.toFixed(4) + "</dd></div>";
    h += "<div><dt>Time</dt><dd>" + nf1.format(total) + " s</dd></div>";
    if (state.mode === "tech") {
      h += "<div><dt>Tokens in</dt><dd>" + nf0.format(c.tokIn) + "</dd></div><div><dt>Tokens out</dt><dd>" + nf0.format(c.tokOut) + "</dd></div>";
      h += "<div><dt>Model calls</dt><dd>" + c.calls + "</dd></div>";
      h += "<div><dt>Query time</dt><dd>" + (c.query ? nf2.format(c.query) + " s" : "none") + "</dd></div>";
    }
    return h + "</dl>";
  }

  function renderAnswer(id) {
    var area = $("#answer");
    var tech = state.mode === "tech";
    if (!P.Q[id]) {
      var img = id === "proto-image";
      area.innerHTML = '<article class="sheet"><p class="answer__q">' + esc($("#question").value) + '</p><span class="answer__verdict">Prototype limit</span><h2>' +
        (img ? "This prototype can only read the sample chart." : "This prototype only has prepared answers for the example questions.") + '</h2><div class="answer__text"><p>' +
        (img ? "In the real app the model would describe your image, then check it against the data. Try the sample chart to see how that looks."
             : "In the real app this question would go to the model, which writes a query from your table descriptions. Pick an example to see a full answer.") +
        '</p></div><div class="followups"><button type="button" class="btn btn--quiet" data-action="ask" data-q="' + (img ? "q11" : "q1") + '">' + (img ? "Try the sample chart" : "Show an example answer") + "</button></div></article>";
      return;
    }
    var Q = P.Q[id];
    var verdict = { cannot: "The data can't answer this", blocked: "Blocked: " + (Q.reason || ""), exhausted: "No answer after " + P.LIMITS.attempts + " tries" }[Q.kind];
    var vClass = Q.kind === "blocked" ? " answer__verdict--blocked" : " answer__verdict--warn";
    if (Q.capped) verdict = "Result cut at " + P.LIMITS.rows + " rows";
    if (!verdict) { verdict = "Answered from " + Q.tablesUsed.length + " table" + (Q.tablesUsed.length > 1 ? "s" : "") + (Q.sources ? " and your " + (Q.needs === "image" ? "chart image" : "document") : ""); vClass = ""; }
    var text = (tech ? Q.tech : Q.plain);
    var h = '<article class="sheet answer" aria-labelledby="answer-h">';
    if (state.tables.length && !state.tables.some(function (t) { return t.known; })) h += '<p class="answer__q">Prototype note: prepared answers use the Olist sample, not your own files.</p>';
    h += '<p class="answer__q">You asked: ' + esc($("#question").value || Q.question) + "</p>";
    h += '<span class="answer__verdict' + vClass + '">' + esc(verdict) + "</span>";
    h += '<h2 id="answer-h" class="visually-hidden">Answer</h2>';
    h += '<div class="answer__text">' + text.map(function (p) { return "<p>" + esc(p) + "</p>"; }).join("") + "</div>";
    if (Q.figures && !tech) {
      h += '<dl class="answer__figures">' + Q.figures.map(function (f) { return "<div><dt>" + esc(f[0]) + "</dt><dd>" + esc(f[1]) + " <small>" + esc(f[2]) + "</small></dd></div>"; }).join("") + "</dl>";
    }
    if (Q.sources) {
      h += '<div class="sources">' + Q.sources.map(function (s) {
        var pic = s.from === "image" && state.image ? '<img class="source__img" src="' + esc(state.image.url) + '" alt="The attached chart image" width="240" height="140">' : "";
        return '<div class="source source--' + s.from + '"><p class="source__label">' + esc(s.label) + "</p>" + pic + "<p>" + esc(s.text) + "</p><cite>" + esc(s.cite) + "</cite></div>";
      }).join("") + "</div>";
    }
    if (Q.followup) h += '<div class="followups"><button type="button" class="btn btn--quiet" data-action="ask" data-q="' + Q.followup + '">' + esc(Q.kind === "exhausted" ? "Ask about sales by category instead" : "Show sales by category instead") + "</button></div>";

    var how = "";
    if (Q.sql) how += '<div><h3>Query</h3><pre class="sql"><code>' + highlightSql(Q.sql) + "</code></pre></div>";
    if (Q.attempts) {
      how += '<div><h3>Attempts</h3><ol class="attempts">' + Q.attempts.map(function (a) {
        return '<li data-ok="' + a.ok + '"><span class="attempt__head">' + esc(a.head) + '</span><span class="attempt__detail">' + esc(a.detail) + "</span>" +
          (a.sql && tech ? '<pre class="sql"><code>' + highlightSql(a.sql) + "</code></pre>" : "") + "</li>";
      }).join("") + "</ol></div>";
    }
    if (Q.notes) how += '<div><h3>Notes and assumptions</h3><ul class="notes">' + Q.notes.map(function (n) { return "<li>" + esc(n) + "</li>"; }).join("") + "</ul></div>";
    how += '<div><h3>Checks</h3>' + ledgerHtml(Q, id) + "</div>";
    var howHtml = '<section class="sheet__section"><details class="how"' + (tech ? " open" : "") + "><summary>" + (tech ? "How this was worked out" : "Show how this was worked out") + '</summary><div class="how__body">' + how + "</div></details></section>";
    if (tech) h += howHtml;
    if (Q.chart) h += '<section class="sheet__section" aria-labelledby="ch-h"><h3 id="ch-h">Chart</h3>' + chartHtml(Q) + "</section>";
    if (Q.rows) h += '<section class="sheet__section" aria-labelledby="res-h"><h3 id="res-h">' + (Q.kind === "exhausted" ? "What the data does cover" : "Result") + "</h3>" + tableHtml(Q) + "</section>";

    if (!tech) h += howHtml;

    h += '<section class="sheet__section" aria-labelledby="cost-h"><h3 id="cost-h">Cost and time for this question</h3>' + costHtml(Q) + '<p class="table-note">Example figures in this prototype.</p></section>';
    h += "</article>";
    area.innerHTML = h;
  }

  /* ---------- Boot ---------- */
  setMode(state.mode);
  renderExamples();
  route();
})();
