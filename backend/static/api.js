/* HarborAPI: shared helpers for the Harbor Net console pages.
   Classic script, no build step. Exposed as window.HarborAPI. */
(function () {
  'use strict';

  const NETWORK_MSG = 'Could not reach the Harbor Net server. Check that the backend is running, then try again.';

  // Non-2xx responses reject with an Error carrying:
  //   err.status  HTTP status code (0 when the request never reached the server)
  //   err.detail  the server's JSON "detail" as sent: a string, or an object such as
  //               {code, feature, message, next_step, ...} for blocked actions (409).
  //               Falls back to the status text when the body has no detail.
  //   err.data    the parsed response body (object, string or null)
  //   err.message always a display string (see errorText)
  async function request(method, path, body) {
    const opts = { method: method, headers: {} };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    let res;
    try {
      res = await fetch('/api' + path, opts);
    } catch (e) {
      const netErr = new Error(NETWORK_MSG);
      netErr.status = 0;
      netErr.detail = null;
      netErr.data = null;
      throw netErr;
    }
    let data = null;
    const text = await res.text();
    if (text) {
      try { data = JSON.parse(text); } catch (e) { data = text; }
    }
    if (!res.ok) {
      let detail = res.statusText || 'Request failed';
      if (data && typeof data === 'object' && data.detail !== undefined && data.detail !== null) {
        detail = data.detail;
      } else if (typeof data === 'string' && data) {
        detail = data;
      }
      const err = new Error('');
      err.status = res.status;
      err.detail = detail;
      err.data = data;
      err.message = detailText(detail) || 'Request failed';
      throw err;
    }
    return data;
  }

  // Display text for a detail value: string as is, object -> its message,
  // FastAPI validation array -> the joined "msg" fields.
  function detailText(detail) {
    if (detail === undefined || detail === null) return '';
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      return detail.map(function (x) {
        if (x && typeof x === 'object') return x.msg ? String(x.msg) : '';
        return x === undefined || x === null ? '' : String(x);
      }).filter(function (s) { return s; }).join('; ');
    }
    if (typeof detail === 'object') {
      if (typeof detail.message === 'string' && detail.message) return detail.message;
      if (typeof detail.next_step === 'string' && detail.next_step) return detail.next_step;
      return '';
    }
    return String(detail);
  }

  function get(path) {
    return request('GET', path);
  }

  function post(path, body) {
    return request('POST', path, body === undefined ? {} : body);
  }

  function put(path, body) {
    return request('PUT', path, body === undefined ? {} : body);
  }

  // Always returns an array; anything that is not an array becomes [].
  function list(v) {
    return Array.isArray(v) ? v : [];
  }

  // Display string for any error. Object detail -> its message; string detail ->
  // the string; anything else (network failure, odd values) -> a generic line.
  function errorText(err) {
    if (!err || typeof err !== 'object') return NETWORK_MSG;
    if (err.status === 0) return NETWORK_MSG;
    const d = err.detail;
    if (d !== undefined && d !== null) {
      const t = detailText(d);
      if (t) return t;
    }
    if (typeof err.status === 'number' && typeof err.message === 'string' && err.message) {
      return err.message;
    }
    return NETWORK_MSG;
  }

  // Kept for existing callers: same as errorText.
  function errText(err) {
    return errorText(err);
  }

  // The structured "this cannot run yet" answer: HTTP 409 whose detail is an
  // object with a string "code" (setup_required | read_only | needs_connection).
  // Returns that detail object, or null for every other error.
  function blockedDetail(err) {
    if (!err || err.status !== 409) return null;
    const d = err.detail;
    if (d && typeof d === 'object' && !Array.isArray(d) && typeof d.code === 'string' && d.code) {
      return d;
    }
    return null;
  }

  // True for any 409 answer (blocked action or "not allowed in this state").
  function isNotAvailable(err) {
    return !!err && err.status === 409;
  }

  function openSetup() {
    if (window.HarborSetup && typeof window.HarborSetup.open === 'function') {
      window.HarborSetup.open();
      return;
    }
    const launch = document.querySelector('.hsetup-launch');
    if (launch) launch.click();
  }

  function copyText(value, button) {
    const done = function (ok) {
      if (!button) return;
      button.textContent = ok ? 'Copied' : 'Select and copy it manually';
      setTimeout(function () { button.textContent = 'Copy command'; }, 2000);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(value).then(function () { done(true); }, function () { done(false); });
      return;
    }
    try {
      const ta = document.createElement('textarea');
      ta.value = value;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand('copy');
      document.body.removeChild(ta);
      done(!!ok);
    } catch (e) {
      done(false);
    }
  }

  // Replaces the content of `target` with a compact notice for a blocked action.
  // detail: the object returned by blockedDetail(err). Built with DOM methods only.
  // Returns the notice element (data-blocked="<code>"), or null without a target.
  function renderBlocked(target, detail) {
    if (!target) return null;
    const d = detail && typeof detail === 'object' ? detail : {};
    const code = typeof d.code === 'string' ? d.code : 'setup_required';
    while (target.firstChild) target.removeChild(target.firstChild);

    const box = el('div', 'hblock');
    box.setAttribute('data-blocked', code);
    box.setAttribute('role', 'status');
    if (d.feature) box.setAttribute('data-feature', String(d.feature));

    if (d.message) box.appendChild(el('p', 'hblock-msg', d.message));
    if (d.next_step) box.appendChild(el('p', 'hblock-next', d.next_step));

    const missing = Array.isArray(d.missing) ? d.missing.filter(function (m) {
      return m !== undefined && m !== null && String(m) !== '';
    }) : [];
    if (missing.length) {
      const ul = el('ul', 'hblock-missing');
      missing.forEach(function (m) { ul.appendChild(el('li', '', m)); });
      box.appendChild(ul);
    }

    if (code === 'setup_required') {
      const b = el('button', 'btn hblock-btn', 'Open device setup');
      b.setAttribute('type', 'button');
      b.addEventListener('click', function (ev) {
        if (ev && ev.preventDefault) ev.preventDefault();
        openSetup();
      });
      box.appendChild(b);
    } else if (code === 'read_only' && d.command) {
      if (d.device) box.appendChild(el('p', 'hblock-device', 'Run this yourself on ' + d.device + ':'));
      const pre = el('pre', 'hblock-cmd');
      pre.appendChild(el('code', '', d.command));
      box.appendChild(pre);
      const cp = el('button', 'btn hblock-btn', 'Copy command');
      cp.setAttribute('type', 'button');
      const cmd = String(d.command);
      cp.addEventListener('click', function (ev) {
        if (ev && ev.preventDefault) ev.preventDefault();
        copyText(cmd, cp);
      });
      box.appendChild(cp);
      if (d.rollback) box.appendChild(el('p', 'hblock-rollback', 'Rollback: ' + d.rollback));
    }

    target.appendChild(box);
    if (target.style) target.style.display = '';
    return box;
  }

  function fmtTime(iso) {
    if (iso === null || iso === undefined || iso === '') return '';
    const d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    const hh = String(d.getHours()).padStart(2, '0');
    const mm = String(d.getMinutes()).padStart(2, '0');
    return hh + ':' + mm;
  }

  // style.css reads data-state="up" | "warn" | "down". Accept "degraded" too.
  function normalizeState(status) {
    const s = String(status || '').toLowerCase();
    if (s === 'warn' || s === 'degraded') return 'warn';
    if (s === 'up') return 'up';
    return 'down';
  }

  // Sets data-state (drives the CSS dot). base: optional class string to set.
  // Pass status null/'' with allowNone to remove the state (neutral dot).
  function setState(el, status, base, allowNone) {
    if (!el) return;
    if (base !== undefined && base !== null) el.className = base;
    if (allowNone && (status === null || status === undefined || status === '')) {
      el.removeAttribute('data-state');
      return;
    }
    el.setAttribute('data-state', normalizeState(status));
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  // Show or hide an element. style.css gives .btn/.split their own display, which
  // beats the hidden attribute, so this uses an inline style instead.
  function show(node, visible) {
    if (!node) return;
    node.style.display = visible ? '' : 'none';
  }

  function setText(selector, text) {
    const node = document.querySelector(selector);
    if (node) node.textContent = text;
  }

  // Empty-state line for a container. Picks a child tag that is valid for the parent.
  function emptyLine(parent, text) {
    if (!parent) return null;
    const tag = String(parent.tagName || '').toLowerCase();
    let node;
    if (tag === 'ol' || tag === 'ul') {
      node = el('li', 'sub', text);
    } else if (tag === 'dl') {
      node = el('div', 'sub', text);
      node.style.gridColumn = '1 / -1';
    } else if (tag === 'pre') {
      node = el('div', '', text);
    } else {
      node = el('p', 'sub', text);
    }
    node.setAttribute('data-empty', '');
    parent.appendChild(node);
    return node;
  }

  // Visible inline notice placed right after the control that was used.
  // Reuses one notice element per control (keyed by the control's id).
  // state: "down" (error / not available) or "warn".
  function inlineNotice(control, text, state) {
    if (!control || !control.parentNode) { showError(text); return null; }
    const key = control.id || '';
    let node = null;
    if (key) node = document.querySelector('[data-notice-for="' + key + '"]');
    if (!node) {
      // A div (not a p) so a blocked-action notice with lists and buttons can live inside.
      node = el('div', 'sub');
      node.setAttribute('role', 'status');
      node.setAttribute('aria-live', 'polite');
      if (key) node.setAttribute('data-notice-for', key);
      const host = control.closest && control.closest('.actions') ? control.closest('.actions') : control;
      host.parentNode.insertBefore(node, host.nextSibling);
    }
    node.setAttribute('data-notice', state === 'warn' ? 'warn' : 'down');
    node.textContent = text;
    node.style.display = '';
    return node;
  }

  function clearNotice(control) {
    if (!control || !control.id) return;
    const node = document.querySelector('[data-notice-for="' + control.id + '"]');
    if (node) { node.textContent = ''; node.style.display = 'none'; }
  }

  // Reports an action failure inline next to the control: a blocked action
  // (409 with an object detail) gets the renderBlocked notice, anything else
  // gets errorText(err) as a plain line. Never shows a status code.
  function reportActionError(control, err) {
    const blocked = blockedDetail(err);
    if (!control || !control.parentNode) { showError(errorText(err)); return null; }
    if (!blocked) {
      return inlineNotice(control, errorText(err), err && err.status === 409 ? 'warn' : 'down');
    }
    const node = inlineNotice(control, '', 'warn');
    if (!node) return null;
    node.removeAttribute('role');
    node.removeAttribute('aria-live');
    renderBlocked(node, blocked);
    return node;
  }

  function showError(message) {
    const text = message ? String(message) : 'Unknown error';
    const attach = function () {
      const banner = el('div', 'api-error', text);
      banner.setAttribute('role', 'alert');
      banner.style.cssText = 'background:#b00020;color:#fff;padding:10px 16px;font-family:sans-serif;';
      document.body.insertBefore(banner, document.body.firstChild);
    };
    if (document.body) {
      attach();
    } else {
      document.addEventListener('DOMContentLoaded', attach, { once: true });
    }
  }

  window.HarborAPI = {
    get: get,
    post: post,
    put: put,
    list: list,
    errText: errText,
    errorText: errorText,
    blockedDetail: blockedDetail,
    renderBlocked: renderBlocked,
    openSetup: openSetup,
    isNotAvailable: isNotAvailable,
    fmtTime: fmtTime,
    normalizeState: normalizeState,
    setState: setState,
    el: el,
    setText: setText,
    show: show,
    emptyLine: emptyLine,
    inlineNotice: inlineNotice,
    clearNotice: clearNotice,
    reportActionError: reportActionError,
    showError: showError
  };
})();
