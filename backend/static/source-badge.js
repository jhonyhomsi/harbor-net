/* Data source badge.
   The badge must never claim "live" for data that did not come from a device.
   It reads /api/overview and shows exactly one of:
     "live"        source === "live" (HARBOR_LIVE=1, real probing on)
     "probing off" source === "off"  (probing disabled)
     "no devices"  device_count === 0, whatever the source
     "unknown"     the request failed or the value is not recognised */
(function () {
  "use strict";

  var SELECTOR = "[data-source-badge], [data-src]";

  function describe(data) {
    var d = data && typeof data === "object" ? data : {};
    var source = typeof d.source === "string" ? d.source : null;
    var count = typeof d.device_count === "number" ? d.device_count : null;
    var when = d.polled_at ? " Last poll: " + d.polled_at + "." : "";

    if (count === 0) {
      return {
        state: "empty",
        text: "no devices",
        title: "The inventory has no devices yet. Open Device setup to add one."
      };
    }
    if (source === "live") {
      return {
        state: "live",
        text: "live",
        title:
          "Real probing is on (HARBOR_LIVE=1)." +
          (count !== null ? " Devices: " + count + "." : "") +
          when
      };
    }
    if (source === "off") {
      return {
        state: "off",
        text: "probing off",
        title: "Live probing is disabled. Set HARBOR_LIVE=1 and restart the backend."
      };
    }
    return {
      state: "unknown",
      text: "unknown",
      title: "The backend reported an unrecognised source: " + String(source)
    };
  }

  function paint(info) {
    var nodes = document.querySelectorAll(SELECTOR);
    var i;
    for (i = 0; i < nodes.length; i++) {
      nodes[i].textContent = info.text;
      nodes[i].setAttribute("data-src", info.state);
      nodes[i].setAttribute("title", info.title);
    }
  }

  function refresh() {
    return fetch("/api/overview", { cache: "no-store" })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(function (data) {
        paint(describe(data));
      })
      .catch(function (err) {
        paint({
          state: "unknown",
          text: "unknown",
          title: "Could not determine the data source: " + err
        });
      });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", refresh);
  } else {
    refresh();
  }

  window.HarborSourceBadge = { refresh: refresh, describe: describe };
})();
