/* Add-device form for the Harbor Net setup panel.

   It generates inventory YAML for you to paste, or saves directly via
   the Save button. It never asks for a password or community string:
   credential fields take the NAME of an environment variable. */
(function () {
  "use strict";

  var OPTS = null;

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }

  function field(labelText, input, hintText) {
    var wrap = el("div", "hsetup-field");
    var lab = el("label", null, labelText);
    if (input.id) lab.setAttribute("for", input.id);
    wrap.appendChild(lab);
    wrap.appendChild(input);
    if (hintText) wrap.appendChild(el("small", "hsetup-hint", hintText));
    return wrap;
  }

  function input(id, placeholder, value) {
    var i = document.createElement("input");
    i.type = "text";
    i.id = id;
    i.className = "hsetup-input";
    i.autocomplete = "off";
    if (placeholder) i.placeholder = placeholder;
    if (value !== undefined) i.value = value;
    return i;
  }

  function select(id, values, blankLabel) {
    var s = document.createElement("select");
    s.id = id;
    s.className = "hsetup-input";
    if (blankLabel) {
      var o0 = document.createElement("option");
      o0.value = "";
      o0.textContent = blankLabel;
      s.appendChild(o0);
    }
    values.forEach(function (v) {
      var o = document.createElement("option");
      o.value = v;
      o.textContent = v;
      s.appendChild(o);
    });
    return s;
  }

  function driverSpec(name) {
    var list = (OPTS && OPTS.drivers) || [];
    for (var i = 0; i < list.length; i++) {
      if (list[i].value === name) return list[i];
    }
    return { value: name, refs: [] };
  }


  function collect(root) {
    var driver = root.querySelector("#hsf-driver").value;
    var refs = {};
    driverSpec(driver).refs.forEach(function (r) {
      var box = root.querySelector("#hsf-ref-" + r.key);
      if (box && box.value.trim()) refs[r.key] = box.value.trim();
    });
    var payload = {
      name: root.querySelector("#hsf-name").value.trim(),
      host: root.querySelector("#hsf-host").value.trim(),
      driver: driver,
      group: root.querySelector("#hsf-group").value || null,
      site: root.querySelector("#hsf-site").value.trim() || null,
      timeout: parseFloat(root.querySelector("#hsf-timeout").value) || 3.0,
      refs: refs
    };
    return payload;
  }

  function showErrors(out, errors, warnings) {
    out.textContent = "";
    out.setAttribute("data-state", "error");
    var box = el("div", "hsetup-formmsg");
    box.setAttribute("data-kind", "error");
    box.appendChild(el("strong", null, "Not generated yet - fix these:"));
    var ul = el("ul", "hsetup-errlist");
    (errors || []).forEach(function (e) {
      ul.appendChild(el("li", null, e));
    });
    box.appendChild(ul);
    out.appendChild(box);
    if (warnings && warnings.length) out.appendChild(warnBox(warnings));
  }

  function warnBox(warnings) {
    var box = el("div", "hsetup-formmsg");
    box.setAttribute("data-kind", "warn");
    box.appendChild(el("strong", null, "Worth checking:"));
    var ul = el("ul", "hsetup-errlist");
    warnings.forEach(function (w) {
      ul.appendChild(el("li", null, w));
    });
    box.appendChild(ul);
    return box;
  }

  function showResult(out, data) {
    out.textContent = "";
    out.setAttribute("data-state", "ok");

    var ok = el("div", "hsetup-formmsg");
    ok.setAttribute("data-kind", "ok");
    ok.appendChild(
      el(
        "strong",
        null,
        data.append_to_existing
          ? "YAML ready - append this to your inventory file"
          : "YAML ready - create the inventory file with this"
      )
    );
    ok.appendChild(
      el(
        "div",
        "hsetup-hint",
        "Generated only. Use the Save button below to write it, or copy the YAML."
      )
    );
    out.appendChild(ok);

    if (data.warnings && data.warnings.length) out.appendChild(warnBox(data.warnings));

    var yamlText = data.append_to_existing ? data.device_yaml : data.full_file_yaml;

    var head = el("div", "hsetup-yamlhead");
    head.appendChild(el("code", "hsetup-path", data.target_file));
    var copy = el("button", "hsetup-btn", "Copy YAML");
    copy.type = "button";
    copy.addEventListener("click", function () {
      var done = function () {
        copy.textContent = "Copied";
        setTimeout(function () {
          copy.textContent = "Copy YAML";
        }, 1500);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(yamlText).then(done, function () {
          pre.focus();
        });
      } else {
        pre.focus();
      }
    });
    head.appendChild(copy);
    out.appendChild(head);

    var pre = el("textarea", "hsetup-yaml");
    pre.readOnly = true;
    pre.rows = Math.min(20, yamlText.split("\n").length + 1);
    pre.value = yamlText;
    out.appendChild(pre);

    var steps = el("ol", "hsetup-steps");
    (data.next_steps || []).forEach(function (s) {
      steps.appendChild(el("li", null, s));
    });
    out.appendChild(el("div", "hsetup-subhead", "Then, on the server:"));
    out.appendChild(steps);
  }


  function buildRefFields(root, driver) {
    var holder = root.querySelector("#hsf-refs");
    holder.textContent = "";
    var spec = driverSpec(driver);
    if (!spec.refs.length) {
      holder.appendChild(
        el("div", "hsetup-hint", "icmp needs no credentials - ping only.")
      );
      return;
    }
    holder.appendChild(
      el(
        "div",
        "hsetup-subhead",
        "Credentials - give the NAME of an environment variable, not the secret"
      )
    );
    spec.refs.forEach(function (r) {
      var box = input("hsf-ref-" + r.key, r.placeholder, r.placeholder);
      box.setAttribute("spellcheck", "false");
      holder.appendChild(
        field(
          r.label,
          box,
          "The console reads this variable on the server at probe time. Never type the secret here."
        )
      );
    });
  }

  function buildForm(root) {
    var form = el("div", "hsetup-form");

    var nameI = input("hsf-name", "sw-lab-01");
    var hostI = input("hsf-host", "192.0.2.10");
    var driverS = select("hsf-driver", (OPTS.drivers || []).map(function (d) {
      return d.value;
    }));
    var groupS = select("hsf-group", OPTS.groups || [], "(none)");
    var siteI = input("hsf-site", "main-building");
    var timeoutI = input("hsf-timeout", "3.0", "3.0");

    form.appendChild(field("Device name", nameI, "Unique, e.g. sw-lab-01"));
    form.appendChild(field("Host / IP", hostI, "IP address or DNS name"));
    form.appendChild(field("Driver", driverS, "How the console reaches it, read-only"));
    form.appendChild(field("Group", groupS, "Where the UI puts it"));
    form.appendChild(field("Site", siteI, "Optional label"));
    form.appendChild(field("Timeout (s)", timeoutI, "0.1 to 60"));

    var refs = el("div", "hsetup-refs");
    refs.id = "hsf-refs";
    form.appendChild(refs);

    var actions = el("div", "hsetup-actions");
    var genBtn = el("button", "hsetup-btn", "Generate YAML");
    genBtn.type = "button";
    genBtn.setAttribute("data-primary", "1");
    actions.appendChild(genBtn);
    var saveBtn = el("button", "hsetup-btn", "Save to inventory");
    saveBtn.type = "button";
    saveBtn.setAttribute("data-primary", "1");
    saveBtn.style.marginLeft = "8px";
    actions.appendChild(saveBtn);
    var note = el(
      "span",
      "hsetup-hint",
      "Generate YAML to copy, or Save to write directly."
    );
    actions.appendChild(note);
    form.appendChild(actions);

    var out = el("div", "hsetup-formout");
    out.id = "hsf-out";
    form.appendChild(out);

    driverS.addEventListener("change", function () {
      buildRefFields(form, driverS.value);
    });

    genBtn.addEventListener("click", function () {
      genBtn.disabled = true;
      genBtn.textContent = "Generating...";
      var payload = collect(form);
      fetch("/api/setup/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        cache: "no-store"
      })
        .then(function (r) {
          return r.json().then(function (j) {
            return { status: r.status, body: j };
          });
        })
        .then(function (res) {
          if (res.status === 200) {
            showResult(out, res.body);
          } else if (res.body && res.body.detail && res.body.detail.errors) {
            showErrors(out, res.body.detail.errors, res.body.detail.warnings);
          } else if (res.body && Array.isArray(res.body.detail)) {
            showErrors(
              out,
              res.body.detail.map(function (d) {
                return (
                  (d.loc ? d.loc[d.loc.length - 1] + ": " : "") +
                  (d.msg || "invalid value")
                );
              }),
              []
            );
          } else {
            showErrors(out, ["request failed with status " + res.status], []);
          }
        })
        .catch(function (e) {
          showErrors(out, ["could not reach the backend: " + e.message], []);
        })
        .then(function () {
          genBtn.disabled = false;
          genBtn.textContent = "Generate YAML";
        });
    });

    saveBtn.addEventListener("click", function () {
      saveBtn.disabled = true;
      saveBtn.textContent = "Saving...";
      var payload = collect(form);
      fetch("/api/setup/devices", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        cache: "no-store"
      })
        .then(function (r) {
          return r.json().then(function (j) {
            return { status: r.status, body: j };
          });
        })
        .then(function (res) {
          if (res.status === 200) {
            out.textContent = "";
            out.setAttribute("data-state", "ok");
            var ok = el("div", "hsetup-formmsg");
            ok.setAttribute("data-kind", "ok");
            ok.appendChild(el("strong", null, "Saved " + payload.name + " to inventory"));
            if (res.body.backup_file) {
              ok.appendChild(el("div", "hsetup-hint", "Backup: " + res.body.backup_file));
            }
            if (res.body.env_vars_to_export && res.body.env_vars_to_export.length) {
              ok.appendChild(el("div", "hsetup-hint", "Export these variables, then restart: " + res.body.env_vars_to_export.join(", ")));
            }
            out.appendChild(ok);
            if (res.body.next_steps) {
              var steps = el("ol", "hsetup-steps");
              res.body.next_steps.forEach(function (s) {
                steps.appendChild(el("li", null, s));
              });
              out.appendChild(steps);
            }
          } else if (res.body && res.body.detail && res.body.detail.errors) {
            showErrors(out, res.body.detail.errors, res.body.detail.warnings);
          } else if (res.body && typeof res.body.detail === "string") {
            showErrors(out, [res.body.detail], []);
          } else {
            showErrors(out, ["save failed with status " + res.status], []);
          }
        })
        .catch(function (e) {
          showErrors(out, ["could not reach the backend: " + e.message], []);
        })
        .then(function () {
          saveBtn.disabled = false;
          saveBtn.textContent = "Save to inventory";
        });
    });

    root.appendChild(form);
    buildRefFields(form, driverS.value);
  }

  function mount(root) {
    if (!root) return;
    root.textContent = "";
    fetch("/api/setup/form-options", { cache: "no-store" })
      .then(function (r) {
        return r.json();
      })
      .then(function (data) {
        OPTS = data;
        buildForm(root);
      })
      .catch(function (e) {
        root.appendChild(
          el("div", "hsetup-hint", "add-device form unavailable: " + e.message)
        );
      });
  }

  window.HarborSetupForm = { mount: mount };
})();
