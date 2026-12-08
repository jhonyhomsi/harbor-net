/* Shared session, CSRF and sign-out helper for Console, Network and Approvals.
   Loaded before page scripts so every same-origin /api write carries X-CSRF-Token
   and any 401 redirects to /login?next=<current page>. */
(function () {
  'use strict';

  var origFetch = window.fetch.bind(window);
  var state = { csrf: '', username: '' };
  var redirecting = false;

  function toLogin() {
    if (redirecting) return;
    redirecting = true;
    var next = window.location.pathname + window.location.search;
    window.location.replace('/login?next=' + encodeURIComponent(next));
  }

  function isSafeMethod(method) {
    var m = (method || 'GET').toUpperCase();
    return m === 'GET' || m === 'HEAD' || m === 'OPTIONS';
  }

  function apiPathOf(input) {
    var raw = typeof input === 'string' ? input : (input && input.url ? input.url : '');
    if (!raw) return null;
    try {
      var u = new URL(raw, window.location.origin);
      if (u.origin !== window.location.origin) return null;
      if (u.pathname === '/api' || u.pathname.indexOf('/api/') === 0) return u.pathname;
    } catch (_e) {}
    return null;
  }

  function applyUser() {
    var u = document.getElementById('harbor-user');
    if (u && state.username) u.textContent = state.username;
  }

  var sessionPromise = origFetch('/api/auth/session', {
    method: 'GET',
    credentials: 'same-origin'
  }).then(function (res) {
    if (!res.ok) return null;
    return res.json();
  }).then(function (info) {
    if (!info || !info.authenticated) {
      toLogin();
      return null;
    }
    state.csrf = info.csrf_token || '';
    state.username = info.username || '';
    applyUser();
    return info;
  }).catch(function () {
    return null;
  });

  window.fetch = function (input, init) {
    var path = apiPathOf(input);
    if (!path) return origFetch(input, init);

    var reqInit = init ? Object.assign({}, init) : {};
    if (!reqInit.credentials) reqInit.credentials = 'same-origin';

    var method = reqInit.method || (typeof input !== 'string' && input && input.method) || 'GET';
    var needCsrf = !isSafeMethod(method) && path !== '/api/auth/login' && path !== '/api/auth/setup';

    var run = function () {
      if (needCsrf && state.csrf) {
        var headers = new Headers(reqInit.headers || (typeof input !== 'string' && input && input.headers) || undefined);
        if (!headers.has('X-CSRF-Token')) {
          headers.set('X-CSRF-Token', state.csrf);
        }
        reqInit.headers = headers;
      }
      return origFetch(input, reqInit).then(function (res) {
        if (res.status === 401 && path !== '/api/auth/session' && path !== '/api/auth/login' && path !== '/api/auth/setup') {
          toLogin();
        }
        return res;
      });
    };

    if (needCsrf && !state.csrf) {
      return sessionPromise.then(run);
    }
    return run();
  };

  function wireSignOut() {
    applyUser();
    var btn = document.getElementById('harbor-signout');
    if (!btn) return;
    btn.addEventListener('click', function () {
      btn.disabled = true;
      var leave = function () { window.location.replace('/login'); };
      sessionPromise.then(function () {
        return origFetch('/api/auth/logout', {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRF-Token': state.csrf
          },
          body: '{}'
        });
      }).then(leave, leave);
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', wireSignOut);
  } else {
    wireSignOut();
  }

  window.HarborSession = { state: state, ready: sessionPromise };
})();
