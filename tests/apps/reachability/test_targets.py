from typing import Any

from src.apps.reachability.domain.targets import (
    IpTarget,
    build_targets,
    node_sni,
    select_hosts,
    select_nodes,
)


def _host(remark: str, address: str, tags: list[str] | None, **kw: Any) -> dict[str, Any]:
    host: dict[str, Any] = {
        "remark": remark,
        "address": address,
        "port": 443,
        "sni": None,
        "tags": tags,
        "isDisabled": False,
        "nodes": [],
    }
    host.update(kw)
    return host


def test_select_hosts_filters_by_tags_and_disabled() -> None:
    hosts = [
        _host("cdn", "a.com", ["CDN"]),
        _host("none", "b.com", None),
        _host("off", "c.com", ["SELF"], isDisabled=True),
        _host("gem", "d.com", ["SELF", "GEMINI"]),
    ]
    selected = select_hosts(hosts, {"SELF", "GEMINI"})
    assert [h["remark"] for h in selected] == ["gem"]


def test_same_ip_two_tiles_one_target() -> None:
    hosts = [
        _host("🇳🇱 Нидерланды", "nl3.samovargate.com", ["SELF"], nodes=["u1"]),
        _host("SMART · NL-3", "nl3.samovargate.com", ["SMART_MAIN"], nodes=["u1"]),
    ]
    nodes = [{"uuid": "u1", "name": "NL-3"}]
    targets = build_targets(hosts, nodes, {"nl3.samovargate.com": ["2.27.201.110"]})
    assert targets == [
        IpTarget(
            ip="2.27.201.110",
            port=443,
            sni="nl3.samovargate.com",
            tiles=(
                "🇳🇱 Нидерланды (nl3.samovargate.com)",
                "SMART · NL-3 (nl3.samovargate.com)",
            ),
            node_names=("NL-3",),
            hosters=(),
        )
    ]


def test_ip_literal_has_no_sni() -> None:
    targets = build_targets(
        [_host("x", "188.72.111.36", ["SELF"])], [], {"188.72.111.36": ["188.72.111.36"]}
    )
    assert targets[0].sni is None


def test_explicit_sni_wins() -> None:
    targets = build_targets(
        [_host("x", "a.com", ["SELF"], sni="x.com")], [], {"a.com": ["1.2.3.4"]}
    )
    assert targets[0].sni == "x.com"


def test_unresolved_address_skipped() -> None:
    assert build_targets([_host("x", "a.com", ["SELF"])], [], {}) == []


def test_hosters_from_node_provider() -> None:
    hosts = [
        _host("a", "x.com", ["SELF"], nodes=["u1", "u2", "u3"]),
    ]
    nodes = [
        {
            "uuid": "u1",
            "name": "N1",
            "provider": {"name": "play2go", "loginUrl": "https://play2go.cloud/me"},
        },
        {
            "uuid": "u2",
            "name": "N2",
            "provider": {"name": "play2go", "loginUrl": "https://play2go.cloud/me"},
        },
        {"uuid": "u3", "name": "N3", "provider": {"name": "4vps.su", "loginUrl": None}},
    ]
    target = build_targets(hosts, nodes, {"x.com": ["1.2.3.4"]})[0]
    assert target.hosters == (("4vps.su", None), ("play2go", "https://play2go.cloud/me"))


def test_no_provider_no_hosters() -> None:
    nodes = [{"uuid": "u1", "name": "N1", "provider": None}]
    target = build_targets(
        [_host("a", "x.com", ["SELF"], nodes=["u1"])], nodes, {"x.com": ["1.2.3.4"]}
    )[0]
    assert target.hosters == ()


