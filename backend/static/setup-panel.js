/* Device setup panel.
   It can probe, discover and save devices from the browser. Credentials
   are referenced by environment-variable name only; the panel never sends
   a secret value. Saving appends to the inventory file on the server.
   It reports what the backend says about readiness, and can trigger probes. */
(function () {
  "use strict";

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }

  function fact(label, value) {
    var d = el("div", "hsetup-fact");
    d.appendChild(el("b", null, label));
    d.appendChild(el("span", null, value));
    return d;
  }

  function pill(text, ok) {
    var p = el("span", "hsetup-pill", text);
    if (ok === true) p.setAttribute("data-ok", "1");
    if (ok === false) p.setAttribute("data-ok", "0");
    return p;
  }

  // Read a response as JSON without throwing on an empty or non-JSON body.
  function readJson(r) {
    return r.text().then(function (t) {
      var j = null;
      if (t) {
        try {
          j = JSON.parse(t);
        } catch (e) {
          j = null;
        }
      }
      return { ok: r.ok, status: r.status, j: j || {} };
    });
  }

  // Turn a readJson() result into the error shape HarborAPI uses
  // ({status, detail, data}) so blockedDetail / errorText apply here too.
  function asError(res) {
    var d = res && res.j ? res.j.detail : undefined;
    return {
      status: res ? res.status : 0,
      detail: d === undefined ? null : d,
      data: res ? res.j : null,
      message: ""
    };
  }

  var NET_MSG = "Could not reach the Harbor Net server. Check that the backend is running, then try again.";

  // The server's display text for a non-2xx answer (409 probing disabled,
  // 404 unknown device, 400 inventory error, anything else).
  function detailText(res) {
    var API = window.HarborAPI;
    if (API && API.errorText) return API.errorText(asError(res));
    var d = res && res.j ? res.j.detail : null;
    if (typeof d === "string" && d) return d;
    if (d && typeof d === "object" && typeof d.message === "string") return d.message;
    return "The server could not complete this request.";
  }

  // Show a failed setup request in `node`: a blocked-action notice for a
  // 409 with an object detail, the server's text otherwise.
  function showFailure(node, res) {
    var API = window.HarborAPI;
    var err = asError(res);
    var blocked = API && API.blockedDetail ? API.blockedDetail(err) : null;
    if (blocked && API.renderBlocked) {
      node.removeAttribute("data-state");
      API.renderBlocked(node, blocked);
      return;
    }
    notice(node, res && res.status === 409 ? "warn" : "down", detailText(res));
  }

  function notice(node, state, text) {
    node.textContent = text;
    node.setAttribute("data-state", state);
  }

  var CAP_BADGE = {
    ready: "Ready",
    setup_required: "Needs setup",
    read_only: "Manual step",
    needs_connection: "No connector"
  };

  // "What works now": GET /api/setup/capabilities, one row per feature.
  function loadCapabilities(box) {
    box.textContent = "";
    box.appendChild(el("p", "hsetup-quiet", "Checking features\u2026"));
    fetch("/api/setup/capabilities", { cache: "no-store" })
      .then(readJson)
      .then(function (res) {
        var feats = res.ok && res.j && Array.isArray(res.j.features) ? res.j.features : null;
        box.textContent = "";
        if (!feats) {
          box.appendChild(el("p", "hsetup-quiet", "Feature status is unavailable"));
          return;
        }
        if (!feats.length) {
          box.appendChild(el("p", "hsetup-quiet", "Feature status is unavailable"));
          return;
        }
        var ul = el("ul", "hsetup-caps");
        feats.forEach(function (f) {
          f = f || {};
          var state = CAP_BADGE.hasOwnProperty(f.state) ? f.state : "setup_required";
          var li = el("li", "hsetup-cap");
          li.setAttribute("data-cap-state", state);
          if (f.key) li.setAttribute("data-feature", String(f.key));
          var head = el("div", "hsetup-cap-head");
          head.appendChild(el("strong", null, f.label || f.key || "Feature"));
          var badge = el("span", "hsetup-badge", CAP_BADGE[state]);
          badge.setAttribute("data-cap-state", state);
          head.appendChild(badge);
          li.appendChild(head);
          if (f.message) li.appendChild(el("p", "hsetup-cap-msg", f.message));
          if (f.next_step) {
            li.appendChild(el("p", "hsetup-cap-next", "Next: " + f.next_step));
          }
          ul.appendChild(li);
        });
        box.appendChild(ul);
      })
      .catch(function () {
        box.textContent = "";
        box.appendChild(el("p", "hsetup-quiet", "Feature status is unavailable"));
      });
  }

  var overlay, body, launch;

  function build() {
    launch = el("button", "hsetup-launch", "Device setup");
    launch.type = "button";
    launch.addEventListener("click", open);
    document.body.appendChild(launch);

    overlay = el("div", "hsetup-overlay");
    var panel = el("div", "hsetup-panel");
    var close = el("button", "hsetup-close", "\u00d7");
    close.type = "button";
    close.setAttribute("aria-label", "Close");
    close.addEventListener("click", function () {
      overlay.setAttribute("data-open", "0");
    });
    panel.appendChild(close);
    panel.appendChild(el("h2", null, "Connect real devices"));
    panel.appendChild(
      el(
        "p",
        "hsetup-sub",
        "Check connectivity, discover devices, and save them to the inventory. Credentials are referenced by variable name only."
      )
    );
    body = el("div");
    panel.appendChild(body);
    overlay.appendChild(panel);
    overlay.addEventListener("click", function (e) {
      if (e.target === overlay) overlay.setAttribute("data-open", "0");
    });
    document.body.appendChild(overlay);
  }

  function open() {
    if (!overlay) {
      if (!document.body) return;
      build();
    }
    overlay.setAttribute("data-open", "1");
    load();
  }

  function refresh() {
    if (overlay && overlay.getAttribute("data-open") === "1") load();
  }

  // The panel body: "What works now" first, then the inventory sections.
  function startBody() {
    body.textContent = "";
    body.appendChild(el("h3", null, "What works now"));
    var caps = el("div", "hsetup-capwrap");
    body.appendChild(caps);
    loadCapabilities(caps);
    var rest = el("div", "hsetup-rest");
    body.appendChild(rest);
    return rest;
  }

  function load() {
    var rest = startBody();
    rest.appendChild(el("p", "hsetup-sub", "Loading\u2026"));
    Promise.all([
      fetch("/api/setup/inventory", { cache: "no-store" }).then(readJson),
      fetch("/api/setup/env", { cache: "no-store" }).then(readJson)
    ])
      .then(function (both) {
        if (!both[0].ok) {
          rest.textContent = "";
          var p = el("div", "hsetup-err");
          showFailure(p, both[0]);
          rest.appendChild(p);
          return;
        }
        render(rest, both[0].j, both[1].ok ? both[1].j : {});
      })
      .catch(function () {
        rest.textContent = "";
        rest.appendChild(el("p", "hsetup-err", NET_MSG));
      });
  }

  function render(target, inv, env) {
    inv = inv || {};
    env = env || {};
    target.textContent = "";
    var body = target;

    if (inv.next_step) {
      body.appendChild(el("p", "hsetup-next", "Next: " + inv.next_step));
    }
    if (inv.inventory_error) {
      body.appendChild(
        el("p", "hsetup-err", "Inventory error: " + inv.inventory_error)
      );
    }

    var facts = el("div", "hsetup-facts");
    facts.appendChild(fact("Live mode", inv.live_enabled ? "on" : "off"));
    facts.appendChild(fact("Device writes", inv.write_path || "disabled"));
    facts.appendChild(
      fact("Devices in inventory", String(inv.device_count || 0))
    );
    facts.appendChild(
      fact(
        "Ready to probe",
        (inv.ready_count || 0) + " of " + (inv.device_count || 0)
      )
    );
    facts.appendChild(
      fact("Drivers", (Array.isArray(inv.drivers_available) ? inv.drivers_available : []).join(", "))
    );
    facts.appendChild(
      fact(
        "Inventory file",
        inv.using_example_placeholders
          ? "example placeholders"
          : inv.inventory_path || "none"
      )
    );
    body.appendChild(facts);

    body.appendChild(el("h3", null, "Devices"));
    var devices = Array.isArray(inv.devices) ? inv.devices : [];
    if (!devices.length) {
      var empty = el(
        "p",
        "hsetup-empty",
        "No devices yet. Use the Add a device form below, paste the YAML into backend/config/inventory.local.yml, start the server with HARBOR_LIVE=1, then press Probe all and sync."
      );
      empty.setAttribute("data-state", "warn");
      body.appendChild(empty);
    } else {
      devices.forEach(function (d) {
        body.appendChild(deviceRow(d || {}));
      });
    }

    // --- Network checks ---
    body.appendChild(el("h3", null, "Network checks"));

    // Vantage: where the console probes from
    var vBox = el("div", "hsetup-vbox");
    vBox.appendChild(el("p", "hsetup-quiet", "Checking vantage point\u2026"));
    body.appendChild(vBox);
    fetch("/api/setup/vantage", { cache: "no-store" })
      .then(readJson)
      .then(function (vRes) {
        vBox.textContent = "";
        if (!vRes.ok) {
          vBox.appendChild(el("p", "hsetup-err", "Could not read vantage point."));
          return;
        }
        var v = vRes.j;
        var vFacts = el("div", "hsetup-facts");
        vFacts.appendChild(fact("Console host", v.hostname || "?"));
        vFacts.appendChild(fact("Live mode", v.live_enabled ? "on" : "off"));
        vFacts.appendChild(fact("Inventory file", v.inventory_file || "?"));
        var ifaces = Array.isArray(v.interfaces) ? v.interfaces : [];
        var lan = ifaces.filter(function (i) { return i.kind === "lan"; });
        vFacts.appendChild(fact("LAN addresses", lan.map(function (i) { return i.address; }).join(", ") || "none"));
        vFacts.appendChild(fact("Default gateway", v.default_gateway ? v.default_gateway.gateway || "direct" : "none"));
        if (v.tailnet && v.tailnet.available) {
          vFacts.appendChild(fact("Tailnet", "connected as " + (v.tailnet.hostname || "?")));
        } else {
          vFacts.appendChild(fact("Tailnet", "not connected"));
        }
        vBox.appendChild(vFacts);
        if (v.route_note) {
          vBox.appendChild(el("p", "hsetup-hint", v.route_note));
        }
      })
      .catch(function () {
        vBox.textContent = "";
        vBox.appendChild(el("p", "hsetup-err", "Could not reach the server."));
      });

    // Check one address
    var checkRow = el("div", "hsetup-checkrow");
    var checkInput = el("input", "hsetup-input");
    checkInput.type = "text";
    checkInput.placeholder = "IP or hostname (e.g. 10.200.5.1)";
    checkInput.id = "hs-check-host";
    checkRow.appendChild(checkInput);
    var checkBtn = el("button", "hsetup-btn", "Check");
    checkBtn.type = "button";
    checkRow.appendChild(checkBtn);
    body.appendChild(checkRow);
    var checkOut = el("div", "hsetup-result");
    body.appendChild(checkOut);
    checkBtn.addEventListener("click", function () {
      var host = checkInput.value.trim();
      if (!host) return;
      checkBtn.disabled = true;
      checkOut.textContent = "Pinging " + host + "\u2026";
      checkOut.removeAttribute("data-state");
      fetch("/api/setup/check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ host: host })
      })
        .then(readJson)
        .then(function (res) {
          checkBtn.disabled = false;
          if (!res.ok) {
            showFailure(checkOut, res);
            return;
          }
          var j = res.j;
          if (j.reachable) {
            notice(checkOut, "up", host + " is reachable (" + (j.latency_ms || "?") + " ms)" + (j.in_inventory ? " \u2014 in inventory as " + j.in_inventory : ""));
          } else {
            notice(checkOut, "down", host + " \u2014 no reply (" + (j.error || "unreachable") + ")" + (j.route && j.route.note ? " " + j.route.note : ""));
          }
        })
        .catch(function () {
          checkBtn.disabled = false;
          notice(checkOut, "down", NET_MSG);
        });
    });

    // Discover a subnet
    var discRow = el("div", "hsetup-checkrow");
    var discInput = el("input", "hsetup-input");
    discInput.type = "text";
    discInput.placeholder = "Network (e.g. 10.200.5.0/24)";
    discInput.id = "hs-disc-network";
    discRow.appendChild(discInput);
    var discBtn = el("button", "hsetup-btn", "Discover");
    discBtn.type = "button";
    discRow.appendChild(discBtn);
    body.appendChild(discRow);
    var discOut = el("div", "hsetup-result");
    body.appendChild(discOut);
    discBtn.addEventListener("click", function () {
      var net = discInput.value.trim();
      if (!net) return;
      discBtn.disabled = true;
      discOut.textContent = "Sweeping " + net + "\u2026";
      discOut.removeAttribute("data-state");
      fetch("/api/setup/discover", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ network: net })
      })
        .then(readJson)
        .then(function (res) {
          discBtn.disabled = false;
          if (!res.ok) {
            showFailure(discOut, res);
            return;
          }
          var j = res.j;
          discOut.textContent = "";
          notice(discOut, "up", "Found " + (j.responded || 0) + " of " + (j.scanned || 0) + " addresses in " + (j.seconds || "?") + "s");
          if (j.hosts && j.hosts.length) {
            var tbl = el("table", "hsetup-disctable");
            var thead = el("thead");
            var htr = el("tr");
            ["Host", "Latency", "In inventory"].forEach(function (h) {
              htr.appendChild(el("th", null, h));
            });
            thead.appendChild(htr);
            tbl.appendChild(thead);
            var tbody = el("tbody");
            j.hosts.forEach(function (h) {
              var tr = el("tr");
              tr.appendChild(el("td", "hsetup-code", h.host));
              tr.appendChild(el("td", null, (h.latency_ms || "?") + " ms"));
              tr.appendChild(el("td", null, h.in_inventory || "\u2014"));
              tbody.appendChild(tr);
            });
            tbl.appendChild(tbody);
            discOut.appendChild(tbl);
          }
        })
        .catch(function () {
          discBtn.disabled = false;
          notice(discOut, "down", NET_MSG);
        });
    });

    body.appendChild(el("h3", null, "Add a device"));
    var addWrap = el("div", "hsetup-addwrap");
    body.appendChild(addWrap);
    if (window.HarborSetupForm) {
      window.HarborSetupForm.mount(addWrap);
    } else {
      addWrap.appendChild(
        el("p", "hsetup-sub", "add-device form not loaded")
      );
    }

    body.appendChild(el("h3", null, "Credential variables"));
    var row = el("div", "hsetup-envrow");
    var known = (env && env.known && typeof env.known === "object") ? env.known : {};
    Object.keys(known).forEach(function (k) {
      row.appendChild(pill(k + (known[k] ? " set" : " not set"), !!known[k]));
    });
    body.appendChild(row);
    if (env && env.note) {
      body.appendChild(el("p", "hsetup-sub", env.note));
    }

    body.appendChild(el("h3", null, "Sync"));
    var syncBtn = el("button", "hsetup-btn", "Probe all and sync into console");
    syncBtn.type = "button";
    var syncOut = el("div", "hsetup-result");
    syncBtn.addEventListener("click", function () {
      syncBtn.disabled = true;
      syncOut.textContent = "Probing every inventory device\u2026";
      syncOut.removeAttribute("data-state");
      fetch("/api/setup/sync", { method: "POST" })
        .then(readJson)
        .then(function (res) {
          syncBtn.disabled = false;
          if (!res.ok) {
            showFailure(syncOut, res);
            return;
          }
          var j = res.j;
          notice(
            syncOut,
            "up",
            "Synced " +
              (j.synced || 0) +
              " (" +
              (j.created || 0) +
              " new, " +
              (j.updated || 0) +
              " updated) \u2014 " +
              (j.reachable || 0) +
              " reachable, " +
              (j.unreachable || 0) +
              " not reachable."
          );
          var ul = el("ul", "hsetup-steps");
          (Array.isArray(j.results) ? j.results : []).forEach(function (r2) {
            r2 = r2 || {};
            var err = r2.probe_error || r2.error;
            var li = el("li");
            li.setAttribute("data-state", r2.reachable ? "up" : "down");
            li.appendChild(el("span", "hsetup-code", r2.name || "?"));
            li.appendChild(
              document.createTextNode(
                " " +
                  (r2.host || "") +
                  " \u2014 " +
                  (r2.reachable ? "reachable" : "no reply") +
                  (err ? " (" + err + ")" : "")
              )
            );
            ul.appendChild(li);
          });
          syncOut.appendChild(ul);
          if (window.HarborSourceBadge) window.HarborSourceBadge.refresh();
        })
        .catch(function () {
          syncBtn.disabled = false;
          notice(syncOut, "down", NET_MSG);
        });
    });
    body.appendChild(syncBtn);
    body.appendChild(syncOut);

    body.appendChild(el("h3", null, "How to add a device"));
    var steps = el("ul", "hsetup-steps");
    [
      "Use the Add a device form below to generate YAML, or use the Save button to write directly.",
      "For SNMP or SSH, reference an environment variable name under refs: never a password.",
      "Export those variables in the shell that starts the backend.",
      "Set HARBOR_LIVE=1 and restart the backend.",
      "Come back here and press Probe all and sync."
    ].forEach(function (t) {
      steps.appendChild(el("li", null, t));
    });
    body.appendChild(steps);
  }

  function deviceRow(d) {
    var box = el("div", "hsetup-dev");
    box.setAttribute("data-ready", d.ready ? "1" : "0");
    box.setAttribute("data-state", d.probe_error ? "down" : d.ready ? "up" : "warn");
    var head = el("div", "hsetup-dev-head");
    head.appendChild(el("strong", null, d.name));
    head.appendChild(el("span", "hsetup-code", d.host));
    head.appendChild(pill(d.driver));
    if (d.group) head.appendChild(pill(d.group));
    head.appendChild(pill(d.ready ? "ready" : "not ready", !!d.ready));

    var actions = el("div", "hsetup-probe");
    var btn = el("button", "hsetup-btn", "Test");
    btn.type = "button";
    var out = el("div", "hsetup-result");
    btn.addEventListener("click", function () {
      btn.disabled = true;
      out.textContent = "Probing " + d.host + "\u2026";
      out.removeAttribute("data-state");
      fetch("/api/setup/probe/" + encodeURIComponent(d.name || ""), {
        method: "POST"
      })
        .then(readJson)
        .then(function (res) {
          btn.disabled = false;
          var j = res.j;
          if (!res.ok) {
            showFailure(out, res);
            return;
          }
          var err = j.probe_error || j.error;
          if (!j.attempted) {
            notice(out, "warn", "Not attempted \u2014 " + (err || "not ready"));
            return;
          }
          if (j.reachable) {
            notice(
              out,
              "up",
              "Reachable in " + j.latency_ms + " ms via " + (j.probe_source || d.driver)
            );
          } else {
            notice(out, "down", "No reply \u2014 " + (err || "unreachable"));
          }
        })
        .catch(function () {
          btn.disabled = false;
          notice(out, "down", NET_MSG);
        });
    });
    actions.appendChild(btn);
    head.appendChild(actions);
    box.appendChild(head);

    if (Array.isArray(d.credentials_missing) && d.credentials_missing.length) {
      var miss = el("p", "hsetup-result");
      miss.appendChild(document.createTextNode("Missing variables: "));
      d.credentials_missing.forEach(function (n, i) {
        if (i) miss.appendChild(document.createTextNode(", "));
        miss.appendChild(el("span", "hsetup-code", n));
      });
      box.appendChild(miss);
    }
    if (d.probe_error) {
      var pe = el("p", "hsetup-result");
      pe.setAttribute("data-state", "down");
      pe.appendChild(document.createTextNode("Last probe error: "));
      pe.appendChild(el("span", "hsetup-code", d.probe_error));
      box.appendChild(pe);
    }
    if (Array.isArray(d.problems) && d.problems.length) {
      var ul = el("ul");
      d.problems.forEach(function (p) {
        ul.appendChild(el("li", null, p));
      });
      box.appendChild(ul);
    }
    box.appendChild(out);
    return box;
  }

  function init() {
    if (!overlay) build();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
  // Public API: HarborSetup.open() shows the panel and reloads it;
  // HarborSetup.refresh() reloads it only when it is already open.
  window.HarborSetup = Object.assign(window.HarborSetup || {}, { open: open, refresh: refresh });
  window.HarborSetupPanel = window.HarborSetup;
})();
