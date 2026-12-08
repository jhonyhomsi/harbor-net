/* Network overview: renders network.html from the Harbor Net API. */
(function () {
  var API = window.HarborAPI;
  var S = { overview: null, devices: [], vlans: [], sites: [], approvals: [], focal: null };
  var EMPTY = {
    none: 'No devices connected yet',
    devices: 'No devices in this group yet.',
    approvals: 'No changes waiting for approval.',
    vlans: 'No VLAN data yet.',
    sites: 'No sites yet.',
    ports: 'No port data yet.',
    noneDown: 'No devices are down.'
  };

  function byId(id) { return document.getElementById(id); }
  function setTxt(id, t) { var n = byId(id); if (n) { n.textContent = t == null ? '' : String(t); } }
  function clearKids(n) { while (n && n.firstChild) { n.removeChild(n.firstChild); } }
  function cap(s) { s = s == null ? '' : String(s); return s ? s.charAt(0).toUpperCase() + s.slice(1) : ''; }
  function num(v) { var n = Number(v); return isNaN(n) ? 0 : n; }

  function kv(dl, label, value, status) {
    var dt = document.createElement('dt');
    dt.textContent = label == null ? '' : String(label);
    var dd = document.createElement('dd');
    dd.textContent = value == null ? '' : String(value);
    if (status) { API.setState(dd, status, 'status'); }
    dl.appendChild(dt);
    dl.appendChild(dd);
  }

  function grp(key) {
    var gs = API.list(S.overview && S.overview.groups);
    for (var i = 0; i < gs.length; i++) { if (gs[i] && gs[i].key === key) { return gs[i]; } }
    return null;
  }
  function stateOf(g) {
    if (!g) { return 'up'; }
    if (num(g.down) > 0) { return 'down'; }
    if (num(g.degraded) > 0) { return 'degraded'; }
    return 'up';
  }
  function devsIn(names) {
    var out = [];
    for (var i = 0; i < S.devices.length; i++) {
      var d = S.devices[i];
      if (d && names.indexOf(d.group_name) !== -1) { out.push(d); }
    }
    return out;
  }
  function deviceCount() {
    var o = S.overview;
    if (o && typeof o.device_count === 'number') { return Math.max(o.device_count, S.devices.length); }
    return S.devices.length;
  }
  function addr(d) {
    if (d.ip) { return d.ip; }
    if (d.vlan_id) { return 'VLAN ' + d.vlan_id; }
    return '\u2014';
  }
  // Detail column: the device's detail, plus the probe error when the last probe failed.
  function detailOf(d) {
    var parts = [];
    if (d.detail) { parts.push(String(d.detail)); }
    if (d.probe_error) { parts.push('Probe error: ' + d.probe_error); }
    return parts.join(' \u00b7 ');
  }

  // Lines for a live switch.port_status payload: the ports table, else the raw lines.
  function livePortLines(payload) {
    var p = payload && typeof payload === 'object' ? payload : {};
    var ports = API.list(p.ports);
    var out = [];
    if (ports.length) {
      out.push('port            admin   link    PoE        last change');
      for (var i = 0; i < ports.length; i++) {
        var q = ports[i] || {};
        var nm = q.name != null ? String(q.name) : (q.index != null ? String(q.index) : '');
        out.push(pad(nm, 16) + pad(q.admin, 8) + pad(q.link, 8) + pad(q.poe, 11) + (q.last_change == null ? '' : String(q.last_change)));
      }
    } else {
      var raw = API.list(p.raw);
      if (raw.length) {
        if (p.command) { out.push('$ ' + p.command); }
        for (var r = 0; r < raw.length; r++) { out.push(String(raw[r])); }
      } else {
        out.push('The switch answered but reported no ports.');
      }
    }
    if (p.poe_note) { out.push('', String(p.poe_note)); }
    return out.join('\n');
  }
  function pad(v, n) {
    var s = v == null ? '-' : String(v);
    while (s.length < n) { s += ' '; }
    return s + (s.length > n ? ' ' : '');
  }

  // Calls the real port status read for one switch and shows the answer.
  function checkPorts(control, device) {
    if (!device) { return; }
    control.disabled = true;
    API.clearNotice(control);
    API.post('/tools/switch_port_status', { device: device })
      .then(function (res) {
        res = res || {};
        var p = res.payload || {};
        setTxt('port-name', (p.device || device) + (p.host ? ' (' + p.host + (p.driver ? ' via ' + p.driver : '') + ')' : ''));
        setTxt('port-time', API.fmtTime(res.ran_at));
        setTxt('port-out', livePortLines(p));
        API.show(byId('port-result'), true);
        control.disabled = false;
      })
      .catch(function (e) { API.reportActionError(control, e); control.disabled = false; });
  }

  function devRow(list, name, status, address, detail, device) {
    var row = document.createElement('div');
    row.className = 'devrow';
    var a = document.createElement('span');
    a.className = 'dev-name';
    a.textContent = name == null ? '' : String(name);
    var b = document.createElement('span');
    b.textContent = cap(status) || 'Unknown';
    API.setState(b, status, 'status');
    var c = document.createElement('span');
    c.className = 'mono';
    c.textContent = address;
    var d = document.createElement('span');
    d.className = 'sub';
    d.textContent = detail || '';
    if (device && device.group_name === 'switch' && device.name) {
      var btn = document.createElement('button');
      btn.className = 'btn';
      btn.type = 'button';
      btn.id = 'check-ports-' + String(device.id != null ? device.id : device.name).replace(/[^A-Za-z0-9_-]/g, '_');
      btn.textContent = 'Check ports';
      var devName = String(device.name);
      btn.addEventListener('click', function () { checkPorts(btn, devName); });
      if (d.textContent) { d.appendChild(document.createTextNode(' ')); }
      d.appendChild(btn);
    }
    row.appendChild(a); row.appendChild(b); row.appendChild(c); row.appendChild(d);
    list.appendChild(row);
  }

  // Removes rendered rows and empty lines, keeps the header row.
  function resetList(list) {
    if (!list) { return; }
    var kids = list.children;
    for (var i = kids.length - 1; i >= 0; i--) {
      if (String(kids[i].className).indexOf('devrow-head') === -1) { list.removeChild(kids[i]); }
    }
  }

  function badge(id, g, emptyText) {
    var b = byId(id);
    if (!b) { return; }
    var total = g ? num(g.total) : 0;
    if (!total) {
      b.textContent = emptyText || '0 devices';
      API.setState(b, null, 'status', true);
      return;
    }
    var down = num(g.down), deg = num(g.degraded);
    b.textContent = down > 0 ? (down + ' down') : (deg > 0 ? (deg + ' degraded') : (num(g.up || total) + ' of ' + total + ' up'));
    API.setState(b, down > 0 ? 'down' : (deg > 0 ? 'degraded' : 'up'), 'status');
  }

  function sumGroups(keys) {
    var out = { total: 0, up: 0, down: 0, degraded: 0 };
    for (var i = 0; i < keys.length; i++) {
      var g = grp(keys[i]);
      if (!g) { continue; }
      out.total += num(g.total); out.up += num(g.up); out.down += num(g.down); out.degraded += num(g.degraded);
    }
    return out;
  }

  function renderCore() {
    var list = byId('list-core');
    if (!list) { return; }
    resetList(list);
    var devs = devsIn(['firewall', 'switch']);
    for (var i = 0; i < devs.length; i++) {
      devRow(list, devs[i].name, devs[i].status, addr(devs[i]), detailOf(devs[i]), devs[i]);
    }
    if (!devs.length) { API.emptyLine(list, EMPTY.devices); }
    badge('badge-core', sumGroups(['firewall', 'switch']), '0 devices');
  }

  function renderWifi() {
    var list = byId('list-wifi');
    if (!list) { return; }
    resetList(list);
    var shown = 0;
    var ctl = devsIn(['controller']);
    for (var i = 0; i < ctl.length; i++) {
      devRow(list, ctl[i].name, ctl[i].status, addr(ctl[i]), detailOf(ctl[i])); shown++;
    }
    var aps = devsIn(['ap']);
    for (var j = 0; j < aps.length; j++) {
      devRow(list, aps[j].name, aps[j].status, addr(aps[j]), detailOf(aps[j])); shown++;
    }
    var ssids = devsIn(['ssid']);
    for (var p = 0; p < ssids.length; p++) {
      devRow(list, ssids[p].name + ' SSID', ssids[p].status, addr(ssids[p]), detailOf(ssids[p])); shown++;
    }
    if (!shown) { API.emptyLine(list, EMPTY.devices); }
    badge('badge-wifi', grp('ap'), '0 devices');
  }

  function portLines(ports) {
    var out = [];
    var list = API.list(ports);
    for (var i = 0; i < list.length; i++) {
      var p = list[i];
      if (!p) { continue; }
      var line = (p.device_name || '') + '  port ' + (p.port_number == null ? '' : p.port_number) + '   link ' + (p.link_status || '');
      if (p.poe_watts !== undefined && p.poe_watts !== null) { line += '   PoE ' + p.poe_watts + ' W'; }
      if (p.last_up) { line += '   last up ' + API.fmtTime(p.last_up); }
      if (p.connected_device) { line += '   ' + p.connected_device; }
      out.push(line);
    }
    return out.join('\n');
  }

  function renderFocal(dev) {
    S.focal = dev && typeof dev === 'object' ? dev : null;
    dev = S.focal;
    var card = byId('focal-card');
    var split = byId('focal-split');
    var risk = byId('btn-risk');
    var ask = byId('ask-port');
    var none = !deviceCount();
    API.show(byId('net-empty-hint'), !dev && none);
    API.show(byId('open-setup'), !dev && none);
    if (!dev) {
      setTxt('dev-title', none ? EMPTY.none : EMPTY.noneDown);
      var ds0 = byId('dev-status');
      if (ds0) {
        ds0.textContent = '';
        API.setState(ds0, null, 'status', true);
      }
      if (card) {
        card.removeAttribute('data-state');
        card.setAttribute('aria-label', none ? 'No devices connected' : 'Devices down');
        if (none) { card.setAttribute('data-empty', ''); } else { card.removeAttribute('data-empty'); }
      }
      clearKids(byId('focal-kv'));
      setTxt('tool-out', '');
      setTxt('tool-time', '');
      setTxt('tool-name', '');
      API.show(split, false);
      API.show(risk, false);
      API.show(ask, false);
      return;
    }
    if (card) { card.setAttribute('aria-label', 'Device down'); card.removeAttribute('data-empty'); }
    API.show(split, true);
    API.show(ask, true);
    setTxt('dev-title', (dev.name || 'Device') + ' is ' + (dev.status || 'down'));
    var ds = byId('dev-status');
    if (ds) {
      ds.textContent = dev.down_since ? ('Down since ' + API.fmtTime(dev.down_since)) : cap(dev.status);
      API.setState(ds, dev.status, 'status');
    }
    if (card) { card.setAttribute('data-state', API.normalizeState(dev.status)); }
    var dl = byId('focal-kv');
    if (dl) {
      clearKids(dl);
      if (dev.detail) { kv(dl, 'Detail', dev.detail); }
      var a = dev.ip || '';
      if (dev.vlan_id) { a += (a ? ' \u00b7 ' : '') + 'VLAN ' + dev.vlan_id; }
      if (a) { kv(dl, 'Address', a); }
      if (dev.uplink_device) {
        kv(dl, 'Connected to', dev.uplink_device + (dev.uplink_port != null ? ' port ' + dev.uplink_port : '') + (dev.poe ? ' (PoE)' : ''));
      }
      kv(dl, 'Last reply', dev.last_reply ? API.fmtTime(dev.last_reply) : 'no reply');
      if (dev.probe_error) { kv(dl, 'Probe error', dev.probe_error); }
      if (dev.polled_at) { kv(dl, 'Probed', API.fmtTime(dev.polled_at)); }
    }
    var ports = API.list(dev.ports);
    setTxt('tool-name', ports.length ? (ports[0].device_name || '') : '');
    setTxt('tool-time', '');
    setTxt('tool-out', ports.length ? portLines(ports) : EMPTY.ports);
    var title = byId('poe-title');
    var confirm = byId('btn-poe');
    var canPort = !!(dev.uplink_device && dev.uplink_port != null && dev.poe);
    API.show(risk, canPort);
    if (canPort) {
      if (risk) { risk.textContent = 'Read PoE state of port ' + dev.uplink_port; }
      if (title) { title.textContent = 'Read the state of ' + dev.uplink_device + ' port ' + dev.uplink_port + ' now?'; }
      if (confirm) { confirm.textContent = 'Read port ' + dev.uplink_port; }
    }
  }

  function kvList(id, items, emptyText) {
    var dl = byId(id);
    if (!dl) { return; }
    clearKids(dl);
    for (var i = 0; i < items.length; i++) {
      var d = items[i];
      kv(dl, d.name, d.probe_error ? ('Probe error: ' + d.probe_error) : (d.detail || cap(d.status)), d.status);
    }
    if (!items.length) { API.emptyLine(dl, emptyText); }
  }

  function renderSidebar() {
    var cc = grp('cctv');
    var cb = byId('badge-cctv');
    if (cb) {
      if (cc && num(cc.total) > 0) { cb.textContent = cc.summary || ''; API.setState(cb, stateOf(cc), 'status'); }
      else { cb.textContent = '0 devices'; API.setState(cb, null, 'status', true); }
    }
    kvList('cctv', devsIn(['cctv', 'nvr']), EMPTY.devices);
    kvList('servers', devsIn(['server']), EMPTY.devices);
    kvList('laptops', devsIn(['laptop_group']), EMPTY.devices);

    var st = byId('sites');
    if (st) {
      clearKids(st);
      var shown = 0;
      for (var m = 0; m < S.sites.length; m++) {
        var site = S.sites[m];
        if (site && site.kind === 'remote') {
          kv(st, site.name, site.note || site.vpn_status || '', site.vpn_status === 'up' ? 'up' : 'warn');
          shown++;
        }
      }
      if (!shown) { API.emptyLine(st, EMPTY.sites); }
    }
    var vl = byId('vlans');
    if (vl) {
      clearKids(vl);
      var vs = 0;
      for (var n = 0; n < S.vlans.length; n++) {
        var v = S.vlans[n];
        if (!v) { continue; }
        var txt = (v.client_count != null) ? (v.client_count + (v.client_count === 1 ? ' client' : ' clients')) : (v.note || v.cidr || '');
        kv(vl, ((v.vlan_id != null ? v.vlan_id + ' ' : '') + (v.name || '')).trim(), txt);
        vs++;
      }
      if (!vs) { API.emptyLine(vl, EMPTY.vlans); }
    }
  }

  function renderWaiting() {
    var list = API.list(S.approvals).filter(function (a) { return a && (!a.status || a.status === 'waiting'); });
    setTxt('nav-appr', String(list.length));
    setTxt('nav-appr2', String(list.length));
    var p = byId('waiting-phone');
    if (p) {
      var a = list[0];
      p.textContent = a ? ((a.title || 'Approval') + (a.target_device ? ' \u00b7 ' + a.target_device : '')) : EMPTY.approvals;
    }
    API.show(byId('review-link-phone'), list.length > 0);
  }

  function renderMeta() {
    var o = S.overview;
    var remote = 0;
    for (var i = 0; i < S.sites.length; i++) { if (S.sites[i] && S.sites[i].kind === 'remote') { remote++; } }
    var t = API.fmtTime(o && o.polled_at);
    var meta = deviceCount() + (deviceCount() === 1 ? ' device' : ' devices');
    if (remote) { meta += ' \u00b7 ' + remote + (remote === 1 ? ' remote site' : ' remote sites'); }
    meta += t ? (' \u00b7 polled ' + t) : ' \u00b7 not polled yet';
    setTxt('page-meta', meta);
    var probing = o && o.source === 'live' ? 'Live probing on' : 'Live probing off';
    setTxt('topbar-meta', probing + (t ? ' \u00b7 checked ' + t : ''));
    var nn = byId('nav-net');
    if (nn) {
      var down = num(o && o.down_count);
      if (!deviceCount()) {
        nn.textContent = '0 devices';
        API.setState(nn, null, 'status', true);
      } else {
        nn.textContent = down > 0 ? (down + ' down') : 'all up';
        API.setState(nn, down > 0 ? 'down' : 'up', 'status');
      }
    }
  }

  function pickFocal() {
    for (var i = 0; i < S.devices.length; i++) {
      var d = S.devices[i];
      if (d && d.status === 'down' && !d.scheduled_off) { return d; }
    }
    return null;
  }

  function loadAll() {
    return Promise.all([
      API.get('/overview'), API.get('/devices'), API.get('/vlans'), API.get('/sites'),
      API.get('/approvals?status=waiting').catch(function () { return []; })
    ])
      .then(function (r) {
        S.overview = r[0] && typeof r[0] === 'object' ? r[0] : null;
        S.devices = API.list(r[1]); S.vlans = API.list(r[2]); S.sites = API.list(r[3]);
        S.approvals = API.list(r[4]);
        var d = pickFocal();
        if (!d || !d.name) { return null; }
        // The detail call adds ports; if it fails, show the list row instead.
        return API.get('/devices/' + encodeURIComponent(d.name)).catch(function () { return d; });
      })
      .then(function (dev) {
        renderMeta(); renderWaiting(); renderCore(); renderWifi(); renderSidebar(); renderFocal(dev);
      });
  }

  // Renders a live ping_sweep answer: counts plus one line per device.
  function renderPing(res) {
    res = res && typeof res === 'object' ? res : {};
    var p = res.payload && typeof res.payload === 'object' ? res.payload : {};
    var box = byId('ping-result');
    setTxt('ping-summary', num(p.targets) + ' checked \u00b7 ' + num(p.replied) + ' replied \u00b7 ' + num(p.no_reply) + ' no reply');
    setTxt('ping-time', API.fmtTime(res.ran_at));
    var lines = [];
    var det = API.list(p.details);
    for (var i = 0; i < det.length; i++) {
      var d = det[i] || {};
      var res1 = d.reachable
        ? ('reply' + (d.latency_ms != null ? ' ' + d.latency_ms + ' ms' : ''))
        : (d.error ? String(d.error) : (d.result || 'no reply'));
      lines.push(pad(d.name, 20) + pad(d.ip, 17) + res1);
    }
    if (!lines.length) { lines.push('No devices were checked.'); }
    setTxt('ping-out', lines.join('\n'));
    if (box) {
      box.setAttribute('data-state', num(p.no_reply) > 0 ? (num(p.replied) > 0 ? 'warn' : 'down') : 'up');
    }
    API.show(box, true);
  }

  function wire() {
    var poe = byId('btn-poe');
    if (poe) {
      poe.addEventListener('click', function () {
        if (!S.focal || !S.focal.uplink_device) { return; }
        poe.disabled = true;
        API.clearNotice(poe);
        // This console never power-cycles; it only reads the port state back.
        // All ports are read: the inventory port number need not match the switch's port name.
        API.post('/tools/switch_port_status', { device: S.focal.uplink_device })
          .then(function (res) {
            res = res || {};
            setTxt('tool-name', (res.payload && res.payload.device) || S.focal.uplink_device);
            setTxt('tool-out', 'Port state read from the switch. Nothing was power-cycled.\n' + livePortLines(res.payload));
            setTxt('tool-time', API.fmtTime(res.ran_at));
            poe.disabled = false;
          })
          .catch(function (e) { API.reportActionError(poe, e); poe.disabled = false; });
      });
    }
    var setup = byId('open-setup');
    if (setup) {
      setup.addEventListener('click', function (ev) {
        if (ev && ev.preventDefault) { ev.preventDefault(); }
        API.openSetup();
      });
    }
    var ping = byId('btn-ping');
    if (ping) {
      ping.addEventListener('click', function () {
        ping.disabled = true;
        API.clearNotice(ping);
        API.post('/tools/ping_sweep', {})
          .then(function (res) {
            renderPing(res);
            ping.disabled = false;
          })
          .catch(function (e) {
            // setup_required when live probing is off or the inventory is empty.
            API.reportActionError(ping, e);
            ping.disabled = false;
          });
      });
    }
    var ref = byId('refresh');
    if (ref) {
      ref.addEventListener('click', function () {
        ref.disabled = true;
        API.clearNotice(ref);
        API.post('/poll', {})
          .then(function (res) {
            return loadAll().then(function () {
              var rec = API.list(res && res.recovered);
              if (rec.length) {
                API.inlineNotice(ref, 'Replying again: ' + rec.join(', '), 'warn');
              }
              ref.disabled = false;
            });
          })
          .catch(function (e) {
            // 409 when live probing is off: show the reason, keep the current view.
            API.reportActionError(ref, e);
            ref.disabled = false;
          });
      });
    }
  }

  function init() {
    wire();
    loadAll().catch(function (e) {
      renderMeta(); renderWaiting(); renderCore(); renderWifi(); renderSidebar(); renderFocal(null);
      API.showError(API.errText(e));
    });
    setInterval(function () {
      API.get('/overview').then(function (o) {
        if (o && typeof o === 'object') { S.overview = o; }
        renderMeta(); renderCore(); renderWifi();
      }).catch(function () {});
    }, 30000);
  }

  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', init); } else { init(); }
})();
