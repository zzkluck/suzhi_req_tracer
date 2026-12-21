/* SSY TraceWeave delivery report — small progressive enhancements. No network, no dependencies. */
(function () {
  'use strict';
  var docEl = document.documentElement;
  docEl.classList.add('js');
  var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  var railLinks = Array.prototype.slice.call(document.querySelectorAll('.rail .toc a[href^="#"]'));
  var sections = railLinks.map(function (a) { return document.getElementById(a.getAttribute('href').slice(1)); }).filter(Boolean);
  var progressBar = document.getElementById('progressBar');
  var topbarTitle = document.getElementById('topbarTitle');
  var topbarNo = document.getElementById('topbarNo');
  var defaultTitle = topbarTitle ? topbarTitle.textContent : '';
  var defaultNo = topbarNo ? topbarNo.textContent : '';
  var currentId = null;
  var ticking = false;

  function setActive(id) {
    if (id === currentId) return;
    currentId = id;
    railLinks.forEach(function (a) {
      var on = a.getAttribute('href') === '#' + id;
      if (on) { a.setAttribute('aria-current', 'true'); } else { a.removeAttribute('aria-current'); }
      var item = a.closest('li');
      if (item) { item.classList.toggle('is-active', on); }
    });
    if (!topbarTitle) return;
    var active = railLinks.filter(function (a) { return a.getAttribute('href') === '#' + id; })[0];
    if (active) {
      var label = active.querySelector('.toc-label');
      var num = active.querySelector('.num');
      topbarTitle.textContent = label ? label.textContent : defaultTitle;
      topbarNo.textContent = num ? num.textContent : defaultNo;
    } else {
      topbarTitle.textContent = defaultTitle;
      topbarNo.textContent = defaultNo;
    }
  }

  function updateScrollState() {
    ticking = false;
    var y = window.scrollY || window.pageYOffset || 0;
    var doc = document.documentElement;
    var max = Math.max(1, (doc.scrollHeight - window.innerHeight));
    var ratio = Math.min(1, Math.max(0, y / max));
    if (progressBar) progressBar.style.transform = 'scaleX(' + ratio.toFixed(4) + ')';
    if (!sections.length) return;
    var probe = y + Math.min(window.innerHeight * 0.34, 300);
    var activeId = null;
    for (var i = 0; i < sections.length; i += 1) {
      var top = sections[i].getBoundingClientRect().top + y;
      if (top <= probe) activeId = sections[i].id;
    }
    if (y > 40 && !activeId) activeId = sections[0].id;
    if (activeId) { setActive(activeId); } else if (currentId !== null) {
      currentId = null;
      railLinks.forEach(function (a) { a.removeAttribute('aria-current'); });
      if (topbarTitle) { topbarTitle.textContent = defaultTitle; topbarNo.textContent = defaultNo; }
    }
  }
  function requestUpdate() {
    if (ticking) return;
    ticking = true;
    window.requestAnimationFrame(updateScrollState);
  }
  if (railLinks.length) {
    window.addEventListener('scroll', requestUpdate, { passive: true });
    window.addEventListener('resize', requestUpdate);
    updateScrollState();
  }

  // Print / save as PDF. Buttons stay hidden (class js-only + CSS) when JS is unavailable.
  Array.prototype.forEach.call(document.querySelectorAll('[data-print]'), function (btn) {
    btn.hidden = false;
    btn.addEventListener('click', function () { window.print(); });
  });

  // Toast + copy helper
  var toast = document.getElementById('toast');
  var toastTimer = null;
  function showToast(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add('is-visible');
    if (toastTimer) window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () { toast.classList.remove('is-visible'); }, 2200);
  }
  function legacyCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    ta.style.top = '0';
    document.body.appendChild(ta);
    ta.select();
    var ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    document.body.removeChild(ta);
    return ok;
  }
  Array.prototype.forEach.call(document.querySelectorAll('.copy-btn[data-copy-target]'), function (btn) {
    if (!btn.hasAttribute('hidden')) btn.hidden = false;
    btn.addEventListener('click', function () {
      var target = document.getElementById(btn.getAttribute('data-copy-target'));
      if (!target) return;
      var text = (target.textContent || '').trim();
      var label = btn.querySelector('.copy-label');
      var original = label ? label.textContent : '复制';
      function done(ok) {
        if (label) label.textContent = ok ? '已复制' : '请手动复制';
        btn.classList.toggle('copied', ok);
        showToast(ok ? 'SHA-256 已复制到剪贴板' : '当前环境不允许写入剪贴板，请手动选择并复制');
        window.setTimeout(function () {
          if (label) label.textContent = original;
          btn.classList.remove('copied');
        }, 1800);
      }
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(legacyCopy(text)); });
      } else {
        done(legacyCopy(text));
      }
    });
  });

  // Mobile table of contents dialog (built from the same list as the desktop rail).
  var dialog = document.getElementById('tocDialog');
  var openTocBtn = document.querySelector('.btn-toc');
  if (dialog && openTocBtn && typeof dialog.showModal === 'function') {
    var dialogNav = dialog.querySelector('nav');
    if (dialogNav && !dialogNav.querySelector('a')) {
      var list = document.createElement('ol');
      list.className = 'toc';
      railLinks.forEach(function (a) {
        var li = document.createElement('li');
        var copy = a.cloneNode(true);
        copy.removeAttribute('aria-current');
        li.appendChild(copy);
        list.appendChild(li);
      });
      dialogNav.appendChild(list);
    }
    openTocBtn.addEventListener('click', function () { dialog.showModal(); });
    dialog.addEventListener('click', function (event) {
      if (event.target === dialog) dialog.close();
      var link = event.target.closest ? event.target.closest('a[href^="#"]') : null;
      if (link) dialog.close();
    });
    var closeBtn = dialog.querySelector('.toc-dialog-close');
    if (closeBtn) closeBtn.addEventListener('click', function () { dialog.close(); });
  } else if (openTocBtn) {
    openTocBtn.hidden = true;
  }

  // Reveal hash text inside hidden/copy targets cleanly if page is printed; nothing to do.
  if (reduceMotion) { docEl.classList.add('reduced-motion'); }
})();
