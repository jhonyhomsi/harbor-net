/* Approval page: shows one recorded change request from /api and wires
   approve / reject / "show the command to run".
   This console never writes to a device: approve and reject only record the
   decision, and apply answers 409 read_only with the command for the operator.
   Classic script, uses window.HarborAPI from /static/api.js. No build step. */
(function () {
  'use strict';

  var H = window.HarborAPI;
  var state = { approval: null, busy: false, missingId: null };

  var DEFAULT_STEPS = [
    'The console records your decision with the time.',
    'It shows the exact command and the rollback for the target device.',
    'You run the command on the device yourself; nothing is sent from here.',
    'This page keeps the record as the audit trail.'
  ];

  var DECIDE_BUTTONS = ['btn-apply-main', 'btn-apply-phone', 'btn-reject', 'btn-reject-phone'];
  var APPROVE_LINKS = ['link-approve', 'link-approve-phone'];
  var RUN_BUTTONS = ['btn-apply-run', 'btn-apply-run-phone'];
  var CONFIRMS = ['confirm-apply', 'confirm-top'];

  function $(id) { return document.getElementById(id); }

  function setTextById(id, text) {
    var node = $(id);
    if (node) node.textContent = text == null ? '' : String(text);
  }

  function clear(node) {
    if (node) while (node.firstChild) node.removeChild(node.firstChild);
  }

  function each(ids, fn) {
    ids.forEach(function (id) { var n = $(id); if (n) fn(n); });
  }

  function str(v) { return v === undefined || v === null ? '' : String(v); }

  function statusLabel(status) {
    var s = String(status || '');
    if (!s) return 'Unknown';
    return s.charAt(0).toUpperCase() + s.slice(1);
  }

  function setChip(status, label) {
    var chip = $('status-chip');
    if (!chip) return;
    chip.textContent = label || statusLabel(status);
    chip.setAttribute('data-status', String(status || ''));
  }

  // Rollback text from the record: a string, or an object with "undo".
  function rollbackText(r) {
    if (!r) return '';
    if (typeof r === 'string') return r;
    if (typeof r === 'object' && r.undo) return String(r.undo);
    return '';
  }

  function queryId() {
    var search = (window.location && typeof window.location.search === 'string') ? window.location.search : '';
    var m = /[?&]id=([^&#]*)/.exec(search);
    if (!m) return null;
    var v = decodeURIComponent(m[1] || '').trim();
    return /^[0-9]+$/.test(v) ? v : (v ? 'bad' : null);
  }

  // ---- controls ----------------------------------------------------------
  // mode: "none" (no request: hidden), "waiting" (approve/reject live),
  // "approved" (only "show the command" live), "closed" (all disabled).
  function setControls(mode) {
    var hidden = mode === 'none';
    ['actions-main', 'actions-phone'].forEach(function (id) {
      var n = $(id);
      if (!n) return;
      H.show(n, !hidden);
      if (mode === 'waiting') n.removeAttribute('data-locked');
      else n.setAttribute('data-locked', '1');
      n.setAttribute('data-mode', mode);
    });
    each(DECIDE_BUTTONS, function (b) {
      b.disabled = mode !== 'waiting' || state.busy;
      b.setAttribute('aria-busy', state.busy ? 'true' : 'false');
    });
    each(APPROVE_LINKS, function (a) {
      if (mode === 'waiting') a.removeAttribute('aria-disabled');
      else a.setAttribute('aria-disabled', 'true');
      H.show(a, mode !== 'approved');
    });
    each(RUN_BUTTONS, function (b) {
      H.show(b, mode === 'approved');
      b.disabled = mode !== 'approved' || state.busy;
      b.setAttribute('aria-busy', state.busy ? 'true' : 'false');
    });
    // The :target confirm boxes only make sense while a decision is open.
    each(CONFIRMS, function (c) { c.style.display = mode === 'waiting' ? '' : 'none'; });
    var body = $('proposal-body');
    if (body) H.show(body, !hidden);
  }

  function modeFor(a) {
    if (!a) return 'none';
    if (a.status === 'waiting') return 'waiting';
    if (a.status === 'approved') return 'approved';
    return 'closed';
  }

  function resultBox() {
    var box = $('apply-result');
    if (box) { clear(box); box.style.display = ''; box.removeAttribute('data-kind'); }
    return box;
  }

  function showResultText(text, kind) {
    var box = resultBox();
    if (!box) return;
    box.appendChild(H.el('div', 'tool-head', text));
    box.setAttribute('data-kind', kind || '');
  }

  function hideResult() {
    var box = $('apply-result');
    if (box) { clear(box); box.style.display = 'none'; }
  }

  // ---- loading -----------------------------------------------------------
  // ?id=<n> shows that request; otherwise the newest waiting one; otherwise
  // the newest request of any state; otherwise the empty state.
  async function loadApproval() {
    var id = queryId();
    if (id === 'bad') { state.missingId = 'bad'; return null; }
    if (id) {
      try {
        var one = await H.get('/approvals/' + encodeURIComponent(id));
        if (one && typeof one === 'object') return one;
      } catch (err) {
        if (err && err.status === 404) { state.missingId = id; return null; }
        throw err;
      }
      state.missingId = id;
      return null;
    }
    var waiting = H.list(await H.get('/approvals?status=waiting'));
    if (waiting.length && waiting[0]) return waiting[0];
    var all = H.list(await H.get('/approvals'));
    if (!all.length) return null;
    return all.slice().sort(function (x, y) {
      return String((y && y.proposed_at) || '').localeCompare(String((x && x.proposed_at) || ''));
    })[0] || null;
  }

  // ---- rendering ---------------------------------------------------------

  function renderEmpty() {
    state.approval = null;
    setTextById('chg-title', 'No change requests yet.');
    setChip('', 'None');
    var meta = 'Nothing waiting for you';
    if (state.missingId === 'bad') meta = 'The link has no valid request number';
    else if (state.missingId) meta = 'Change request #' + state.missingId + ' was not found';
    setTextById('page-meta', meta);
    var note = $('empty-note');
    if (note) note.style.display = '';
    var dn = $('decided-note');
    if (dn) dn.style.display = 'none';
    setTextById('reason', 'No change request is selected.');
    setTextById('reason-time', '');
    var cb = $('conn-box');
    if (cb) cb.style.display = 'none';
    hideResult();
    setControls('none');
    renderSteps(null);
  }

  function renderProposal(a) {
    state.approval = a;
    var note = $('empty-note');
    if (note) note.style.display = 'none';
    setTextById('chg-title', a.title || ('Change request #' + str(a.id)));
    setChip(a.status);
    var meta = a.proposed_at ? 'Proposed ' + H.fmtTime(a.proposed_at) : 'Proposed time not recorded';
    if (a.status === 'waiting') meta += ' \u00b7 waiting for your decision';
    else if (a.decided_at) meta += ' \u00b7 ' + str(a.status) + ' ' + H.fmtTime(a.decided_at);
    meta += ' \u00b7 nothing is sent to the device from this console';
    setTextById('page-meta', meta);
    var dev = a.target_device || 'the target device';
    ['cf-device', 'cf-top-device', 'apply-phone-device', 'apply-main-device'].forEach(function (id) {
      setTextById(id, dev);
    });
    setTextById('command-device', a.target_device || '');
    setTextById('exact-label', a.chain ? 'Exact change: ' + a.chain : 'Exact change');
    setTextById('command', a.command || 'No command recorded for this request.');

    var diff = $('diff');
    clear(diff);
    var lines = H.list(a.diff);
    lines.forEach(function (line) {
      if (!line || !diff) return;
      var op = line.kind === 'add' ? 'add' : (line.kind === 'del' || line.kind === 'remove' ? 'del' : 'ctx');
      var row = H.el('div', 'diff-line');
      row.setAttribute('data-op', op);
      row.appendChild(H.el('span', 'diff-sign', op === 'add' ? '+' : (op === 'del' ? '-' : ' ')));
      row.appendChild(H.el('span', 'diff-text', str(line.text)));
      diff.appendChild(row);
    });
    if (!lines.length && diff) H.emptyLine(diff, 'No before/after lines recorded.');

    var dn = $('decided-note');
    if (dn) {
      if (a.status === 'waiting') {
        dn.style.display = 'none';
        dn.textContent = '';
      } else {
        dn.style.display = '';
        var t = 'Decision recorded: ' + statusLabel(a.status) + (a.decided_at ? ' at ' + H.fmtTime(a.decided_at) : '') + '.';
        if (a.status === 'approved') t += ' Run the command on ' + dev + ' yourself; use "Show the command to run" for the exact text and rollback.';
        if (a.status === 'rejected') t += ' Nothing needs to be run.';
        dn.textContent = t;
      }
    }
    setControls(modeFor(a));
  }

  function renderImpact(a) {
    var i = (a && a.impact && typeof a.impact === 'object') ? a.impact : {};
    setTextById('impact-device', i.device || (a && a.target_device) || '');
    setTextById('impact-blocks', i.blocks);
    setTextById('impact-still-allowed', i.still_allowed);
    setTextById('impact-not-affected', i.not_affected);
    setTextById('impact-last-24h', i.last_24h);
    setTextById('rollback', rollbackText(a && a.rollback) || 'No rollback recorded.');
  }

  function renderReason(a, toolResults) {
    var reason = (a && a.reason && typeof a.reason === 'object') ? a.reason : {};
    setTextById('reason', reason.summary || 'No reason was recorded with this request.');
    setTextById('reason-time', a ? H.fmtTime(a.proposed_at) : '');

    var entry = null;
    H.list(toolResults).some(function (t) {
      if (t && t.tool_name === 'firewall.connection_log' && t.payload && typeof t.payload === 'object') { entry = t; return true; }
      return false;
    });
    var box = $('conn-log');
    var wrap = $('conn-box');
    clear(box);
    if (!entry) { if (wrap) wrap.style.display = 'none'; return; }
    var p = entry.payload;
    setTextById('conn-time', H.fmtTime(entry.ran_at));
    var lines = [
      'src ' + str(p.src) + '   dst ' + str(p.dst) + '   ' + str(p.window),
      'connections ' + str(p.connections) + '    laptops ' + str(p.laptops)
    ];
    H.list(p.top).forEach(function (t) {
      if (t) lines.push(str(t.ip) + '   ' + str(t.name) + '   ' + str(t.count));
    });
    if (box) box.textContent = lines.join('\n');
    if (wrap) wrap.style.display = '';
  }

  // Steps recorded with the request, else the console's real behaviour.
  function renderSteps(a) {
    var ol = $('steps');
    clear(ol);
    if (!ol) return;
    var steps = (a && a.reason && Array.isArray(a.reason.steps) && a.reason.steps.length) ? a.reason.steps : DEFAULT_STEPS;
    steps.forEach(function (text, idx) {
      var li = H.el('li', 'tl-item');
      li.appendChild(H.el('span', 'meta', 'Step ' + (idx + 1)));
      li.appendChild(H.el('span', null, str(text)));
      ol.appendChild(li);
    });
  }

  function stateFromGroup(g) {
    if (num(g.down) > 0) return 'down';
    if (num(g.degraded) > 0) return 'warn';
    return 'up';
  }

  function num(v) { var n = Number(v); return isNaN(n) ? 0 : n; }

  function renderSidebar(overview, activity) {
    var dl = $('net-now');
    clear(dl);
    var groups = H.list(overview && overview.groups).filter(function (g) { return g && num(g.total) > 0; });
    groups.forEach(function (g) {
      if (!dl) return;
      dl.appendChild(H.el('dt', null, g.label || g.key || ''));
      var dd = H.el('dd', null, g.summary || '');
      H.setState(dd, stateFromGroup(g), 'status');
      dl.appendChild(dd);
    });
    if (!groups.length && dl) H.emptyLine(dl, 'No devices connected yet. Add them in Device setup.');

    var count = num(overview && overview.waiting_approvals);
    setTextById('nav-appr', String(count));
    var nn = $('nav-net');
    if (nn) {
      if (!num(overview && overview.device_count)) {
        nn.textContent = '0 devices';
        H.setState(nn, null, 'status', true);
      } else {
        var down = num(overview.down_count);
        nn.textContent = down > 0 ? down + ' down' : 'all up';
        H.setState(nn, down > 0 ? 'down' : 'up', 'status');
      }
    }
    var t = H.fmtTime(overview && overview.polled_at);
    if (overview) setTextById('topbar-meta', (overview.source === 'live' ? 'Live probing on' : 'Live probing off') + (t ? ' \u00b7 checked ' + t : ''));

    var ol = $('activity');
    clear(ol);
    var items = H.list(activity);
    items.forEach(function (ev) {
      if (!ev || !ol) return;
      var li = H.el('li', 'tl-item');
      li.appendChild(H.el('span', 'meta', H.fmtTime(ev.happened_at)));
      li.appendChild(H.el('span', null, ev.summary || ''));
      ol.appendChild(li);
    });
    if (!items.length && ol) H.emptyLine(ol, 'No activity yet.');
  }

  // ---- actions -----------------------------------------------------------

  function reportFailure(control, err) {
    var blocked = H.blockedDetail(err);
    if (blocked) {
      var box = resultBox();
      if (box) { H.renderBlocked(box, blocked); return; }
    }
    H.reportActionError(control, err);
  }

  async function decide(control, verb) {
    var a = state.approval;
    if (!a || a.status !== 'waiting' || state.busy) return;
    state.busy = true;
    setControls('waiting');
    H.clearNotice(control);
    try {
      var row = await H.post('/approvals/' + encodeURIComponent(a.id) + '/' + verb, {});
      state.busy = false;
      if (row && typeof row === 'object' && row.id !== undefined) {
        renderProposal(row);
        renderImpact(row);
      } else {
        await reload();
      }
      if (verb === 'approve') {
        showResultText('Approved and recorded. Nothing was sent to ' + (row && row.target_device ? row.target_device : 'the device') + '. Use "Show the command to run" to get the command and rollback.', 'approved');
      } else {
        showResultText('Rejected and recorded. Nothing needs to be run.', 'rejected');
      }
    } catch (err) {
      state.busy = false;
      setControls(modeFor(state.approval));
      reportFailure(control, err);
    }
  }

  // Apply never writes to a device: the server answers 409 read_only with the
  // device, the command and the rollback, which renderBlocked shows.
  async function showCommand(control) {
    var a = state.approval;
    if (!a || a.status !== 'approved' || state.busy) return;
    state.busy = true;
    setControls('approved');
    H.clearNotice(control);
    try {
      var res = await H.post('/approvals/' + encodeURIComponent(a.id) + '/apply', {});
      // Not expected from this build; show the answer without claiming anything was applied.
      showResultText('The server answered: ' + (res && res.status ? statusLabel(res.status) : 'no details') + '.', 'info');
    } catch (err) {
      reportFailure(control, err);
    } finally {
      state.busy = false;
      setControls(modeFor(state.approval));
    }
  }

  function wireActions() {
    each(['btn-apply-main', 'btn-apply-phone'], function (b) {
      b.addEventListener('click', function () { decide(b, 'approve'); });
    });
    each(['btn-reject', 'btn-reject-phone'], function (b) {
      b.addEventListener('click', function () { decide(b, 'reject'); });
    });
    each(RUN_BUTTONS, function (b) {
      b.addEventListener('click', function () { showCommand(b); });
    });
    each(APPROVE_LINKS, function (a) {
      a.addEventListener('click', function (ev) {
        if (a.getAttribute('aria-disabled') === 'true' && ev && ev.preventDefault) ev.preventDefault();
      });
    });

    var form = $('ask-form');
    if (form) form.addEventListener('submit', async function (ev) {
      if (ev && ev.preventDefault) ev.preventDefault();
      var box = $('ask-msg');
      var text = box ? String(box.value || '').trim() : '';
      if (!text) return;
      var reply = $('ask-reply');
      var send = $('ask-send');
      if (send) send.disabled = true;
      try {
        var res = await H.post('/messages', { body: text });
        var agentText = (res && res.agent_message && (res.agent_message.body || res.agent_message.text)) || '';
        if (reply) reply.textContent = agentText || 'Message sent.';
        if (box) box.value = '';
      } catch (err) {
        var blocked = H.blockedDetail(err);
        if (blocked && reply) H.renderBlocked(reply, blocked);
        else if (reply) reply.textContent = H.errorText(err);
      } finally {
        if (send) send.disabled = false;
      }
    });
  }

  // ---- init --------------------------------------------------------------

  async function reload() {
    var a = await loadApproval();
    if (a) { renderProposal(a); renderImpact(a); renderSteps(a); }
    else renderEmpty();
    return a;
  }

  function soft(p) { return p.catch(function () { return null; }); }

  async function init() {
    wireActions();
    var side = Promise.all([soft(H.get('/tool_results?limit=20')), soft(H.get('/overview')), soft(H.get('/activity?limit=10'))]);
    try {
      var a = await reload();
      var r = await side;
      if (a) renderReason(a, r[0]);
      renderSidebar(r[1], r[2]);
    } catch (err) {
      renderEmpty();
      setTextById('page-meta', H.errorText(err));
      var r2 = await side;
      renderSidebar(r2[1], r2[2]);
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }
})();
