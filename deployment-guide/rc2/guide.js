/* SSY TraceWeave · 部署与使用指南 — offline progressive interactions. No dependencies, no network. */
(function () {
  "use strict";
  var doc = document;
  var root = doc.documentElement;
  var reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var CHECK_KEY = "ssy-tw-guide:checks:v1";
  var $ = function (sel, ctx) { return (ctx || doc).querySelector(sel); };
  var $$ = function (sel, ctx) { return Array.prototype.slice.call((ctx || doc).querySelectorAll(sel)); };
  var live = $("#srStatus");
  function announce(message) { if (live) live.textContent = message; }

  /* ---------- Reading progress & active outline ---------- */
  var progress = $("#readingProgress");
  var toTop = $("#toTop");
  var currentLabel = $("#currentLabel");
  var spyItems = $$("[data-spy]");
  var spyLinks = {};
  $$(".toc a[data-target]").forEach(function (a) { spyLinks[a.getAttribute("data-target")] = a; });
  var ticking = false;
  function updateScrollUI() {
    ticking = false;
    var max = Math.max(1, root.scrollHeight - window.innerHeight);
    var pct = Math.max(0, Math.min(1, window.scrollY / max));
    if (progress) progress.style.transform = "scaleX(" + pct.toFixed(4) + ")";
    if (toTop) toTop.classList.toggle("is-visible", window.scrollY > 880);
    var current = spyItems[0] || null;
    for (var i = 0; i < spyItems.length; i++) {
      if (spyItems[i].getBoundingClientRect().top <= 142) current = spyItems[i]; else break;
    }
    if (current) {
      var id = current.id;
      for (var key in spyLinks) {
        if (Object.prototype.hasOwnProperty.call(spyLinks, key)) {
          if (key === id) spyLinks[key].setAttribute("aria-current", "true");
          else spyLinks[key].removeAttribute("aria-current");
        }
      }
      if (currentLabel) currentLabel.textContent = current.getAttribute("data-label") || current.getAttribute("data-search-title") || "";
    }
  }
  function requestScrollUI() { if (!ticking) { ticking = true; window.requestAnimationFrame(updateScrollUI); } }
  window.addEventListener("scroll", requestScrollUI, { passive: true });
  window.addEventListener("resize", requestScrollUI);
  updateScrollUI();

  if (toTop) {
    toTop.addEventListener("click", function () {
      window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
      var brand = $(".spine-brand");
      if (brand && window.innerWidth > 1100) { brand.focus({ preventScroll: true }); }
    });
  }

  /* ---------- Mobile sidebar ---------- */
  var sidebar = $("#sidebar");
  var backdrop = $("#sidebarBackdrop");
  var menuBtn = $("#menuBtn");
  var closeBtn = $("#sidebarClose");
  function sidebarOpen() { return sidebar && sidebar.classList.contains("is-open"); }
  function openSidebar() {
    if (!sidebar) return;
    sidebar.classList.add("is-open");
    if (backdrop) backdrop.classList.add("is-open");
    if (menuBtn) menuBtn.setAttribute("aria-expanded", "true");
    if (closeBtn) closeBtn.focus({ preventScroll: true });
  }
  function closeSidebar(restore) {
    if (!sidebar) return;
    sidebar.classList.remove("is-open");
    if (backdrop) backdrop.classList.remove("is-open");
    if (menuBtn) menuBtn.setAttribute("aria-expanded", "false");
    if (restore !== false && menuBtn && window.innerWidth <= 1100) menuBtn.focus({ preventScroll: true });
  }
  if (menuBtn) menuBtn.addEventListener("click", function () { if (sidebarOpen()) closeSidebar(); else openSidebar(); });
  if (closeBtn) closeBtn.addEventListener("click", function () { closeSidebar(); });
  if (backdrop) backdrop.addEventListener("click", function () { closeSidebar(); });
  $$(".toc a").forEach(function (a) { a.addEventListener("click", function () { if (sidebarOpen()) closeSidebar(false); }); });
  window.addEventListener("resize", function () { if (window.innerWidth > 1100 && sidebarOpen()) closeSidebar(false); });

  /* ---------- Copy code ---------- */
  function legacyCopy(text) {
    var ta = doc.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed"; ta.style.left = "-9999px"; ta.style.top = "0";
    doc.body.appendChild(ta);
    ta.select();
    var ok = false;
    try { ok = doc.execCommand("copy"); } catch (err) { ok = false; }
    doc.body.removeChild(ta);
    return ok;
  }
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).catch(function () {
        return legacyCopy(text) ? Promise.resolve() : Promise.reject(new Error("copy failed"));
      });
    }
    return legacyCopy(text) ? Promise.resolve() : Promise.reject(new Error("copy failed"));
  }
  $$(".copy-btn").forEach(function (btn) {
    var timer = null;
    btn.addEventListener("click", function () {
      var block = btn.closest(".codeblock");
      var pre = block ? $("pre", block) : null;
      if (!pre) return;
      var label = $(".copy-label", btn);
      copyText(pre.innerText.replace(/\s+$/, "")).then(function () {
        btn.classList.add("copied");
        if (label) label.textContent = "已复制";
        announce("命令已复制到剪贴板");
        window.clearTimeout(timer);
        timer = window.setTimeout(function () { btn.classList.remove("copied"); if (label) label.textContent = "复制"; }, 1700);
      }).catch(function () {
        if (label) label.textContent = "请手动复制";
        announce("无法自动复制，请选中命令后手动复制");
        window.clearTimeout(timer);
        timer = window.setTimeout(function () { if (label) label.textContent = "复制"; }, 2400);
      });
    });
  });

  /* ---------- Trial checklist (local only) ---------- */
  var checks = $$("input.trial-check");
  var stored = {};
  try { stored = JSON.parse(window.localStorage.getItem(CHECK_KEY) || "{}") || {}; } catch (err) { stored = {}; }
  function saveChecks() {
    var data = {};
    checks.forEach(function (c) { if (c.checked) data[c.id] = true; });
    try { window.localStorage.setItem(CHECK_KEY, JSON.stringify(data)); } catch (err) { /* file:// or private mode: tick remains for this view only */ }
  }
  function updateCheckCount() {
    var done = checks.filter(function (c) { return c.checked; }).length;
    $$("[data-check-progress]").forEach(function (el) { el.textContent = String(done); });
    $$("[data-check-total]").forEach(function (el) { el.textContent = String(checks.length); });
  }
  checks.forEach(function (c) {
    if (stored && stored[c.id]) c.checked = true;
    c.addEventListener("change", function () { saveChecks(); updateCheckCount(); });
  });
  updateCheckCount();
  var resetBtn = $("#resetChecks");
  if (resetBtn) resetBtn.addEventListener("click", function () {
    checks.forEach(function (c) { c.checked = false; });
    try { window.localStorage.removeItem(CHECK_KEY); } catch (err) { /* ignore */ }
    updateCheckCount();
    announce("本指南的阅读勾选已清除");
  });

  /* ---------- Print ---------- */
  $$(".print-trigger").forEach(function (b) {
    b.addEventListener("click", function () {
      if (searchDialog && searchDialog.open) searchDialog.close();
      window.print();
    });
  });
  window.addEventListener("beforeprint", function () {
    if (sidebarOpen()) closeSidebar(false);
  });

  /* ---------- Offline quick search dialog ---------- */
  var searchDialog = $("#searchDialog");
  var searchInput = $("#searchInput");
  var searchResults = $("#searchResults");
  var searchEmpty = $("#searchEmpty");
  var searchHint = $("#searchHint");
  var searchOpeners = $$("[data-open-search]");
  var entries = [];
  $$("[data-search-title]").forEach(function (el) {
    if (!el.id) return;
    var isRoute = el.classList.contains("route");
    entries.push({
      id: el.id,
      no: isRoute ? (el.dataset.routeNo || "→") : (el.dataset.spy ? (el.dataset.spyNo || "·") : "·"),
      kind: isRoute ? "试用路线" : (el.dataset.searchKind || "章节"),
      title: el.getAttribute("data-search-title") || "",
      subtitle: el.getAttribute("data-search-sub") || "",
      hay: (el.getAttribute("data-search-title") + " " + (el.getAttribute("data-search-keywords") || "") + " " + el.textContent).toLowerCase()
    });
  });
  var activeIndex = 0;
  function currentEntries() {
    var q = (searchInput && searchInput.value || "").trim().toLowerCase();
    if (!q) return entries.slice(0, 9);
    var terms = q.split(/\s+/).filter(Boolean);
    var scored = [];
    entries.forEach(function (e, idx) {
      var ok = terms.every(function (t) { return e.hay.indexOf(t) !== -1; });
      if (!ok) return;
      var title = e.title.toLowerCase();
      var score = 0;
      if (title === q) score += 100;
      if (title.indexOf(q) !== -1) score += 35;
      terms.forEach(function (t) { if (title.indexOf(t) !== -1) score += 12; });
      if (e.subtitle && e.subtitle.toLowerCase().indexOf(q) !== -1) score += 6;
      scored.push({ e: e, score: score, idx: idx });
    });
    scored.sort(function (a, b) { return b.score - a.score || a.idx - b.idx; });
    return scored.slice(0, 12).map(function (s) { return s.e; });
  }
  function paintActive() {
    $$(".search-result", searchResults).forEach(function (el, i) {
      var active = i === activeIndex;
      el.classList.toggle("is-active", active);
      el.setAttribute("aria-selected", active ? "true" : "false");
      if (active) { el.id = "search-option-" + i; if (searchInput) searchInput.setAttribute("aria-activedescendant", el.id); el.scrollIntoView({ block: "nearest" }); }
      else el.id = "";
    });
  }
  function renderSearch() {
    if (!searchResults) return;
    var list = currentEntries();
    activeIndex = Math.min(activeIndex, Math.max(0, list.length - 1));
    searchResults.textContent = "";
    list.forEach(function (e, i) {
      var li = doc.createElement("li");
      li.setAttribute("role", "presentation");
      var b = doc.createElement("button");
      b.type = "button"; b.className = "search-result"; b.setAttribute("role", "option"); b.dataset.target = e.id;
      var no = doc.createElement("span"); no.className = "rs-no"; no.textContent = e.no;
      var main = doc.createElement("span"); main.className = "rs-main";
      var s = doc.createElement("strong"); s.textContent = e.title;
      var sm = doc.createElement("small"); sm.textContent = e.subtitle || e.kind;
      main.appendChild(s); main.appendChild(sm);
      var k = doc.createElement("span"); k.className = "rs-kind"; k.textContent = e.kind;
      b.appendChild(no); b.appendChild(main); b.appendChild(k);
      b.addEventListener("click", function () { goToSearch(e.id); });
      b.addEventListener("mousemove", function () { var idx = $$(".search-result", searchResults).indexOf(b); if (idx !== -1 && idx !== activeIndex) { activeIndex = idx; paintActive(); } });
      li.appendChild(b); searchResults.appendChild(li);
    });
    var has = list.length > 0;
    if (searchEmpty) searchEmpty.hidden = has;
    if (searchResults) searchResults.hidden = !has;
    if (searchHint) searchHint.textContent = (searchInput && searchInput.value.trim()) ? (has ? "找到 " + list.length + " 个相关位置" : "未找到匹配位置") : "可搜索：聚焦追溯、VSIX、端口、Safari 打印、校验失败、DOORS";
    paintActive();
  }
  function goToSearch(id) {
    var target = doc.getElementById(id);
    if (!target) return;
    if (searchDialog && searchDialog.open) searchDialog.close();
    if (/^route-/.test(id) && sidebarOpen()) closeSidebar(false);
    window.setTimeout(function () {
      target.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
      try { if (history.replaceState) history.replaceState(null, "", "#" + id); } catch (err) { /* file:// may restrict history: scrolling still works */ }
    }, 30);
  }
  function openSearch() {
    if (!searchDialog) return;
    if (sidebarOpen()) closeSidebar(false);
    if (typeof searchDialog.showModal === "function") {
      if (!searchDialog.open) searchDialog.showModal();
    } else { searchDialog.setAttribute("open", ""); }
    if (searchInput) { searchInput.value = ""; searchInput.focus(); }
    activeIndex = 0; renderSearch();
  }
  function closeSearch() {
    if (!searchDialog) return;
    if (typeof searchDialog.close === "function") { if (searchDialog.open) searchDialog.close(); } else searchDialog.removeAttribute("open");
  }
  if (searchDialog) {
    searchOpeners.forEach(function (b) { b.addEventListener("click", openSearch); });
    searchDialog.addEventListener("click", function (ev) { if (ev.target === searchDialog) closeSearch(); });
    searchDialog.addEventListener("close", function () { if (lastSearchOpener) lastSearchOpener.focus({ preventScroll: true }); });
    var searchClose = $(".search-close", searchDialog);
    if (searchClose) searchClose.addEventListener("click", closeSearch);
    if (searchInput) {
      var lastSearchOpener = null;
      searchOpeners.forEach(function (b) { b.addEventListener("click", function () { lastSearchOpener = b; }); });
      searchInput.addEventListener("input", function () { activeIndex = 0; renderSearch(); });
      searchInput.addEventListener("keydown", function (ev) {
        var list = $$(".search-result", searchResults);
        if (ev.key === "ArrowDown") { ev.preventDefault(); if (list.length) { activeIndex = (activeIndex + 1) % list.length; paintActive(); } }
        else if (ev.key === "ArrowUp") { ev.preventDefault(); if (list.length) { activeIndex = (activeIndex - 1 + list.length) % list.length; paintActive(); } }
        else if (ev.key === "Enter") { ev.preventDefault(); if (list[activeIndex]) goToSearch(list[activeIndex].dataset.target); }
      });
      var searchForm = $("#searchForm");
      if (searchForm) searchForm.addEventListener("submit", function (ev) { ev.preventDefault(); var list = $$(".search-result", searchResults); if (list[activeIndex]) goToSearch(list[activeIndex].dataset.target); });
      renderSearch();
    }
  }
  doc.addEventListener("keydown", function (ev) {
    var target = ev.target || {};
    var tag = (target.tagName || "").toLowerCase();
    var typing = tag === "input" || tag === "textarea" || tag === "select" || target.isContentEditable;
    if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && (ev.key || "").toLowerCase() === "k") {
      ev.preventDefault();
      if (searchDialog && searchDialog.open) closeSearch(); else openSearch();
      return;
    }
    if (ev.key === "Escape") {
      if (searchDialog && searchDialog.open) { ev.preventDefault(); closeSearch(); return; }
      if (sidebarOpen()) { ev.preventDefault(); closeSidebar(); return; }
    }
  });
  // Platform-aware key label.
  var isMac = /Mac|iPhone|iPad|iPod/i.test(navigator.platform || navigator.userAgent || "");
  $$("[data-kbd-search]").forEach(function (el) { el.textContent = isMac ? "⌘ K" : "Ctrl K"; });
  $$("[data-kbd-mod]").forEach(function (el) { el.textContent = isMac ? "⌘" : "Ctrl"; });
})();
