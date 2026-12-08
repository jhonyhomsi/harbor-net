from typing import Any, Optional, List

from pydantic import BaseModel


class Site(BaseModel):
    id: int
    name: str
    kind: Optional[str] = None
    vpn_status: Optional[str] = None
    note: Optional[str] = None


class Vlan(BaseModel):
    id: int
    vlan_id: Optional[int] = None
    name: str
    cidr: Optional[str] = None
    client_count: Optional[int] = None
    note: Optional[str] = None


class Device(BaseModel):
    id: int
    name: str
    group_name: str
    label: Optional[str] = None
    status: str
    ip: Optional[str] = None
    vlan_id: Optional[int] = None
    detail: Optional[str] = None
    uplink_device: Optional[str] = None
    uplink_port: Optional[int] = None
    poe: Optional[int] = None
    last_reply: Optional[str] = None
    down_since: Optional[str] = None
    site_id: Optional[int] = None
    model: Optional[str] = None
    role: Optional[str] = None
    scheduled_off: Optional[int] = 0
    source: Optional[str] = None
    probe_error: Optional[str] = None
    polled_at: Optional[str] = None


class Port(BaseModel):
    id: int
    device_name: str
    port_number: int
    link_status: Optional[str] = None
    poe_watts: Optional[float] = None
    last_up: Optional[str] = None
    connected_device: Optional[str] = None


class DeviceDetail(Device):
    ports: List[Port] = []


class ActivityItem(BaseModel):
    id: int
    happened_at: str
    summary: str
    changed: Optional[int] = None
    kind: Optional[str] = None


class ToolResult(BaseModel):
    id: int
    message_id: Optional[int] = None
    tool_name: str
    ran_at: str
    payload: Any = None


class Message(BaseModel):
    id: int
    author: str
    body: str
    title: Optional[str] = None
    created_at: str
    tool_results: List[ToolResult] = []


class OverviewGroup(BaseModel):
    key: str
    label: str
    total: int
    up: int
    degraded: int
    down: int
    summary: str


class Overview(BaseModel):
    polled_at: str
    source: str = "off"
    device_count: int = 0
    down_count: int
    degraded_count: int
    scheduled_off_count: int = 0
    waiting_approvals: int
    active_vouchers: int
    groups: List[OverviewGroup]
