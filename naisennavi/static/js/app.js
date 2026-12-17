// SPDX-License-Identifier: AGPL-3.0-or-later
// 内線ナビ — 画面の小さな補助（外部ライブラリは htmx / Bootstrap を同梱）
(function () {
  // 「/」キーで検索欄へ
  document.addEventListener('keydown', function (e) {
    if (e.key === '/' && !/input|textarea|select/i.test(document.activeElement.tagName)) {
      var q = document.querySelector('input[name=q]');
      if (q) { e.preventDefault(); q.focus(); q.select(); }
    }
  });
  // 確認ダイアログ
  document.addEventListener('submit', function (e) {
    var msg = e.target.getAttribute('data-confirm');
    if (msg && !window.confirm(msg)) { e.preventDefault(); }
  });
  // コピー
  document.addEventListener('click', function (e) {
    var btn = e.target.closest('[data-copy]');
    if (!btn) return;
    var el = document.querySelector(btn.getAttribute('data-copy'));
    if (!el) return;
    el.select ? el.select() : null;
    var text = el.value || el.textContent;
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text);
    } else {
      document.execCommand('copy');
    }
    btn.textContent = 'コピーしました';
  });
  // 検索中は URL を更新（戻るボタンで結果に戻れるように）
  document.body.addEventListener('htmx:afterRequest', function (e) {
    var input = document.querySelector('#live-q');
    if (input && e.detail.target && e.detail.target.id === 'results') {
      var u = new URL(window.location.href);
      if (input.value) { u.searchParams.set('q', input.value); } else { u.searchParams.delete('q'); }
      if (u.pathname.endsWith('/search')) { history.replaceState(null, '', u.toString()); }
    }
  });
})();
