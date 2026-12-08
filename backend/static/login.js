/* Sign-in page for the Harbor Net management pages. Classic script. */
(function () {
  'use strict';

  var A = window.HarborAPI;
  var form = document.getElementById('login-form');
  var title = document.getElementById('login-title');
  var sub = document.getElementById('login-sub');
  var user = document.getElementById('login-user');
  var pass = document.getElementById('login-pass');
  var pass2 = document.getElementById('login-pass2');
  var pass2Wrap = document.getElementById('login-pass2-wrap');
  var errorBox = document.getElementById('login-error');
  var submit = document.getElementById('login-submit');
  var setupMode = false;

  // Only same-site paths are accepted as the page to return to.
  function nextUrl() {
    var next = new URLSearchParams(window.location.search).get('next') || '/mikrotik';
    if (next.charAt(0) !== '/' || next.charAt(1) === '/' || next.charAt(1) === '\\') return '/mikrotik';
    return next;
  }

  function showError(text) {
    errorBox.textContent = text || '';
    errorBox.style.display = text ? '' : 'none';
  }

  function showForm(needsSetup) {
    setupMode = needsSetup;
    title.textContent = needsSetup ? 'Create the admin account' : 'Sign in';
    sub.textContent = needsSetup
      ? 'No admin account exists yet. The account you create here is the one that can manage routers. Use a password of at least 10 characters.'
      : 'Sign in to manage the MikroTik routers saved on this server.';
    pass.setAttribute('autocomplete', needsSetup ? 'new-password' : 'current-password');
    pass2Wrap.style.display = needsSetup ? '' : 'none';
    pass2.required = needsSetup;
    submit.textContent = needsSetup ? 'Create account' : 'Sign in';
    form.style.display = '';
    user.focus();
  }

  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    showError('');
    if (setupMode && pass.value !== pass2.value) {
      showError('The two passwords are not the same.');
      return;
    }
    submit.disabled = true;
    A.post(setupMode ? '/auth/setup' : '/auth/login', { username: user.value, password: pass.value })
      .then(function () {
        window.location.replace(nextUrl());
      })
      .catch(function (err) {
        submit.disabled = false;
        pass.value = '';
        pass2.value = '';
        if (err && err.status === 409 && setupMode) {
          showForm(false);
        }
        showError(A.errorText(err));
      });
  });

  A.get('/auth/session')
    .then(function (info) {
      if (info && info.authenticated) {
        window.location.replace(nextUrl());
        return;
      }
      showForm(!!(info && info.setup_needed));
    })
    .catch(function (err) {
      sub.textContent = A.errorText(err);
    });
})();
