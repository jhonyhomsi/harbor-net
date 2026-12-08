/* MikroTik workspace: one saved router, its RouterOS menus, tables and tools. */
(function () {
  'use strict';

  var A = window.HarborAPI;
  var MT = window.MT;
  var id = MT.routerId();
  if (!id) return;

  var NL = String.fromCharCode(10);
  var APPLY = NL + NL + 'This is applied to the router immediately.';
  var LOCKOUT = NL + NL + 'If this row carries the connection between this server and the router, you will lose access to it.';
  var SECRET = /password|passphrase|private-key|preshared-key|pre-shared-key|secret/i;
  var base = '/mikrotik/routers/' + id;
  var menu = document.getElementById('mt-menu');
  var panel = document.getElementById('mt-panel');
  var sections = [];
  var seq = 0;
  var readOnly = false;

  function cellText(v) {
    if (v === undefined || v === null) return '';
    if (typeof v === 'object') return JSON.stringify(v);
    return String(v);
  }

  // Clears the panel and starts a view: a title bar and one notice line.
  function start(title) {
    MT.clear(panel);
    var bar = A.el('div', 'mt-toolbar');
    bar.appendChild(A.el('h2', 'page-title', title));
    var note = A.el('p', 'mt-note');
    note.setAttribute('role', 'status');
    note.style.display = 'none';
    panel.appendChild(bar);
    panel.appendChild(note);
    return { bar: bar, note: note };
  }

  function grid(cols, rows, actions) {
    var wrap = A.el('div', 'mt-table-wrap');
    var t = A.el('table', 'mt-table');
    var head = A.el('tr');
    if (actions) head.appendChild(A.el('th', '', 'Actions'));
    cols.forEach(function (c) { head.appendChild(A.el('th', '', c)); });
    var thead = A.el('thead');
    thead.appendChild(head);
    t.appendChild(thead);
    var body = A.el('tbody');
    rows.forEach(function (row) {
      var tr = A.el('tr');
      if (String(row.disabled) === 'true') tr.setAttribute('data-off', 'true');
      if (actions) {
        var td = A.el('td');
        td.appendChild(actions(row));
        tr.appendChild(td);
      }
      cols.forEach(function (c) {
        var wide = c === 'comment' || c === 'message' || c === 'summary' || c === 'error';
        tr.appendChild(A.el('td', wide ? 'mt-wrap' : '', cellText(row[c])));
      });
      body.appendChild(tr);
    });
    t.appendChild(body);
    wrap.appendChild(t);
    return wrap;
  }

  // Asks first, then sends one change and reloads the menu it belongs to.
  function send(method, path, body, note, question, sec, done) {
    if (!window.confirm(question + APPLY)) return;
    MT.note(note, 'Sending to the router.', 'warn');
    MT.api(method, path, body).then(function () {
      showSection(sec, done);
    }).catch(function (err) {
      MT.note(note, A.errorText(err));
    });
  }

  function rowActions(sec, row, formHolder, note) {
    var acts = A.el('div', 'mt-row-actions');
    var rid = row['.id'];
    var label = row.name || row.address || row.comment || rid || sec.title;
    var path = base + '/section/' + sec.key + (rid ? '/' + encodeURIComponent(rid) : '');
    if (!readOnly && sec.edit && (sec.single || rid)) {
      acts.appendChild(MT.button('Edit', 'mt-mini', function () { editForm(sec, row, formHolder); }));
    }
    if (!readOnly && sec.toggle && rid) {
      var off = String(row.disabled) === 'true';
      var verb = off ? 'Enable' : 'Disable';
      acts.appendChild(MT.button(verb, 'mt-mini', function () {
        send('POST', path + '/' + verb.toLowerCase(), { confirm: true }, note,
          verb + ' "' + label + '" in /' + sec.path + '?' + (off ? '' : LOCKOUT), sec, verb + 'd ' + label + '.');
      }));
    }
    if (!readOnly && sec.remove && rid) {
      var rm = MT.button('Remove', 'mt-mini', function () {
        send('DELETE', path + '?confirm=true', undefined, note,
          'Remove "' + label + '" from /' + sec.path + '? This cannot be undone.' + LOCKOUT, sec, 'Removed ' + label + '.');
      });
      rm.setAttribute('data-risk', '');
      acts.appendChild(rm);
    }
    return acts;
  }

  // Add (row is null) or edit form. Only fields that were changed are sent.
  function editForm(sec, row, holder) {
    MT.clear(holder);
    var form = A.el('form', 'mt-form mt-box');
    form.setAttribute('autocomplete', 'off');
    form.appendChild(A.el('h2', 'card-title', (row ? 'Edit in ' : 'Add to ') + sec.title));
    var names = sec.columns.slice();
    if (row) {
      Object.keys(row).forEach(function (k) {
        if (k.charAt(0) !== '.' && names.indexOf(k) < 0) names.push(k);
      });
    }
    var gridBox = A.el('div', 'mt-form-grid');
    var fields = names.map(function (name) {
      var label = A.el('label', 'mt-field', name);
      var input = A.el('input', 'mt-input');
      var hide = SECRET.test(name);
      if (hide) input.setAttribute('type', 'password');
      input.setAttribute('autocomplete', hide ? 'new-password' : 'off');
      input.value = row ? cellText(row[name]) : '';
      label.appendChild(input);
      gridBox.appendChild(label);
      return { name: name, input: input, was: input.value };
    });
    form.appendChild(gridBox);
    var extraLabel = A.el('label', 'mt-field', 'Other fields, one name=value per line');
    var extra = A.el('textarea', 'mt-input');
    extraLabel.appendChild(extra);
    form.appendChild(extraLabel);
    if (row) form.appendChild(A.el('p', 'sub', 'Only the fields you change are sent. The router refuses changes to read-only fields.'));
    var formNote = A.el('p', 'mt-note');
    formNote.setAttribute('role', 'alert');
    formNote.style.display = 'none';
    form.appendChild(formNote);
    var actions = A.el('div', 'actions');
    var save = A.el('button', 'btn btn-primary', row ? 'Save changes' : 'Add');
    save.setAttribute('type', 'submit');
    actions.appendChild(save);
    actions.appendChild(MT.button('Cancel', 'btn', function () { MT.clear(holder); }));
    form.appendChild(actions);

    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var values = {};
      fields.forEach(function (f) {
        if (f.input.value !== f.was) values[f.name] = f.input.value;
      });
      extra.value.split(NL).forEach(function (line) {
        var i = line.indexOf('=');
        if (i > 0) values[line.slice(0, i).trim()] = line.slice(i + 1).trim();
      });
      var keys = Object.keys(values);
      if (!keys.length) { MT.note(formNote, row ? 'Nothing was changed.' : 'Fill in at least one field.'); return; }
      var summary = keys.map(function (k) {
        return k + '=' + (SECRET.test(k) ? '(hidden)' : values[k]);
      }).join(NL);
      var path = base + '/section/' + sec.key;
      if (row && !sec.single) path += '/' + encodeURIComponent(row['.id']);
      send(row ? 'PATCH' : 'POST', path, { values: values, confirm: true }, formNote,
        (row ? 'Change' : 'Add') + ' in /' + sec.path + ' on this router:' + NL + summary, sec, row ? 'Saved.' : 'Added.');
    });

    holder.appendChild(form);
    if (fields.length) fields[0].input.focus();
  }

  function showSection(sec, flash) {
    seq += 1;
    var mine = seq;
    var ui = start(sec.title);
    var formHolder = A.el('div', '');
    var holder = A.el('div', '');
    ui.bar.appendChild(A.el('span', 'meta', '/' + sec.path));
    ui.bar.appendChild(MT.button('Refresh', 'btn', function () { showSection(sec); }));
    if (sec.add) {
      ui.bar.appendChild(MT.button('Add', 'btn btn-primary', function () { editForm(sec, null, formHolder); }));
    }
    panel.appendChild(formHolder);
    panel.appendChild(holder);
    if (flash) MT.note(ui.note, flash, 'ok');
    A.emptyLine(holder, 'Reading from the router.');
    MT.api('GET', base + '/section/' + sec.key).then(function (res) {
      if (mine !== seq) return;
      MT.clear(holder);
      var rows = A.list(res.rows);
      if (!rows.length) { A.emptyLine(holder, 'The router returned no rows for this menu.'); return; }
      if (res.total > rows.length) {
        holder.appendChild(A.el('p', 'sub', 'Showing the last ' + rows.length + ' of ' + res.total + ' rows.'));
      }
      var canAct = !readOnly && (sec.edit || sec.remove || sec.toggle);
      holder.appendChild(grid(sec.columns, rows, canAct ? function (row) {
        return rowActions(sec, row, formHolder, ui.note);
      } : null));
    }).catch(function (err) {
      if (mine !== seq) return;
      MT.clear(holder);
      MT.note(ui.note, A.errorText(err));
    });
  }

  function showOsi() {
    seq += 1;
    var mine = seq;
    var ui = start('OSI layers');
    ui.bar.appendChild(MT.button('Refresh', 'btn', showOsi));
    var holder = A.el('div', 'mt-panel');
    panel.appendChild(holder);
    A.emptyLine(holder, 'Reading every layer from the router. This takes a few seconds.');
    MT.api('GET', base + '/osi').then(function (res) {
      if (mine !== seq) return;
      MT.clear(holder);
      holder.appendChild(A.el('p', 'sub', res.source));
      A.list(res.layers).slice().reverse().forEach(function (layer) {
        var box = A.el('div', 'mt-layer');
        box.appendChild(A.el('h2', '', 'Layer ' + layer.layer + ' · ' + layer.name));
        box.appendChild(A.el('p', 'sub', layer.note));
        var items = A.list(layer.items);
        var ul = A.el('ul');
        items.forEach(function (it) {
          var li = A.el('li');
          var text = it.title + ': ' + (it.available ? it.count : 'not available');
          var b = MT.button(text, 'mt-mini', function () { openKey(it.key); });
          if (!it.available && it.message) b.setAttribute('title', it.message);
          li.appendChild(b);
          ul.appendChild(li);
        });
        box.appendChild(ul);
        if (!items.length) A.emptyLine(box, 'Nothing is read for this layer.');
        holder.appendChild(box);
      });
    }).catch(function (err) {
      if (mine !== seq) return;
      MT.clear(holder);
      MT.note(ui.note, A.errorText(err));
    });
  }

  function showCommand() {
    seq += 1;
    var ui = start('Command');
    panel.appendChild(A.el('p', 'sub', 'Send any RouterOS REST request to this router, for menus that have no table here. The path is the menu path, for example ip/address or system/reboot. GET only reads. Every other method changes the router and asks you to confirm.'));
    var form = A.el('form', 'mt-form mt-box');
    form.setAttribute('autocomplete', 'off');
    var gridBox = A.el('div', 'mt-form-grid');
    var mLabel = A.el('label', 'mt-field', 'Method');
    var method = A.el('select', 'mt-input');
    ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'].forEach(function (m) {
      var o = A.el('option', '', m);
      o.value = m;
      method.appendChild(o);
    });
    mLabel.appendChild(method);
    var pLabel = A.el('label', 'mt-field', 'Path');
    var pathIn = A.el('input', 'mt-input');
    pathIn.required = true;
    pathIn.setAttribute('placeholder', 'ip/address');
    pLabel.appendChild(pathIn);
    gridBox.appendChild(mLabel);
    gridBox.appendChild(pLabel);
    form.appendChild(gridBox);
    var bLabel = A.el('label', 'mt-field', 'Body as a JSON object (optional), for example {"address": "192.168.88.2/24", "interface": "bridge"}');
    var bodyIn = A.el('textarea', 'mt-input');
    bLabel.appendChild(bodyIn);
    form.appendChild(bLabel);
    var actions = A.el('div', 'actions');
    var go = A.el('button', 'btn btn-primary', 'Send');
    go.setAttribute('type', 'submit');
    actions.appendChild(go);
    form.appendChild(actions);
    var out = A.el('pre', 'mt-out');
    out.style.display = 'none';

    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var m = method.value;
      var path = pathIn.value.trim();
      while (path.charAt(0) === '/') path = path.slice(1);
      var body = null;
      if (bodyIn.value.trim()) {
        try { body = JSON.parse(bodyIn.value); } catch (e) { MT.note(ui.note, 'The body is not valid JSON.'); return; }
      }
      if (m !== 'GET' && !window.confirm(m + ' /' + path + ' on this router?' + APPLY)) return;
      MT.note(ui.note, 'Sending to the router.', 'warn');
      go.disabled = true;
      MT.api('POST', base + '/command', { method: m, path: path, body: body, confirm: m !== 'GET' }).then(function (res) {
        MT.note(ui.note, m === 'GET' ? '' : 'The router accepted the request.', 'ok');
        out.textContent = JSON.stringify(res.result, null, 2);
        out.style.display = '';
      }).catch(function (err) {
        out.style.display = 'none';
        MT.note(ui.note, A.errorText(err));
      }).then(function () {
        go.disabled = false;
      });
    });

    panel.appendChild(form);
    panel.appendChild(out);
    pathIn.focus();
  }

  function showAudit() {
    seq += 1;
    var mine = seq;
    var ui = start('Change history');
    ui.bar.appendChild(MT.button('Refresh', 'btn', showAudit));
    var holder = A.el('div', '');
    panel.appendChild(holder);
    MT.api('GET', base + '/audit').then(function (rows) {
      if (mine !== seq) return;
      rows = A.list(rows);
      if (!rows.length) {
        A.emptyLine(holder, 'No changes have been sent to this router from this site yet.');
        return;
      }
      var cols = Object.keys(rows[0]).filter(function (k) { return k !== 'id' && k !== 'router_id'; });
      holder.appendChild(grid(cols, rows, null));
    }).catch(function (err) {
      if (mine !== seq) return;
      MT.note(ui.note, A.errorText(err));
    });
  }

  function openKey(key) {
    var b = menu.querySelector('[data-key="' + key + '"]');
    if (b) b.click();
  }

  function menuItem(text, key, onClick) {
    var b = MT.button(text, 'mt-menu-item', function () {
      Array.prototype.forEach.call(menu.querySelectorAll('.mt-menu-item'), function (n) {
        n.removeAttribute('aria-current');
      });
      b.setAttribute('aria-current', 'true');
      onClick();
    });
    b.setAttribute('data-key', key);
    menu.appendChild(b);
    return b;
  }

  function buildMenu() {
    MT.clear(menu);
    menu.appendChild(A.el('div', 'mt-menu-group', 'Overview'));
    menuItem('OSI layers', 'osi', showOsi);
    menuItem('Command', 'command', showCommand);
    menuItem('Change history', 'audit', showAudit);
    var group = '';
    sections.forEach(function (sec) {
      if (sec.group !== group) {
        group = sec.group;
        menu.appendChild(A.el('div', 'mt-menu-group', group));
      }
      menuItem(sec.title, sec.key, function () { showSection(sec); });
    });
    if (sections.length) openKey(sections[0].key); else openKey('command');
  }

  MT.ready(function () {
    document.getElementById('mt-work-view').style.display = '';
    Promise.all([MT.api('GET', base), MT.api('GET', '/mikrotik/sections')]).then(function (res) {
      var r = res[0];
      A.setText('#mt-work-title', r.name);
      A.setText('#mt-work-meta', (r.use_tls ? 'https://' : 'http://') + r.host + ':' + r.port);
      readOnly = r.transport === 'native_api';
      A.setText('#mt-work-meta', (r.use_tls ? 'https://' : 'http://') + r.host + ':' + r.port +
        (readOnly ? ' · native API (read-only)' : ''));
      document.title = r.name + ' · MikroTik · Harbor Net';
      sections = A.list(res[1].sections);
      buildMenu();
    }).catch(function (err) {
      A.setText('#mt-work-title', 'Router not available');
      var ui = start('This router could not be opened');
      MT.note(ui.note, A.errorText(err));
    });
  });
})();
