/* Agent console: renders index.html from the Harbor Net API.
   Classic script, no build step. Depends on window.HarborAPI (api.js). */
(function () {
  'use strict';

  var API = window.HarborAPI;
  var POLL_MS = 30000;
  var EMPTY = {
    devices: 'No devices connected yet',
    messages: 'No messages yet.',
    approvals: 'No changes waiting for approval.',
    vouchers: 'No active vouchers.',
    activity: 'No activity yet.'
  };
  var btnSeq = 0;

  function $(id) { return document.getElementById(id); }

  function clear(node) {
    if (node) while (node.firstChild) node.removeChild(node.firstChild);
  }

  function text(v) {
    return v === undefined || v === null ? '' : String(v);
  }

  function errText(err) {
    return API.errorText(err);
  }

  function openSetup() {
    if (window.HarborSetup && typeof window.HarborSetup.open === 'function') window.HarborSetup.open();
    else API.openSetup();
  }

  // Shows a failed action next to `control`: a blocked-action notice
  // (setup_required / read_only / needs_connection) via renderBlocked,
  // otherwise the errorText line. Never a status code.
  function reportFailure(control, err) {
    var blocked = API.blockedDetail(err);
    if (blocked) {
      var host = API.inlineNotice(control, '', 'warn');
      if (host) API.renderBlocked(host, blocked);
      return;
    }
    API.inlineNotice(control, API.errorText(err), 'down');
  }

  function fmtDay(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    return d.toLocaleDateString('en-US', { weekday: 'long' });
  }

  function groupState(g) {
    if (Number(g && g.down) > 0) return 'down';
    if (Number(g && g.degraded) > 0) return 'warn';
    return 'up';
  }

  /* ---------- tool result payloads ---------- */

  function kvLine(parent, label, value) {
    if (!parent) return;
    parent.appendChild(API.el('div', '', label + ': ' + text(value)));
  }

  function renderPingSweep(pre, p) {
    pre.appendChild(API.el('div', '', 'targets ' + text(p.targets) + '   replied ' + text(p.replied) + '   no reply ' + text(p.no_reply)));
    API.list(p.details).forEach(function (d) {
      if (!d || typeof d !== 'object') { pre.appendChild(API.el('div', '', text(d))); return; }
      var ip = d.ip || d.address || d.target || '';
      var name = d.name || d.host || '';
      var status = d.status || (d.replied === false ? 'no reply' : '');
      var line = [ip, name, status].filter(function (s) { return s !== ''; }).join('  ');
      if (d.note) line += '  (' + d.note + ')';
      pre.appendChild(API.el('div', '', line));
    });
  }

  function renderVouchers(pre, p) {
    pre.appendChild(API.el('div', '', 'site ' + text(p.site) + '   network ' + text(p.network)));
    var dur = p.duration_minutes !== undefined ? p.duration_minutes : p.duration;
    var line2 = 'count ' + text(p.count) + '   duration ' + text(dur) + ' min';
    if (p.devices !== undefined) line2 += '   devices ' + text(p.devices) + ' each';
    pre.appendChild(API.el('div', '', line2));
    var codes = Array.isArray(p.codes) ? p.codes : API.list(p.vouchers).map(function (v) { return v && v.code ? v.code : v; });
    var row = [];
    codes.forEach(function (c, i) {
      row.push(text(c));
      if (row.length === 3 || i === codes.length - 1) {
        pre.appendChild(API.el('div', '', row.join('  ')));
        row = [];
      }
    });
  }

  function renderPortStatus(pre, p) {
    var ports = API.list(p.ports);
    if (!ports.length) { pre.appendChild(API.el('div', '', 'device ' + text(p.device) + '   no port data')); return; }
    ports.forEach(function (pt) {
      if (!pt || typeof pt !== 'object') return;
      var line = text(pt.device_name || p.device) + '  port ' + text(pt.port_number) + '   link ' + text(pt.link_status);
      if (pt.poe_watts !== undefined && pt.poe_watts !== null) line += '   PoE ' + pt.poe_watts + ' W';
      if (pt.connected_device) line += '   ' + pt.connected_device;
      pre.appendChild(API.el('div', '', line));
    });
  }

  function renderGeneric(pre, p) {
    if (!p || typeof p !== 'object') { pre.appendChild(API.el('div', '', text(p))); return; }
    Object.keys(p).forEach(function (k) {
      var v = p[k];
      if (v !== null && typeof v === 'object') v = JSON.stringify(v);
      kvLine(pre, k, v);
    });
  }

  function buildToolBlock(tr) {
    tr = tr || {};
    var block = API.el('div', 'tool');
    var head = API.el('div', 'tool-head');
    head.appendChild(API.el('span', '', 'Tool result'));
    head.appendChild(API.el('span', '', text(tr.tool_name)));
    head.appendChild(API.el('span', '', API.fmtTime(tr.ran_at)));
    block.appendChild(head);
    var pre = API.el('pre', 'code');
    var p = tr.payload || {};
    if (tr.tool_name === 'ping_sweep') renderPingSweep(pre, p);
    else if (tr.tool_name === 'unifi.create_vouchers') renderVouchers(pre, p);
    else if (tr.tool_name === 'switch.port_status') renderPortStatus(pre, p);
    else renderGeneric(pre, p);
    block.appendChild(pre);
    return block;
  }

  /* ---------- thread ---------- */

  // The switch a message's tool results are about: payload.device, or the
  // device_name of the first port row. Returns '' when the data names none.
  function portDeviceOf(tools) {
    for (var i = 0; i < tools.length; i++) {
      var tr = tools[i];
      if (!tr || tr.tool_name !== 'switch.port_status') continue;
      var p = tr.payload || {};
      if (p.device) return String(p.device);
      var ports = API.list(p.ports);
      if (ports.length && ports[0] && ports[0].device_name) return String(ports[0].device_name);
    }
    return '';
  }

  // Context buttons sit inside the agent message they relate to, not in a fixed bar.
  function buildMessageActions(m, art) {
    var tools = API.list(m.tool_results);
    var names = tools.map(function (tr) { return text(tr && tr.tool_name); });
    var portDevice = portDeviceOf(tools);
    var isVoucher = names.indexOf('unifi.create_vouchers') !== -1;
    if (!portDevice && !isVoucher) return;
    var bar = API.el('div', 'actions');
    if (portDevice) {
      var port = API.el('button', 'btn', 'Check ports on ' + portDevice);
      port.setAttribute('type', 'button');
      port.id = 'msg-action-' + (++btnSeq);
      port.setAttribute('data-action', 'show-port');
      port.setAttribute('data-device', portDevice);
      bar.appendChild(port);
    }
    if (isVoucher) {
      var print = API.el('button', 'btn', 'Print vouchers');
      print.setAttribute('type', 'button');
      print.setAttribute('data-action', 'print-vouchers');
      bar.appendChild(print);
    }
    art.appendChild(bar);
  }

  function buildMessage(m) {
    m = m || {};
    var fromAgent = m.author === 'agent';
    var art = API.el('article', 'msg');
    art.setAttribute('data-card', '');
    art.setAttribute('data-from', fromAgent ? 'agent' : 'operator');
    var who = API.el('div', 'msg-who');
    who.appendChild(API.el('span', '', fromAgent ? 'Agent' : 'You'));
    who.appendChild(API.el('span', '', API.fmtTime(m.created_at)));
    if (m.title) who.appendChild(API.el('span', '', m.title));
    art.appendChild(who);
    if (m.body) art.appendChild(API.el('p', 'msg-body', m.body));
    API.list(m.tool_results).forEach(function (tr) {
      art.appendChild(buildToolBlock(tr));
    });
    if (fromAgent) buildMessageActions(m, art);
    return art;
  }

  function threadEmpty(thread) {
    var e = thread.querySelector('[data-empty]');
    if (e) e.parentNode.removeChild(e);
  }

  function renderThread(messages) {
    var thread = $('thread');
    if (!thread) return;
    clear(thread);
    var list = API.list(messages).filter(function (m) { return m && typeof m === 'object'; });
    if (!list.length) { API.emptyLine(thread, EMPTY.messages); return; }
    list.forEach(function (m) {
      thread.appendChild(buildMessage(m));
    });
    thread.scrollTop = thread.scrollHeight;
  }

  function appendMessages(list) {
    var thread = $('thread');
    if (!thread) return;
    var items = API.list(list).filter(function (m) { return m && typeof m === 'object'; });
    if (!items.length) return;
    threadEmpty(thread);
    items.forEach(function (m) {
      thread.appendChild(buildMessage(m));
    });
    thread.scrollTop = thread.scrollHeight;
  }

  function appendToolResult(tr) {
    var thread = $('thread');
    if (!thread || !tr || typeof tr !== 'object') return;
    threadEmpty(thread);
    var art = API.el('article', 'msg');
    art.setAttribute('data-card', '');
    art.setAttribute('data-from', 'agent');
    var who = API.el('div', 'msg-who');
    who.appendChild(API.el('span', '', 'Agent'));
    who.appendChild(API.el('span', '', API.fmtTime(tr.ran_at)));
    art.appendChild(who);
    art.appendChild(buildToolBlock(tr));
    thread.appendChild(art);
    thread.scrollTop = thread.scrollHeight;
  }

  /* ---------- sidebar ---------- */

  function deviceCount(overview) {
    if (!overview) return 0;
    if (typeof overview.device_count === 'number') return overview.device_count;
    return API.list(overview.groups).reduce(function (n, g) { return n + (Number(g && g.total) || 0); }, 0);
  }

  // Status colour comes from data-state (up/warn/down); style.css keys off it.
  // Empty state under "Network now": a line and a button that opens Device setup.
  function renderNoDevices(show) {
    var box = $('net-empty');
    if (!box) return;
    clear(box);
    API.show(box, show);
    if (!show) return;
    box.appendChild(API.el('p', 'sub', EMPTY.devices));
    var b = API.el('button', 'btn', 'Open device setup');
    b.setAttribute('type', 'button');
    b.addEventListener('click', openSetup);
    var bar = API.el('div', 'actions');
    bar.appendChild(b);
    box.appendChild(bar);
  }

  function renderNetNow(overview) {
    var dl = $('net-now');
    if (!dl) return;
    clear(dl);
    var groups = API.list(overview && overview.groups).filter(function (g) {
      return g && Number(g.total) > 0;
    });
    if (!overview || deviceCount(overview) === 0 || !groups.length) {
      API.show(dl, false);
      renderNoDevices(true);
      return;
    }
    API.show(dl, true);
    renderNoDevices(false);
    groups.forEach(function (g) {
      dl.appendChild(API.el('dt', '', text(g.label || g.key)));
      var dd = API.el('dd', '', text(g.summary));
      API.setState(dd, groupState(g), 'status');
      dl.appendChild(dd);
    });
  }

  function renderNav(overview, waitingCount) {
    var nn = $('nav-net');
    if (nn) {
      var down = Number(overview && overview.down_count) || 0;
      if (!overview || deviceCount(overview) === 0) {
        nn.textContent = '0 devices';
        API.setState(nn, null, 'status', true);
      } else {
        nn.textContent = down > 0 ? (down + ' down') : 'all up';
        API.setState(nn, down > 0 ? 'down' : 'up', 'status');
      }
    }
    var na = $('nav-appr');
    if (na) na.textContent = String(waitingCount);
  }

  function renderWaiting(approvals) {
    var box = $('waiting');
    var count = $('waiting-count');
    var list = API.list(approvals).filter(function (a) {
      return a && (!a.status || a.status === 'waiting');
    });
    if (count) count.textContent = String(list.length);
    var review = $('review-link');
    API.show(review, list.length > 0);
    if (!box) return list.length;
    clear(box);
    if (!list.length) { box.appendChild(API.el('span', '', EMPTY.approvals)); return 0; }
    list.forEach(function (a) {
      var line = API.el('div', '');
      var link = API.el('a', '', text(a.title) || 'Approval');
      link.setAttribute('href', 'approval.html');
      line.appendChild(link);
      if (a.target_device) line.appendChild(API.el('span', 'meta', ' · ' + a.target_device));
      box.appendChild(line);
    });
    return list.length;
  }

  function renderVouchersPanel(vouchers) {
    var node = $('vouchers');
    if (!node) return;
    var list = API.list(vouchers).filter(function (v) {
      return v && !v.expired && (!v.status || v.status === 'active');
    });
    clear(node);
    if (!list.length) { node.textContent = EMPTY.vouchers; return; }
    var first = list[0];
    var until = list.reduce(function (latest, v) {
      return (v.expires_at && v.expires_at > latest) ? v.expires_at : latest;
    }, first.expires_at || '');
    var line = list.length + ' active';
    if (first.vlan_id !== undefined && first.vlan_id !== null) line += ' on VLAN ' + text(first.vlan_id);
    var t = API.fmtTime(until);
    if (t) line += ', valid until ' + t;
    node.textContent = line + '.';
  }

  function renderActivity(items) {
    var ol = $('activity');
    if (!ol) return;
    clear(ol);
    var list = API.list(items).filter(function (a) { return a && typeof a === 'object'; });
    if (!list.length) { API.emptyLine(ol, EMPTY.activity); return; }
    list.forEach(function (a) {
      var li = API.el('li', 'tl-item');
      li.appendChild(API.el('span', 'meta', API.fmtTime(a.happened_at)));
      li.appendChild(API.el('span', '', text(a.summary)));
      ol.appendChild(li);
    });
  }

  function renderSidebar(overview, approvals, vouchers, activity) {
    renderNetNow(overview);
    var waiting = renderWaiting(approvals);
    renderNav(overview, waiting);
    renderVouchersPanel(vouchers);
    renderActivity(activity);
  }

  /* ---------- header ---------- */

  // "Last looked" = the newest activity entry from before today (local time).
  // If nothing is older than today, use the oldest entry returned.
  function lastLookedItem(items) {
    var list = API.list(items).filter(function (a) {
      return a && a.happened_at && !isNaN(new Date(a.happened_at).getTime());
    });
    if (!list.length) return null;
    var startOfToday = new Date();
    startOfToday.setHours(0, 0, 0, 0);
    var before = list.filter(function (a) {
      return new Date(a.happened_at).getTime() < startOfToday.getTime();
    });
    var pool = before.length ? before : list;
    return pool.reduce(function (pick, a) {
      var earlier = new Date(a.happened_at) < new Date(pick.happened_at);
      var later = new Date(a.happened_at) > new Date(pick.happened_at);
      return (before.length ? later : earlier) ? a : pick;
    }, pool[0]);
  }

  function renderHeader(overview, activity) {
    var status = $('agent-status');
    var meta = $('page-meta');
    var since = $('since-title');
    var t = API.fmtTime(overview && overview.polled_at);
    var probing = overview && overview.source === 'live' ? 'Live probing on' : 'Live probing off';
    if (status) status.textContent = t ? (probing + ' · checked ' + t) : (probing + ' · not polled yet');
    var seen = lastLookedItem(activity);
    if (meta) {
      var day = fmtDay(overview && overview.polled_at);
      var now = t ? ((day ? day + ' ' : '') + t) : '';
      var parts = [];
      if (now) parts.push(now);
      if (seen) parts.push('last looked ' + fmtDay(seen.happened_at) + ' ' + API.fmtTime(seen.happened_at));
      meta.textContent = parts.join(' · ');
    }
    if (since) since.textContent = seen
      ? 'Since ' + fmtDay(seen.happened_at) + ' ' + API.fmtTime(seen.happened_at)
      : 'Since you last looked';
  }

  /* ---------- actions and composer ---------- */

  function loadSidebarData() {
    return Promise.all([
      API.get('/overview'),
      API.get('/approvals?status=waiting'),
      API.get('/vouchers?status=active'),
      API.get('/activity?limit=20')
    ]);
  }

  async function refreshSidebar() {
    var r = await loadSidebarData();
    renderSidebar(r[0], r[1], r[2], r[3]);
    renderHeader(r[0], r[3]);
  }

  function wireComposer() {
    var form = $('composer');
    var box = $('msg');
    var send = $('send');
    if (!form) return;
    form.addEventListener('submit', async function (ev) {
      ev.preventDefault();
      if (!box) return;
      var body = box.value.trim();
      if (!body) return;
      if (send) send.disabled = true;
      API.clearNotice(send);
      try {
        var res = await API.post('/messages', { body: body });
        appendMessages([res && res.user_message, res && res.agent_message]);
        box.value = '';
        await refreshSidebar();
      } catch (err) {
        // Keep the typed text; show why it did not go through next to the Send button.
        reportFailure(send || form, err);
      } finally {
        if (send) send.disabled = false;
      }
    });
  }

  // Delegated: the action buttons are rendered inside messages, so listen on the thread.
  function wireActions() {
    var thread = $('thread');
    if (!thread) return;
    thread.addEventListener('click', async function (ev) {
      var btn = ev.target && ev.target.closest ? ev.target.closest('[data-action]') : null;
      if (!btn || !thread.contains(btn)) return;
      ev.preventDefault();
      var action = btn.getAttribute('data-action');
      if (action === 'print-vouchers') {
        window.print();
        return;
      }
      if (action === 'show-port') {
        var device = btn.getAttribute('data-device') || '';
        if (!device) return;
        btn.disabled = true;
        API.clearNotice(btn);
        try {
          var tr = await API.post('/tools/switch_port_status', { device: device });
          appendToolResult(tr);
        } catch (err) {
          reportFailure(btn, err);
        } finally {
          btn.disabled = false;
        }
      }
    });
  }

  // "Check now": POST /api/poll (real probe), then reload the sidebar.
  // Blocked (e.g. setup_required with no devices) shows the notice by the button.
  function wirePoll() {
    var bar = $('net-actions');
    if (!bar) return;
    var btn = API.el('button', 'btn', 'Check now');
    btn.setAttribute('type', 'button');
    btn.id = 'poll-now';
    bar.appendChild(btn);
    btn.addEventListener('click', async function (ev) {
      ev.preventDefault();
      btn.disabled = true;
      API.clearNotice(btn);
      try {
        await API.post('/poll');
        await refreshSidebar();
      } catch (err) {
        reportFailure(btn, err);
      } finally {
        btn.disabled = false;
      }
    });
  }

  /* ---------- init ---------- */

  async function init() {
    wireComposer();
    wireActions();
    wirePoll();
    try {
      var messages = await API.get('/messages?limit=50');
      renderThread(messages);
    } catch (err) {
      renderThread([]);
      API.showError('Messages could not be loaded: ' + errText(err));
    }
    try {
      await refreshSidebar();
    } catch (err) {
      renderSidebar(null, [], [], []);
      renderHeader(null, []);
      API.showError(errText(err));
    }
    setInterval(function () {
      refreshSidebar().catch(function () {});
    }, POLL_MS);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();


/* Agent model picker: lists local Ollama models and remembers the choice. */
(function () {
  'use strict';
  var API = window.HarborAPI;
  var sel = document.getElementById('agent-model');
  var note = document.getElementById('agent-model-note');
  if (!sel || !API) return;

  function setNote(t) { if (note) note.textContent = t || ''; }

  function fill(data) {
    var models = API.list(data && data.models);
    sel.innerHTML = '';
    if (!data || !data.reachable) {
      var o = document.createElement('option');
      o.value = '';
      o.textContent = 'Ollama not reachable';
      sel.appendChild(o);
      sel.disabled = true;
      setNote((data && data.error) ? String(data.error) : 'No connection to Ollama.');
      return;
    }
    if (!models.length) {
      var e = document.createElement('option');
      e.value = '';
      e.textContent = 'No models installed';
      sel.appendChild(e);
      sel.disabled = true;
      setNote('Ollama has no models installed.');
      return;
    }
    sel.disabled = false;
    var none = document.createElement('option');
    none.value = '';
    none.textContent = 'Pick a model';
    sel.appendChild(none);
    models.forEach(function (m) {
      var name = (m && m.name) ? m.name : String(m);
      var opt = document.createElement('option');
      opt.value = name;
      opt.textContent = name;
      if (data.selected && data.selected === name) opt.selected = true;
      sel.appendChild(opt);
    });
    setNote(data.selected ? '' : 'Pick a model to chat.');
  }

  function load() {
    API.get('/api/agent/models').then(fill).catch(function (err) {
      sel.innerHTML = '';
      var o = document.createElement('option');
      o.value = '';
      o.textContent = 'Models unavailable';
      sel.appendChild(o);
      sel.disabled = true;
      setNote(API.errText ? API.errText(err) : 'Could not load models.');
    });
  }

  sel.addEventListener('change', function () {
    var chosen = sel.value;
    if (!chosen) return;
    setNote('Saving...');
    API.put('/api/agent/settings', { model: chosen }).then(function () {
      setNote('Using ' + chosen);
    }).catch(function (err) {
      setNote(API.errText ? API.errText(err) : 'Could not save that model.');
    });
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', load);
  } else {
    load();
  }
})();
