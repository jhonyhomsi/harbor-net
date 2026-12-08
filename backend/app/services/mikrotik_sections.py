"""The RouterOS menus offered on the /mikrotik pages.

Each entry maps to one RouterOS REST path. "layer" is the OSI layer the menu
mostly belongs to; "osi" marks the menus read for the layer overview.
"""

LAYERS = [
    {"layer": 1, "name": "Physical", "note": "Ports, radios and link state."},
    {"layer": 2, "name": "Data link", "note": "Bridging, VLANs and MAC addresses."},
    {"layer": 3, "name": "Network", "note": "IP addresses, routing and tunnels."},
    {"layer": 4, "name": "Transport", "note": "Firewall rules and tracked TCP/UDP connections."},
    {"layer": 5, "name": "Session",
     "note": "RouterOS has no session-layer menu of its own. Signed-in PPP and hotspot sessions are shown here."},
    {"layer": 6, "name": "Presentation",
     "note": "RouterOS has no presentation-layer menu of its own. Certificates used for encryption are shown here."},
    {"layer": 7, "name": "Application", "note": "Services the router itself runs: DHCP, DNS and management services."},
]

OSI_PATHS = {
    "interface", "interface/ethernet", "interface/bridge", "interface/bridge/port", "interface/bridge/vlan",
    "interface/vlan", "ip/arp", "ip/address", "ip/route", "ip/firewall/filter", "ip/firewall/nat",
    "ip/firewall/connection", "ppp/active", "ip/hotspot/active", "certificate", "ip/service", "ip/dns",
    "ip/dhcp-server", "ip/dhcp-server/lease",
}

READ = {"add": False, "edit": False, "remove": False, "toggle": False}
SINGLE = {"add": False, "remove": False, "toggle": False, "single": True}
FIXED = {"add": False, "remove": False}


def _s(title, group, path, layer, columns, add=True, edit=True, remove=True, toggle=True, single=False):
    return {
        "key": path.replace("/", "-"), "title": title, "group": group, "path": path, "layer": layer,
        "columns": columns.split(), "add": add, "edit": edit, "remove": remove, "toggle": toggle,
        "single": single, "osi": path in OSI_PATHS,
    }


SECTIONS = [
    _s("Resources", "System", "system/resource", 7,
       "board-name version uptime cpu-load free-memory total-memory free-hdd-space", **READ, single=True),
    _s("Identity", "System", "system/identity", 7, "name", **SINGLE),
    _s("Clock", "System", "system/clock", 7, "date time time-zone-name", **SINGLE),
    _s("Packages", "System", "system/package", 7, "name version disabled", **READ),
    _s("Users", "System", "user", 7, "name group address last-logged-in disabled"),
    _s("Services", "System", "ip/service", 7, "name port address certificate disabled", **FIXED),
    _s("Certificates", "System", "certificate", 6, "name common-name expires-after trusted fingerprint", **READ),
    _s("Scheduler", "System", "system/scheduler", 7, "name start-time interval on-event disabled"),
    _s("Scripts", "System", "system/script", 7, "name last-started run-count", toggle=False),
    _s("Log", "System", "log", 7, "time topics message", **READ),
    _s("Interfaces", "Interfaces", "interface", 1, "name type running disabled mtu mac-address comment", **FIXED),
    _s("Ethernet", "Interfaces", "interface/ethernet", 1,
       "name running rate full-duplex auto-negotiation mac-address disabled", **FIXED),
    _s("Wireless", "Interfaces", "interface/wireless", 1, "name ssid mode band frequency running disabled", **FIXED),
    _s("WiFi", "Interfaces", "interface/wifi", 1, "name configuration.ssid channel.frequency running disabled", **FIXED),
    _s("Wireless clients", "Interfaces", "interface/wireless/registration-table", 2,
       "interface mac-address signal-strength tx-rate rx-rate uptime", **READ),
    _s("Interface list members", "Interfaces", "interface/list/member", 2, "list interface disabled"),
    _s("Bridges", "Bridging", "interface/bridge", 2, "name vlan-filtering protocol-mode mac-address running disabled"),
    _s("Bridge ports", "Bridging", "interface/bridge/port", 2, "interface bridge pvid frame-types disabled"),
    _s("Bridge VLANs", "Bridging", "interface/bridge/vlan", 2, "bridge vlan-ids tagged untagged disabled"),
    _s("Bridge hosts", "Bridging", "interface/bridge/host", 2, "mac-address on-interface bridge vid dynamic", **READ),
    _s("VLAN interfaces", "Bridging", "interface/vlan", 2, "name vlan-id interface mtu disabled"),
    _s("Addresses", "IP", "ip/address", 3, "address network interface disabled dynamic comment"),
    _s("Routes", "IP", "ip/route", 3, "dst-address gateway distance active dynamic disabled comment"),
    _s("ARP", "IP", "ip/arp", 2, "address mac-address interface dynamic complete"),
    _s("Neighbors", "IP", "ip/neighbor", 2, "identity address mac-address interface platform version", **READ),
    _s("Pools", "IP", "ip/pool", 3, "name ranges next-pool", toggle=False),
    _s("DHCP servers", "DHCP", "ip/dhcp-server", 7, "name interface address-pool lease-time disabled"),
    _s("DHCP networks", "DHCP", "ip/dhcp-server/network", 7, "address gateway dns-server domain", toggle=False),
    _s("DHCP leases", "DHCP", "ip/dhcp-server/lease", 7, "address mac-address host-name server status dynamic disabled"),
    _s("DHCP client", "DHCP", "ip/dhcp-client", 7, "interface status address gateway disabled"),
    _s("DNS settings", "DNS", "ip/dns", 7, "servers dynamic-servers allow-remote-requests cache-used", **SINGLE),
    _s("DNS static", "DNS", "ip/dns/static", 7, "name address type ttl disabled"),
    _s("Filter rules", "Firewall", "ip/firewall/filter", 4,
       "chain action protocol src-address dst-address dst-port in-interface bytes disabled comment"),
    _s("NAT", "Firewall", "ip/firewall/nat", 4,
       "chain action protocol src-address dst-address dst-port to-addresses to-ports out-interface disabled comment"),
    _s("Mangle", "Firewall", "ip/firewall/mangle", 4,
       "chain action protocol src-address dst-address new-packet-mark new-routing-mark disabled comment"),
    _s("Address lists", "Firewall", "ip/firewall/address-list", 3, "list address timeout dynamic disabled comment"),
    _s("Connections", "Firewall", "ip/firewall/connection", 4,
       "protocol src-address dst-address tcp-state timeout orig-bytes repl-bytes", **READ),
    _s("Simple queues", "Queues", "queue/simple", 3, "name target max-limit rate bytes disabled"),
    _s("Queue tree", "Queues", "queue/tree", 3, "name parent packet-mark max-limit rate disabled"),
    _s("WireGuard", "VPN", "interface/wireguard", 3, "name listen-port public-key running disabled"),
    _s("WireGuard peers", "VPN", "interface/wireguard/peers", 3,
       "interface public-key allowed-address endpoint-address last-handshake disabled"),
    _s("PPP secrets", "VPN", "ppp/secret", 5, "name service profile remote-address disabled"),
    _s("PPP active", "VPN", "ppp/active", 5, "name service address uptime caller-id", **READ),
    _s("Hotspot users", "Hotspot", "ip/hotspot/user", 7, "name profile limit-uptime uptime disabled"),
    _s("Hotspot active", "Hotspot", "ip/hotspot/active", 5, "user address mac-address uptime", **READ),
]

BY_KEY = {section["key"]: section for section in SECTIONS}
