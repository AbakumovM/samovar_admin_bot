import asyncio
import ipaddress
import socket
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class IpTarget:
    ip: str
    port: int
    sni: str | None
    tiles: tuple[str, ...]  # "remark (address)"
    node_names: tuple[str, ...]
    hosters: tuple[tuple[str, str | None], ...] = ()  # (name, cabinet URL) from node.provider


def _is_ip_literal(address: str) -> bool:
    try:
        ipaddress.ip_address(address)
    except ValueError:
        return False
    return True


def select_hosts(hosts: list[dict[str, Any]], tags: set[str]) -> list[dict[str, Any]]:
    return [h for h in hosts if not h.get("isDisabled") and tags & set(h.get("tags") or [])]


def select_nodes(nodes: list[dict[str, Any]], ignored: set[str]) -> list[dict[str, Any]]:
    return [n for n in nodes if not n.get("isDisabled") and str(n["name"]) not in ignored]


def node_sni(node: dict[str, Any]) -> str | None:
    """First Reality serverName of the node's first Reality inbound."""
    inbounds = (node.get("configProfile") or {}).get("activeInbounds") or []
    for inbound in inbounds:
        if inbound.get("security") != "reality":
            continue
        stream = (inbound.get("rawInbound") or {}).get("streamSettings") or {}
        names = (stream.get("realitySettings") or {}).get("serverNames") or []
        return str(names[0]) if names else None
    return None


def _is_probeable(ip: str) -> bool:
    # IPv4 only, and global: probe.py on a point rejects the whole payload otherwise.
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return address.version == 4 and address.is_global


# Nodes are probed on 443: inbound ports (10443, 8443…) often sit behind an SNI router or nginx.
_NODE_PORT = 443


def build_targets(
    hosts: list[dict[str, Any]],
    nodes: list[dict[str, Any]],
    resolved: dict[str, list[str]],
    node_targets: Sequence[dict[str, Any]] = (),
) -> list[IpTarget]:
    """Group tiles and node addresses by IP: one target per IP, listing every tile and node.

    A tile's port/SNI wins over a node's on a shared IP.
    """
    node_names = {str(n["uuid"]): str(n["name"]) for n in nodes}
    node_hosters: dict[str, tuple[str, str | None]] = {}
    for n in nodes:
        provider = n.get("provider") or {}
        if provider.get("name"):
            node_hosters[str(n["uuid"])] = (str(provider["name"]), provider.get("loginUrl") or None)
    by_ip: dict[str, dict[str, Any]] = {}
    for host in hosts:
        address = str(host["address"])
        for ip in resolved.get(address, []):
            entry = by_ip.setdefault(
                ip,
                {
                    "port": int(host["port"]),
                    "sni": host.get("sni") or (None if _is_ip_literal(address) else address),
                    "tiles": [],
                    "nodes": set(),
                    "hosters": set(),
                },
            )
            tile = f"{host['remark']} ({address})"
            if tile not in entry["tiles"]:
                entry["tiles"].append(tile)
            for node_uuid in host.get("nodes") or []:
                if str(node_uuid) in node_names:
                    entry["nodes"].add(node_names[str(node_uuid)])
                if str(node_uuid) in node_hosters:
                    entry["hosters"].add(node_hosters[str(node_uuid)])
    for node in node_targets:
        for ip in resolved.get(str(node["address"]), []):
            if not _is_probeable(ip):
                continue
            entry = by_ip.setdefault(
                ip,
                {
                    "port": _NODE_PORT,
                    "sni": node_sni(node),
                    "tiles": [],
                    "nodes": set(),
                    "hosters": set(),
                },
            )
            entry["nodes"].add(str(node["name"]))
            if str(node["uuid"]) in node_hosters:
                entry["hosters"].add(node_hosters[str(node["uuid"])])
    return [
        IpTarget(
            ip=ip,
            port=entry["port"],
            sni=entry["sni"],
            tiles=tuple(entry["tiles"]),
            node_names=tuple(sorted(entry["nodes"])),
            hosters=tuple(sorted(entry["hosters"], key=lambda h: h[0])),
        )
        for ip, entry in by_ip.items()
    ]


async def resolve_addresses(addresses: set[str]) -> dict[str, list[str]]:
    loop = asyncio.get_running_loop()

    async def resolve(address: str) -> tuple[str, list[str]]:
        if _is_ip_literal(address):
            return address, [address]
        try:
            infos = await loop.getaddrinfo(address, None, family=socket.AF_INET)
        except OSError:
            return address, []
        return address, sorted({str(info[4][0]) for info in infos})

    pairs = await asyncio.gather(*(resolve(a) for a in addresses))
    return {address: ips for address, ips in pairs if ips}
