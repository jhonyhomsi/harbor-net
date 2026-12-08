/* MikroTik directory: the list of saved routers and the add/edit form. */
(function () {
  'use strict';

  var A = window.HarborAPI;
  var MT = window.MT;
  if (MT.routerId()) return;

  function $(id) { return document.getElementById(id); }

  var form = $('mt-router-form');
  var listNote = $('mt-list-note');
  var formNote = $('mt-form-note');
  var box = $('mt-routers');
  var editing = 0;

  function updatePortHint() {
    var port = document.getElementById('mt-f-port');
    var nativeApi = document.getElementById('mt-f-transport').checked;
    var useTls = document.getElementById('mt-f-tls').checked;
    var defaultPort = nativeApi ? (useTls ? 8729 : 8728) : (useTls ? 443 : 80);
    port.placeholder = String(defaultPort);
    port.setAttribute('aria-label', 'Port (empty uses ' + defaultPort + ')');
  }

  function openForm(r) {
    editing = r ? r.id : 0;
    $('mt-form-title').textContent = r ? 'Edit ' + r.name : 'Add router';
    $('mt-f-name').value = r ? r.name : '';
    $('mt-f-host').value = r ? r.host : '';
    $('mt-f-port').value = r ? r.port : '';
    $('mt-f-user').value = r ? r.username : '';
    $('mt-f-pass').value = '';
    $('mt-f-pass').required = !r;
    $('mt-pass-label').textContent = r ? 'Router password (leave empty to keep the saved one)' : 'Router password';
    $('mt-f-timeout').value = r ? r.timeout : 8;
    $('mt-f-tls').checked = r ? r.use_tls : true;
    $('mt-f-verify').checked = r ? r.verify_tls : true;
    $('mt-f-ca').value = r ? (r.ca_bundle || '') : '';
    $('mt-f-transport').checked = r ? r.transport === 'native_api' : false;
    updatePortHint();
    MT.note(formNote, '');
    form.style.display = '';
    $('mt-f-name').focus();
  }

  function test(id) {
    MT.note(listNote, 'Testing the connection.', 'warn');
    return MT.api('POST', '/mikrotik/routers/' + id + '/test', {}).then(function (res) {
      if (res.ok) {
        MT.note(listNote, 'Connected to ' + (res.identity || 'the router') + ' (RouterOS ' + res.version + ').', 'ok');
      } else {
        MT.note(listNote, 'Connection test failed: ' + res.message);
      }
      return load();
    }).catch(function (err) {
      MT.note(listNote, A.errorText(err));
    });
  }

  function remove(r) {
    if (!window.confirm('Remove "' + r.name + '" from this list? The router itself is not changed.')) return;
    MT.api('DELETE', '/mikrotik/routers/' + r.id).then(function () {
      MT.note(listNote, 'Removed ' + r.name + '.', 'ok');
      return load();
    }).catch(function (err) {
      MT.note(listNote, A.errorText(err));
    });
  }

  function card(r) {
    var c = A.el('div', 'mt-card');
    c.setAttribute('data-host', r.host);
    c.setAttribute('data-port', r.port);
    c.setAttribute('data-use-tls', r.use_tls ? '1' : '0');
    var head = A.el('div', 'mt-card-head');
    var dot = A.el('span', 'status');
    A.setState(dot, r.last_test_ok === 1 ? 'up' : (r.last_test_ok === 0 ? 'down' : ''), null, true);
    head.appendChild(dot);
    head.appendChild(A.el('span', '', r.name));
    c.appendChild(head);
    c.appendChild(A.el('div', 'mono', (r.use_tls ? 'https://' : 'http://') + r.host + ':' + r.port));
    var line = 'Not tested yet.';
    if (r.last_test_ok === 1) line = (r.identity || 'Router') + ' · RouterOS ' + (r.version || 'version unknown');
    if (r.last_test_ok === 0) line = 'Last test failed: ' + (r.last_test_error || 'no reason recorded');
    c.appendChild(A.el('div', 'sub', line));
    if (r.last_test_at) c.appendChild(A.el('div', 'meta', 'Tested ' + new Date(r.last_test_at).toLocaleString()));
    if (!r.use_tls) c.appendChild(A.el('div', 'meta', 'HTTP: the router password is sent unencrypted.'));
    else if (!r.verify_tls) c.appendChild(A.el('div', 'meta', 'Certificate checking is off for this router.'));
    var actions = A.el('div', 'actions');
    var open = A.el('a', 'btn btn-primary', 'Open');
    open.setAttribute('href', '/mikrotik?router=' + r.id);
    actions.appendChild(open);
    actions.appendChild(MT.button('Test', 'btn', function () { test(r.id); }));
    actions.appendChild(MT.button('Edit', 'btn', function () { openForm(r); }));
    actions.appendChild(MT.button('Remove', 'btn btn-risk', function () { remove(r); }));
    c.appendChild(actions);
    return c;
  }

  function load() {
    return MT.api('GET', '/mikrotik/routers').then(function (rows) {
      MT.clear(box);
      rows = A.list(rows);
      if (!rows.length) {
        A.emptyLine(box, 'No routers saved yet. Use Add router to save the first one.');
        return;
      }
      rows.forEach(function (r) { box.appendChild(card(r)); });
    }).catch(function (err) {
      MT.clear(box);
      MT.note(listNote, A.errorText(err));
    });
  }

  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var body = {
      name: $('mt-f-name').value,
      host: $('mt-f-host').value,
      username: $('mt-f-user').value,
      timeout: Number($('mt-f-timeout').value),
      use_tls: $('mt-f-tls').checked,
      verify_tls: $('mt-f-verify').checked,
      transport: $('mt-f-transport').checked ? 'native_api' : 'rest'
    };
    var ca = $('mt-f-ca').value.trim();
    if (ca) body.ca_bundle = ca;
    var port = $('mt-f-port').value.trim();
    if (port) body.port = Number(port);
    var pw = $('mt-f-pass').value;
    if (pw || !editing) body.password = pw;
    var save = $('mt-form-save');
    save.disabled = true;
    var req = editing
      ? MT.api('PATCH', '/mikrotik/routers/' + editing, body)
      : MT.api('POST', '/mikrotik/routers', body);
    req.then(function (saved) {
      form.style.display = 'none';
      $('mt-f-pass').value = '';
      return test(saved.id);
    }).catch(function (err) {
      MT.note(formNote, A.errorText(err));
    }).then(function () {
      save.disabled = false;
    });
  });

  $('mt-f-tls').addEventListener('change', updatePortHint);
  $('mt-f-transport').addEventListener('change', updatePortHint);
  $('mt-add-btn').addEventListener('click', function () { openForm(null); });
  $('mt-form-cancel').addEventListener('click', function () {
    form.style.display = 'none';
    $('mt-f-pass').value = '';
  });

  // WinBox talks the native RouterOS API on its own port, 8291. That is
  // unrelated to the REST API port this console uses (443/80) and to the
  // native API port the server opens (8729/8728), so it is always 8291.
  function winboxFor(r) {
    var host = r.host;
    var port = 8291;
    return { target: host + ':' + port, port: port };
  }

  function refreshWinbox() {
    var target = $('mt-winbox-target');
    if (!target) return;
    var first = $('mt-routers').querySelector('.mt-card');
    if (!first) {
      target.value = '';
      return;
    }
    // The card stores the router's transport on the element for the helper.
    var r = {
      host: first.getAttribute('data-host'),
      port: Number(first.getAttribute('data-port')),
      use_tls: first.getAttribute('data-use-tls') === '1'
    };
    var w = winboxFor(r);
    target.value = w.target;
  }

  var winboxCopy = $('mt-winbox-copy');
  if (winboxCopy) {
    winboxCopy.addEventListener('click', function () {
      var target = $('mt-winbox-target');
      var note = $('mt-winbox-note');
      if (!target.value) {
        MT.note(note, 'Add a router first, then the host:port appears here.');
        return;
      }
      var done = function () { MT.note(note, 'Copied ' + target.value + ' to your clipboard. Paste it into WinBox.'); };
      var fail = function () { MT.note(note, 'Could not copy to the clipboard. Select the text and copy it by hand.'); };
      try {
        target.select();
        if (document.execCommand) {
          document.execCommand('copy');
          done();
        } else if (navigator && navigator.clipboard) {
          navigator.clipboard.writeText(target.value).then(done, fail);
        } else {
          fail();
        }
      } catch (e) {
        fail();
      }
    });
  }

  MT.ready(function () {
    document.getElementById('mt-list-view').style.display = '';
    var origLoad = load;
    load = function () {
      return origLoad().then(function () { refreshWinbox(); });
    };
    load();
  });
})();
