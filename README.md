# Harbor Net — school network agent console

A FastAPI application that serves a three-screen network operations console
for the school network, backed by a **read-only** device access layer
(ICMP / SNMP GET-WALK / SSH show-commands).

Nothing in this application can write to a network device. Every write primitive
raises, and live device access is opt-in via a single environment variable. The
enforced guarantees, and the tests behind them, are listed once under
[Safety model](#safety-model).

## Layout

```
index.html  network.html  approval.html  style.css   the three UI screens
backend/app/                                         FastAPI application
backend/app/drivers/                                 icmp, snmp, ssh, resolver
backend/app/inventory.py                             inventory + credential-ref loader
backend/static/                                      api.js and one script per page
backend/tests/                                       pytest regression suite
backend/config/inventory.example.yml                 inventory template (copy, do not edit)
.github/workflows/tests.yml                          CI: pinned install + pytest
```

## Quick start (empty database, no devices)

```bash
cd backend
python3 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python reset_db.py          # creates empty backend/data/harbor.db (gitignored)
./.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8098
```

Open http://127.0.0.1:8098/ — the console starts with an empty database. No
devices are shown until you add them to the inventory and sync. The badge at
the top of every page reads **Source live** when live mode is enabled and
devices have been probed.

## API surface

```
GET  /api/health              GET  /api/approvals
GET  /api/status              GET  /api/messages
GET  /api/overview            GET  /api/vouchers
GET  /api/devices             GET  /api/ports
GET  /api/devices/{name}      GET  /api/drivers/status
GET  /api/vlans               GET  /api/drivers/probe
GET  /api/sites               POST /api/poll
GET  /api/activity            POST /api/tools/switch_port_status
GET  /api/setup/vantage       POST /api/setup/check
GET  /api/setup/inventory     POST /api/setup/discover
GET  /api/setup/form-options  POST /api/setup/devices
POST /api/setup/probe/{name}  POST /api/setup/generate
POST /api/setup/sync          POST /api/approvals/{id}/approve
                              POST /api/approvals/{id}/apply
```

`/api/devices` and `/api/overview` label every response with `source`
(`live` or `down`) and `polled_at`.

## Adding and connecting real devices

The console starts empty. Connecting real school hardware requires three
things: an inventory entry, the credentials in the environment, and live mode.
Nothing is ever written to a device at any point; see
[Safety model](#safety-model) for what is enforced and how.

### 1. Describe the device in the inventory

```bash
cp backend/config/inventory.example.yml backend/config/inventory.local.yml
```

Then edit `backend/config/inventory.local.yml` on the server. That filename is
gitignored (`.gitignore:16`), so your real topology and credential variable
names never reach the repository, and a template with commented examples is
already in place.

Per-device keys:

| Key | Required | Notes |
|---|---|---|
| `name` | yes | must match the device name used by the console |
| `host` | yes | IP or hostname |
| `driver` | no | `icmp` (default), `snmp` or `ssh` |
| `group` | no | `firewall` `switch` `ap` `controller` `ssid` `server` `cctv` `nvr` `laptop_group` `site` |
| `site` | no | site label |
| `timeout` | no | seconds, overrides `defaults.timeout` |
| `options` | no | driver options, e.g. `snmp_version: "2c"`, `device_type: cisco_ios` |
| `refs` | no | maps a credential to the NAME of an environment variable |

An SNMP device:

```yaml
devices:
  - name: sw-floor1-a
    host: 10.200.1.11
    driver: snmp
    group: switch
    site: main-building
    options:
      snmp_version: "2c"
    refs:
      snmp_community: HARBOR_SNMP_COMMUNITY
```

An SSH device:

```yaml
  - name: sw-f3-core
    host: 10.20.1.13
    driver: ssh
    refs:
      ssh_username: HARBOR_SSH_USER
      ssh_password: HARBOR_SSH_PASS
```

Never put a password, community string or key in this file. The loader
**rejects any inventory containing a literal secret**. Under `refs:` you give
the *name* of an environment variable; only that name is stored, and the API
never returns the value behind it.

#### Recognised `refs` keys

| refs key | used by | driver argument |
| ----------------------------- | ------- | --------------- |
| `snmp_community` / `community`| snmp    | `community_env` |
| `ssh_username` / `ssh_user`   | ssh     | `username_env`  |
| `ssh_password` / `ssh_pass`   | ssh     | `password_env`  |

These six keys are the only ones `backend/app/drivers/resolver.py` can map onto
a driver argument. A `refs` key outside this table is reported as a problem by
`/api/setup/inventory` rather than silently ignored, and the form described
below refuses to emit one, so you cannot end up with a device whose credentials
never reach its driver.

### Adding devices from the UI

The **Device setup** panel on every page has several ways to add and connect
devices:

**Network checks** — see where the console probes from (hostname, interfaces,
gateway, Tailscale status), check if a single address is reachable, and
discover devices on a subnet by sweeping it with ping.

**Add a device form** — generates inventory YAML for you to paste, or saves
directly to the inventory file. Fill in name, host, and driver (icmp needs no
credentials; snmp asks for the community *variable name*; ssh asks for
username and password *variable names*), optionally set group, site and
timeout, then click **Generate** to get YAML or **Save to inventory** to
write it directly.

Credential fields take the *name* of an environment variable and never its
value. Names must match `^[A-Z][A-Z0-9_]*$`, so a real password or community
string cannot be submitted at all.

Form endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/setup/form-options` | drivers, groups, legal `refs` keys, target path |
| `POST` | `/api/setup/generate` | validate a draft, return YAML text plus next steps |
| `POST` | `/api/setup/devices` | save a device to the inventory file |

Network check endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/setup/vantage` | console host, interfaces, gateway, Tailscale status |
| `POST` | `/api/setup/check` | ping a single address, show route and reachability |
| `POST` | `/api/setup/discover` | sweep a subnet (max /24), list responding hosts |

### 2. Export the credentials

Export them in the shell that will start the backend. The process reads its
environment once at startup, so a variable exported afterwards has no effect
until you restart.

```bash
export HARBOR_SNMP_COMMUNITY='your-read-only-community'
export HARBOR_SSH_USER='readonly-user'
export HARBOR_SSH_PASS='...'
```

Any variable named in a device's `refs` block is read from the environment, so
if you reference e.g. `HARBOR_SNMP_COMMUNITY_MAIN` for one site, export that
exact name. `GET /api/drivers/status` returns a `missing_credentials` map
naming which variables are still unset, per device, and `/api/setup/env`
reports which Harbor variables are set as booleans only, never values.

### 3. Enable live mode and restart

```bash
export HARBOR_LIVE=1
cd backend
./.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8098
```

### 4. Check readiness

```bash
curl -s localhost:8098/api/setup/inventory | python3 -m json.tool
```

The response tells you which file was loaded, how many devices are ready, which
environment variables are still missing, and what to do next.

### 5. Test one device, then sync

```bash
curl -s -X POST localhost:8098/api/setup/probe/sw-floor1-a   # read-only probe
curl -s -X POST localhost:8098/api/setup/sync                # probe all, upsert
```

`sync` probes every inventory device and upserts it into the console database.
Re-running it updates existing rows instead of duplicating them.

The **Device setup** button at the bottom right of any page does all of the
above from the browser: readiness per device, missing variables, a Test button
per device, Probe all and sync, network checks, and the Add a device form.

### What "live" means here

A device row is labelled `live` only when a real probe actually produced it.
Setting `HARBOR_LIVE=1` is not enough on its own:

* probe succeeds -> row is `live`, `status` reflects the device
* probe fails -> row shows `down` with the error

The console never presents stale or unreachable values as fresh readings
from hardware.

### Inventory file lookup order

`HARBOR_INVENTORY`, then `backend/config/inventory.local.yml`, then the shared
`inventory.yml`, then `inventory.example.yml` (placeholders only).

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `HARBOR_LIVE` | `0` | `1` enables real device access; anything else disables probing |
| `HARBOR_INVENTORY` | unset | override path to the inventory file |
| `HARBOR_POLL_SECONDS` | see code | background poll interval |
| `HARBOR_POLLER_DISABLED` | unset | set to disable the background poller |
| `HARBOR_SNMP_COMMUNITY` | unset | SNMP community fallback |
| `HARBOR_SSH_USER` | unset | SSH username |
| `HARBOR_SSH_PASS` | unset | SSH password |

Any other variable named in a device's `refs` block is also read from the
environment.

## Safety model

This is the single list of what the application is prevented from doing. Each
item is enforced in code and covered by the test suite:

- Every driver's `write`, `configure`, `set_config` and `apply_config` raise
  `DriverWriteForbidden`. `snmp_set()` raises `SnmpForbiddenOperation`.
- The SNMP driver performs GET and WALK only, against an OID allowlist.
- The SSH driver accepts allowlisted `show` commands only, and denies shell
  chaining (`;`, `&&`, backticks, `$(...)`). `show running-config` and
  `show startup-config` are denied so device secrets never reach the logs.
- The SSH driver also denies `reset` and `factory-reset`.
- Approving and applying a change writes to the local database only. The
  regression suite asserts that applying a change opens **zero network sockets**
  and calls **no driver method**, with a positive control proving the check can
  fail.
- No endpoint accepts a credential over HTTP. `POST /api/setup/generate` only
  returns YAML text. `POST /api/setup/devices` appends to the inventory file
  with a timestamped backup.
- The add-device form rejects any field value that does not match
  `^[A-Z][A-Z0-9_]*$` in a `refs` field, so a literal password or community
  string cannot be submitted.

## Tests

```bash
cd backend
./.venv/bin/python -m pytest tests/ -v
```

121 tests covering: approvals, blocked actions, device setup, empty state,
group naming, read-only enforcement, setup connect (vantage/check/discover/save),
and setup form generation.

## Known gaps

- The approval apply path writes to the local database only. It does not
  configure anything on a device.
- `POST /api/tools/switch_port_status` requires a switch in the inventory with
  driver `snmp` or `ssh` and its credential variables exported.
- Agent chat and guest vouchers have no connector to a real controller yet.
- The console has no login or authentication layer.