def _node(
    name: str,
    address: str,
    *,
    uuid: str | None = None,
    disabled: bool = False,
    sni: str | None = None,
    provider: tuple[str, str | None] | None = None,
) -> dict[str, Any]:
    reality: dict[str, Any] = {"serverNames": [sni]} if sni else {}
    return {
        "uuid": uuid or f"uuid-{name}",
        "name": name,
        "address": address,
        "isDisabled": disabled,
        "provider": {"name": provider[0], "loginUrl": provider[1]} if provider else None,
        "configProfile": {
            "activeInbounds": [
                {
                    "security": "reality",
                    "rawInbound": {"streamSettings": {"realitySettings": reality}},
                }
            ]
        },
    }


def test_select_nodes_skips_disabled_and_ignored() -> None:
    nodes = [_node("A", "1.1.1.1"), _node("B", "2.2.2.2", disabled=True), _node("C", "3.3.3.3")]
    assert [n["name"] for n in select_nodes(nodes, {"C"})] == ["A"]


def test_node_sni_from_first_reality_inbound() -> None:
    node = _node("A", "1.1.1.1")
    node["configProfile"]["activeInbounds"] = [
        {"security": "none", "rawInbound": {"streamSettings": {}}},
        {
            "security": "reality",
            "rawInbound": {
                "streamSettings": {"realitySettings": {"serverNames": ["x.com", "y.com"]}}
            },
        },
    ]
    assert node_sni(node) == "x.com"


def test_node_sni_without_config_profile() -> None:
    node = _node("A", "1.1.1.1")
    node["configProfile"] = None
    assert node_sni(node) is None
    del node["configProfile"]
    assert node_sni(node) is None


def test_node_only_target() -> None:
    pl2 = _node(
        "PL-2",
        "13.143.143.74",
        sni="sumac.nodchecks.com",
        provider=("Hostoff", "https://panel.hostoff.net/"),
    )
    targets = build_targets([], [pl2], {"13.143.143.74": ["13.143.143.74"]}, [pl2])
    assert targets == [
        IpTarget(
            ip="13.143.143.74",
            port=443,
            sni="sumac.nodchecks.com",
            tiles=(),
            node_names=("PL-2",),
            hosters=(("Hostoff", "https://panel.hostoff.net/"),),
        )
    ]


def test_node_merges_into_tile_ip() -> None:
    se1 = _node("SE-1", "31.77.18.72", sni="other.com")
    hosts = [_host("🇸🇪 Швеция", "se1.samovargate.com", ["SELF"], port=8443)]
    resolved = {"se1.samovargate.com": ["31.77.18.72"], "31.77.18.72": ["31.77.18.72"]}
    targets = build_targets(hosts, [se1], resolved, [se1])
    assert len(targets) == 1
    assert targets[0].port == 8443
    assert targets[0].sni == "se1.samovargate.com"
    assert targets[0].tiles == ("🇸🇪 Швеция (se1.samovargate.com)",)
    assert targets[0].node_names == ("SE-1",)


def test_ignored_node_on_tile_ip_still_named() -> None:
    se1 = _node("SE-1", "31.77.18.72", uuid="se1")
    hosts = [_host("🇸🇪 Швеция", "se1.samovargate.com", ["SELF"], nodes=["se1"])]
    targets = build_targets(hosts, [se1], {"se1.samovargate.com": ["31.77.18.72"]}, [])
    assert [t.ip for t in targets] == ["31.77.18.72"]
    assert targets[0].node_names == ("SE-1",)


def test_unresolved_node_skipped() -> None:
    node = _node("X", "dead.example")
    assert build_targets([], [node], {}, [node]) == []


def test_ipv6_node_skipped() -> None:
    node = _node("X", "2a01:e5c0::2")
    assert build_targets([], [node], {"2a01:e5c0::2": ["2a01:e5c0::2"]}, [node]) == []


def test_private_node_ip_skipped() -> None:
    # probe.py on a point rejects the whole payload if any IP is not global.
    node = _node("X", "172.17.0.1")
    assert build_targets([], [node], {"172.17.0.1": ["172.17.0.1"]}, [node]) == []
