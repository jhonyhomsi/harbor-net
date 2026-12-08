/* Shared helpers for the MikroTik pages. Classic script, exposed as window.MT.
   Loads the signed-in session first; every change carries its CSRF token. */
(function () {
  'use strict';

  var A = window.HarborAPI;
  var state = { csrf: '', username: '' };
  var waiting = [];
  var loaded = false;

  function toLogin() {
    var next = window.location.pathname + window.location.search;
    window.location.replace('/login?next=' + encodeURIComponent(next));
  }

  function detailText(detail) {
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      return detail.map(function (x) { return x && x.msg ? String(x.msg) : ''; })
        .filter(function (s) { return s; }).join('; ');
    }
    if (detail && typeof detail === 'object' && typeof detail.message === 'string') return detail.message;
    return '';
  }

  // Same error shape as HarborAPI (status, detail, data), so A.errorText works.
  async function api(method, path, body) {
    var opts = { method: method, headers: {}, credentials: 'same-origin' };
    if (method !== 'GET') opts.headers['X-CSRF-Token'] = state.csrf;
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    var res;
    try {
      res = await fetch('/api' + path, opts);
    } catch (e) {
      var netErr = new Error('Network error');
      netErr.status = 0;
      netErr.detail = null;
      netErr.data = null;
      throw netErr;
    }
    var text = await res.text();
    var data = null;
    if (text) {
      try { data = JSON.parse(text); } catch (e) { data = text; }
    }
    if (res.status === 401) toLogin();
    if (!res.ok) {
      var detail = res.statusText || 'Request failed';
      if (data && typeof data === 'object' && data.detail !== undefined && data.detail !== null) detail = data.detail;
      var err = new Error(detailText(detail) || 'Request failed');
      err.status = res.status;
      err.detail = detail;
      err.data = data;
      throw err;
    }
    return data;
  }

  function ready(fn) {
    if (loaded) fn(); else waiting.push(fn);
  }

  function note(node, text, kind) {
    if (!node) return;
    node.textContent = text || '';
    if (kind) node.setAttribute('data-kind', kind); else node.removeAttribute('data-kind');
    node.style.display = text ? '' : 'none';
  }

  function routerId() {
    var v = new URLSearchParams(window.location.search).get('router') || '';
    return /^[0-9]{1,9}$/.test(v) ? Number(v) : 0;
  }

  function button(text, className, onClick) {
    var b = A.el('button', className || 'mt-mini', text);
    b.setAttribute('type', 'button');
    if (onClick) b.addEventListener('click', onClick);
    return b;
  }

  function clear(node) {
    while (node && node.firstChild) node.removeChild(node.firstChild);
  }

  function init() {
    A.get('/auth/session').then(function (info) {
      if (!info || !info.authenticated) { toLogin(); return; }
      state.csrf = info.csrf_token;
      state.username = info.username;
      A.setText('#mt-user', info.username);
      loaded = true;
      waiting.splice(0).forEach(function (fn) { fn(); });
    }).catch(function (err) {
      A.showError(A.errorText(err));
    });
    var out = document.getElementById('mt-signout');
    if (out) {
      out.addEventListener('click', function () {
        var leave = function () { window.location.replace('/login'); };
        api('POST', '/auth/logout', {}).then(leave, leave);
      });
    }
  }

  window.MT = {
    api: api, ready: ready, note: note, routerId: routerId, button: button, clear: clear, state: state
  };
  init();
})();
