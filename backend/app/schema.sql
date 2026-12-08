CREATE TABLE IF NOT EXISTS sites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    kind TEXT,
    vpn_status TEXT,
    note TEXT
);

CREATE TABLE IF NOT EXISTS vlans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vlan_id INTEGER UNIQUE,
    name TEXT NOT NULL,
    cidr TEXT,
    client_count INTEGER,
    note TEXT
);

CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    group_name TEXT NOT NULL CHECK (group_name IN ('firewall','switch','ap','controller','ssid','server','cctv','nvr','laptop_group','site')),
    label TEXT,
    status TEXT NOT NULL CHECK (status IN ('up','degraded','down')),
    ip TEXT,
    vlan_id INTEGER,
    detail TEXT,
    uplink_device TEXT,
    uplink_port INTEGER,
    poe INTEGER,
    last_reply TEXT,
    down_since TEXT,
    site_id INTEGER REFERENCES sites(id),
    model TEXT,
    role TEXT,
    scheduled_off INTEGER DEFAULT 0,
    probe_error TEXT
);

CREATE INDEX IF NOT EXISTS idx_devices_group_name ON devices(group_name);
CREATE INDEX IF NOT EXISTS idx_devices_status ON devices(status);

CREATE TABLE IF NOT EXISTS ports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_name TEXT NOT NULL,
    port_number INTEGER NOT NULL,
    link_status TEXT,
    poe_watts REAL,
    last_up TEXT,
    connected_device TEXT
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    author TEXT NOT NULL CHECK (author IN ('user','agent')),
    body TEXT NOT NULL,
    title TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_created_at ON messages(created_at);

CREATE TABLE IF NOT EXISTS tool_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id INTEGER NULL REFERENCES messages(id),
    tool_name TEXT NOT NULL,
    ran_at TEXT NOT NULL,
    payload_json TEXT
);

CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    target_device TEXT,
    status TEXT NOT NULL CHECK (status IN ('waiting','approved','rejected','applied','failed')),
    proposed_at TEXT,
    decided_at TEXT,
    applied_at TEXT,
    chain TEXT,
    diff_json TEXT,
    command TEXT,
    impact_json TEXT,
    rollback_json TEXT,
    reason_json TEXT
);

CREATE TABLE IF NOT EXISTS vouchers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    site TEXT,
    vlan_id INTEGER,
    duration_minutes INTEGER,
    device_limit INTEGER,
    created_at TEXT,
    expires_at TEXT,
    status TEXT
);

CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    happened_at TEXT NOT NULL,
    summary TEXT NOT NULL,
    changed INTEGER DEFAULT 0,
    kind TEXT
);

CREATE INDEX IF NOT EXISTS idx_activity_happened_at ON activity(happened_at);

-- Admin users table
CREATE TABLE IF NOT EXISTS admin_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_salt BLOB NOT NULL,
    password_hash BLOB NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- Authentication sessions table
CREATE TABLE IF NOT EXISTS auth_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES admin_users(id),
    token_hash TEXT UNIQUE NOT NULL,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    expires_at TEXT NOT NULL,
    csrf_token TEXT NOT NULL
);

-- Routers added on the /mikrotik pages. The password is stored encrypted.
CREATE TABLE IF NOT EXISTS mikrotik_routers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    host TEXT NOT NULL,
    port INTEGER NOT NULL DEFAULT 443,
    use_tls INTEGER NOT NULL DEFAULT 1,
    verify_tls INTEGER NOT NULL DEFAULT 1,
    transport TEXT NOT NULL DEFAULT 'rest',
    username TEXT NOT NULL,
    password_ciphertext BLOB NOT NULL,
    timeout REAL NOT NULL DEFAULT 8.0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    last_test_at TEXT,
    last_test_ok INTEGER,
    last_test_error TEXT,
    identity TEXT,
    version TEXT,
    ca_bundle TEXT
);

-- Every change sent to a router from the /mikrotik pages.
CREATE TABLE IF NOT EXISTS mikrotik_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT DEFAULT CURRENT_TIMESTAMP,
    username TEXT NOT NULL,
    router_id INTEGER,
    router_name TEXT,
    method TEXT NOT NULL,
    path TEXT NOT NULL,
    summary TEXT,
    ok INTEGER NOT NULL,
    error TEXT
);

-- Persisted agent settings (selected Ollama model, sampling options).
CREATE TABLE IF NOT EXISTS agent_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
