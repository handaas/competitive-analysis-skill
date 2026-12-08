#!/usr/bin/env python3
"""Cross-MCP hidden equity/executive link & shared-buyer bidding clash probe for competitive-analysis-skill.

Probes target enterprise + peer competitors via:
  - enterprise-mcp-server (`enterprise_get_four_level_graph`, `enterprise_get_enterprise_main_person_info`)
  - bidding-mcp-server (`bid_bigdata_bidding_info`)
to uncover:
  1. Hidden equity / controller / executive links among apparent competitors (表面竞品实为关联方)
  2. Head-to-head shared buyer bidding clashes (招投标同买家正面交锋)
"""
from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import os
import threading
import time
import pathlib
import re
import sys
from collections import defaultdict
from typing import Any, Dict, List, Mapping, Optional, Sequence


_SERVER_MAP = {
    "enterprise": ("ENTERPRISE", "enterprise-mcp-server"),
    "bidding": ("BIDDING", "bidding-mcp-server"),
}


def _find_repo_root() -> Optional[pathlib.Path]:
    env_root = os.environ.get("HANDAAS_MCP_SERVER_ROOT")
    if env_root:
        p = pathlib.Path(env_root).expanduser()
        if p.exists():
            return p
    here = pathlib.Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / "handaas-mcp-server"
        if cand.is_dir():
            return cand
    return None


def _get_connection(domain: str) -> Optional[Dict[str, str]]:
    prefix, server_dir = _SERVER_MAP[domain]
    url = os.environ.get(f"{prefix}_MCP_URL", "").strip()
    tok = os.environ.get(f"{prefix}_MCP_TOKEN", "").strip()
    if url:
        return {"mode": "remote", "url": url, "token": tok}
    repo_root = _find_repo_root()
    if repo_root:
        spath = repo_root / server_dir / "server" / "mcp_server.py"
        if spath.is_file():
            return {"mode": "local", "server_path": str(spath)}
    return None


def _sys_exec() -> str:
    py = os.environ.get("HANDAAS_MCP_PYTHON", "").strip()
    if py:
        return py
    repo_root = _find_repo_root()
    if repo_root:
        venv_py = repo_root / "mcp_env" / "bin" / "python"
        if venv_py.is_file():
            return str(venv_py)
    return sys.executable or "python3"


def _plain(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return _plain(obj.model_dump())
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_plain(v) for v in obj]
    return obj


def _extract_result(res: Any) -> Any:
    raw = _plain(res)
    if isinstance(raw, dict):
        sc = raw.get("structuredContent")
        if sc is not None:
            return sc
        for blk in raw.get("content") or []:
            if isinstance(blk, dict) and isinstance(blk.get("text"), str):
                txt = blk["text"].strip()
                try:
                    return json.loads(txt)
                except Exception:
                    return {"text": txt}
    return raw


def _as_result(raw: Any) -> Any:
    if isinstance(raw, dict) and isinstance(raw.get("result"), (dict, list)):
        return raw["result"]
    return raw


def _is_err(res: Any) -> bool:
    return isinstance(res, dict) and "_error" in res


def _text(v: Any, limit: int = 0) -> str:
    if v in (None, "", [], {}):
        return ""
    s = " ".join(str(v).split())
    return s[:limit] if limit and len(s) > limit else s


def _norm(v: Any) -> str:
    s = _text(v).replace("（", "(").replace("）", ")")
    return re.sub(r"\s+", "", s).casefold()


def _first_list(raw: Any) -> List[Dict[str, Any]]:
    obj = _as_result(raw)
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, Mapping):
        for k in ("resultList", "items", "list", "rows", "records", "data"):
            v = obj.get(k)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)]
    return []


DEFAULT_PRODUCT_QPS = 5.0

_TOOL_PRODUCT_IDS: Dict[str, tuple[str, ...]] = {
    "bid_bigdata_bidding_info": ("66bf124bf134a4c21b4fc2fa",),
    "enterprise_get_enterprise_main_person_info": ("669fa60021b2cee211ad3ef2",),
    "enterprise_get_four_level_graph": ("66b0a51fce5e524754b85009",),
}


def _resolve_product_qps(default: float = DEFAULT_PRODUCT_QPS) -> float:
    raw = os.environ.get("HANDAAS_PRODUCT_QPS")
    if raw is None or not str(raw).strip():
        return default
    try:
        val = float(str(raw).strip())
    except ValueError:
        return default
    if val != val or val == float("inf") or val == float("-inf"):
        return default
    return val


def _product_keys_for_tool(tool: str) -> tuple[str, ...]:
    return _TOOL_PRODUCT_IDS.get(tool) or (tool,)


class _AsyncProductRateLimiter:
    """相同 product_id 的异步频率限制器（默认 5 QPS，不同商品互不阻塞）。"""

    def __init__(self, qps: Optional[float] = None) -> None:
        self._fixed_qps = qps
        self._lock = threading.Lock()
        self._next_allowed: Dict[str, float] = {}

    def _qps(self) -> float:
        return _resolve_product_qps() if self._fixed_qps is None else self._fixed_qps

    def _reserve_wait(self, product_ids: Sequence[str]) -> float:
        qps = self._qps()
        keys = tuple(dict.fromkeys(pid for pid in product_ids if pid))
        if qps <= 0 or not keys:
            return 0.0
        interval = 1.0 / qps
        with self._lock:
            now = time.monotonic()
            if len(self._next_allowed) > 1024:
                self._next_allowed = {k: v for k, v in self._next_allowed.items() if v > now}
            scheduled = max([now, *(self._next_allowed.get(k, now) for k in keys)])
            next_slot = scheduled + interval
            for k in keys:
                self._next_allowed[k] = next_slot
            return max(0.0, scheduled - now)

    async def acquire(self, *product_ids: str) -> float:
        wait = self._reserve_wait(product_ids)
        if wait > 0:
            await asyncio.sleep(wait)
        return wait

    def reset(self, product_id: Optional[str] = None) -> None:
        with self._lock:
            if product_id is None:
                self._next_allowed.clear()
            else:
                self._next_allowed.pop(product_id, None)


_PRODUCT_RATE_LIMITER = _AsyncProductRateLimiter()


class _SiblingClient:
    """Scoped cross-MCP client for enterprise + bidding servers."""

    def __init__(self, domains: Sequence[str]) -> None:
        self._domains = list(domains)
        self._sessions: Dict[str, Any] = {}
        self._domain_locks: Dict[str, asyncio.Lock] = {}
        self._tools: Dict[str, set[str]] = {}
        self._stack = contextlib.AsyncExitStack()

    async def __aenter__(self) -> "_SiblingClient":
        await self._stack.__aenter__()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        try:
            await self._stack.__aexit__(*exc)
        except BaseException:
            pass
        self._sessions.clear()

    async def ensure(self, domain: str) -> Optional[Any]:
        if domain in self._sessions:
            return self._sessions[domain]
        lock = self._domain_locks.setdefault(domain, asyncio.Lock())
        async with lock:
            return await self._ensure_locked(domain)

    async def _ensure_locked(self, domain: str) -> Optional[Any]:
        if domain in self._sessions:
            return self._sessions[domain]
        conn = _get_connection(domain)
        if not conn:
            return None
        try:
            from mcp import ClientSession, StdioServerParameters
            if conn["mode"] == "remote":
                import httpx
                from mcp.client.streamable_http import streamable_http_client

                headers: Dict[str, str] = {}
                tok = conn.get("token", "")
                if tok and "token=" not in conn["url"]:
                    headers["Authorization"] = f"Bearer {tok}"
                hc = await self._stack.enter_async_context(
                    httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(60, read=120), follow_redirects=True)
                )
                streams = await self._stack.enter_async_context(streamable_http_client(url=conn["url"], http_client=hc))
                r, w, *_ = streams
            else:
                from mcp.client.stdio import stdio_client

                spath = pathlib.Path(conn["server_path"])
                cwd = str(spath.resolve().parents[1])
                wrapper = str(pathlib.Path(__file__).resolve().parents[2] / "assets" / "mcp_server_wrapper.py")
                params = StdioServerParameters(command=_sys_exec(), args=[wrapper, str(spath)], env=None, cwd=cwd)
                streams = await self._stack.enter_async_context(stdio_client(params))
                r, w, *_ = streams
            session = await self._stack.enter_async_context(ClientSession(r, w))
            await session.initialize()
            tlist = _plain(await session.list_tools())
            self._tools[domain] = {str(t.get("name")) for t in (tlist.get("tools") or []) if isinstance(t, dict) and t.get("name")}
            self._sessions[domain] = session
            return session
        except Exception:
            return None

    async def call(self, domain: str, tool: str, args: Dict[str, Any], *, timeout: int = 45) -> Any:
        sess = await self.ensure(domain)
        if sess is None:
            return {"_error": f"{domain} MCP 不可用"}
        if self._tools.get(domain) and tool not in self._tools[domain]:
            return {"_error": f"{domain}:{tool} 未注册"}
        try:
            await _PRODUCT_RATE_LIMITER.acquire(*_product_keys_for_tool(tool))
            res = await asyncio.wait_for(sess.call_tool(tool, args), timeout=timeout)
            return _extract_result(res)
        except Exception as exc:
            return {"_error": f"[{domain}:{tool}] {exc}"}


def analyze_competitor_links_and_clashes(profiles: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
    """Pure analyzer: detect hidden equity/executive links & shared-buyer bidding clashes across profiles."""
    names = list(profiles.keys())
    hidden_links: List[Dict[str, Any]] = []
    seen_links: set[str] = set()

    for a, b in itertools.combinations(names, 2):
        pa, pb = profiles[a], profiles[b]
        na, nb = _norm(a), _norm(b)

        # 1. Direct equity link
        ha_map = {_norm(h["name"]): h for h in (pa.get("holders") or []) if _norm(h.get("name"))}
        hb_map = {_norm(h["name"]): h for h in (pb.get("holders") or []) if _norm(h.get("name"))}
        if nb in ha_map or na in hb_map:
            detail = f"{b} 出现在 {a} 股权穿透链路中" if nb in ha_map else f"{a} 出现在 {b} 股权穿透链路中"
            lk = f"direct|{a}|{b}"
            if lk not in seen_links:
                seen_links.add(lk)
                hidden_links.append({
                    "pair": f"{a} ↔ {b}",
                    "link_type": "直接/穿透持股关联",
                    "severity": "高警戒（表面竞品实为关联方）",
                    "evidence": detail,
                })

        # 2. Shared upstream shareholder / controller
        ca_set = {_norm(c): c for c in (pa.get("controllers") or []) if _norm(c)}
        cb_set = {_norm(c): c for c in (pb.get("controllers") or []) if _norm(c)}
        shared_ctrl = set(ca_set) & set(cb_set)
        if shared_ctrl:
            ctrl_names = "、".join(ca_set[k] for k in sorted(shared_ctrl)[:3])
            lk = f"ctrl|{a}|{b}"
            if lk not in seen_links:
                seen_links.add(lk)
                hidden_links.append({
                    "pair": f"{a} ↔ {b}",
                    "link_type": "共同实际控制人",
                    "severity": "高警戒（同一实控体系）",
                    "evidence": f"共同实控人：{ctrl_names}",
                })

        shared_holders = (set(ha_map) & set(hb_map)) - {na, nb, ""}
        shared_holders = {k for k in shared_holders if "其他" not in ha_map[k]["name"] and len(ha_map[k]["name"]) >= 2}
        if shared_holders:
            h_desc = "、".join(
                f"{ha_map[k]['name']}(第{ha_map[k].get('level', 1)}层/{ha_map[k].get('ratio', '-')} vs 第{hb_map[k].get('level', 1)}层/{hb_map[k].get('ratio', '-')})"
                for k in sorted(shared_holders)[:3]
            )
            lk = f"holder|{a}|{b}"
            if lk not in seen_links:
                seen_links.add(lk)
                hidden_links.append({
                    "pair": f"{a} ↔ {b}",
                    "link_type": "共同上层股东",
                    "severity": "中警戒（交叉股权背景）",
                    "evidence": f"共同股东：{h_desc}",
                })

        # 3. Shared key executives
        ea_map = {_norm(e["name"]): e for e in (pa.get("executives") or []) if len(_text(e.get("name"))) >= 2}
        eb_map = {_norm(e["name"]): e for e in (pb.get("executives") or []) if len(_text(e.get("name"))) >= 2}
        shared_exec = set(ea_map) & set(eb_map)
        if shared_exec:
            ex_desc = "、".join(
                f"{ea_map[k]['name']}({ea_map[k].get('position', '-')} / {eb_map[k].get('position', '-')})"
                for k in sorted(shared_exec)[:4]
            )
            lk = f"exec|{a}|{b}"
            if lk not in seen_links:
                seen_links.add(lk)
                hidden_links.append({
                    "pair": f"{a} ↔ {b}",
                    "link_type": "高管/主要人员交叉任职",
                    "severity": "高警戒（人脉/治理关联待核）",
                    "evidence": f"同名高管：{ex_desc}（须核验是否为同一自然人）",
                })

    # 4. Head-to-head shared buyer bidding clashes
    buyer_hits: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"buyer": "", "entities": defaultdict(list)})
    for ename, prof in profiles.items():
        for b in (prof.get("bids") or []):
            buyer = _text(b.get("buyer"))
            bk = _norm(buyer)
            if not bk or len(buyer) < 4:
                continue
            buyer_hits[bk]["buyer"] = buyer_hits[bk]["buyer"] or buyer
            buyer_hits[bk]["entities"][ename].append(b.get("title") or "-")

    clashes: List[Dict[str, Any]] = []
    for bk, info in buyer_hits.items():
        ents = info["entities"]
        if len(ents) >= 2:
            ent_parts = [f"{en}({len(titles)}次)" for en, titles in ents.items()]
            sample_titles = [t for titles in ents.values() for t in titles[:1] if t and t != "-"][:2]
            clashes.append({
                "buyer": info["buyer"],
                "competitor_count": len(ents),
                "participants": " vs ".join(ent_parts),
                "total_bids": sum(len(v) for v in ents.values()),
                "sample_projects": "；".join(sample_titles) or "-",
            })
    clashes.sort(key=lambda x: (-x["competitor_count"], -x["total_bids"], x["buyer"]))

    return {
        "probed_entities": len(names),
        "hidden_links": hidden_links,
        "bidding_clashes": clashes[:20],
    }


async def _probe_async(entity_names: Sequence[str]) -> Dict[str, Any]:
    errors: List[str] = []
    profiles: Dict[str, Dict[str, Any]] = {}

    async with _SiblingClient(["enterprise", "bidding"]) as cli:
        async def _one(name: str) -> tuple[str, Dict[str, Any]]:
            g4_res, mp_res, bid_res = await asyncio.gather(
                cli.call("enterprise", "enterprise_get_four_level_graph", {"matchKeyword": name, "keywordType": "name"}),
                cli.call("enterprise", "enterprise_get_enterprise_main_person_info", {"keyword": name}),
                cli.call("bidding", "bid_bigdata_bidding_info", {"matchKeyword": name, "keywordType": "name", "pageIndex": 1, "pageSize": 20}),
            )
            for lbl, r in (("四级股权图谱", g4_res), ("主要人员", mp_res), ("招投标明细", bid_res)):
                if _is_err(r):
                    errors.append(f"{lbl}失败({name}): {r.get('_error')}")

            g4 = _as_result(g4_res) if not _is_err(g4_res) else {}
            holders: List[Dict[str, Any]] = []
            controllers: List[str] = []
            if isinstance(g4, Mapping):
                for h in (g4.get("calHolderList") or g4.get("holders") or []):
                    if isinstance(h, Mapping) and _text(h.get("name")):
                        holders.append({
                            "name": _text(h.get("name")),
                            "level": h.get("level") or 1,
                            "ratio": _text(h.get("ratio") or h.get("fundedRatio")) or "-",
                        })
                for ck in ("actualController", "controller", "controllerName"):
                    cv = g4.get(ck)
                    if isinstance(cv, str) and _text(cv):
                        controllers.append(_text(cv))
                    elif isinstance(cv, list):
                        for x in cv:
                            nm = _text(x.get("name") if isinstance(x, Mapping) else x)
                            if nm:
                                controllers.append(nm)

            executives: List[Dict[str, str]] = []
            for p in (_first_list(mp_res) if not _is_err(mp_res) else []):
                nm = _text(p.get("name") or p.get("personName") or p.get("姓名"))
                if nm:
                    executives.append({"name": nm, "position": _text(p.get("position") or p.get("job") or p.get("职务")) or "-"})

            bids: List[Dict[str, str]] = []
            for b in (_first_list(bid_res) if not _is_err(bid_res) else []):
                buyers: List[str] = []
                plist = b.get("biddingPurchasingInfoList")
                if isinstance(plist, list):
                    for bp in plist:
                        bn = _text(bp.get("name") if isinstance(bp, Mapping) else bp)
                        if bn:
                            buyers.append(bn)
                if not buyers:
                    bn = _text(b.get("purchaser") or b.get("buyerName") or b.get("biddingUnit"))
                    if bn:
                        buyers.append(bn)
                ttl = _text(b.get("title") or b.get("projectName"), limit=50) or "-"
                for buyer in buyers:
                    bids.append({"buyer": buyer, "title": ttl})

            return name, {"holders": holders, "controllers": controllers, "executives": executives, "bids": bids}

        results = await asyncio.gather(*[_one(en) for en in entity_names])
        for en, prof in results:
            profiles[en] = prof

    analyzed = analyze_competitor_links_and_clashes(profiles)
    analyzed["errors"] = errors[:8]
    return analyzed


def probe_competitor_links_and_clashes(entity_names: Sequence[str], *, max_entities: int = 10) -> Dict[str, Any]:
    """Synchronously cross-probe target + peer competitors for hidden equity/exec links & bidding clashes."""
    uniq = [n.strip() for n in entity_names if str(n or "").strip()][:max_entities]
    if len(uniq) < 2:
        return {"probed_entities": len(uniq), "hidden_links": [], "bidding_clashes": [], "errors": []}
    try:
        return asyncio.run(_probe_async(uniq))
    except Exception as exc:
        return {
            "probed_entities": 0,
            "hidden_links": [],
            "bidding_clashes": [],
            "errors": [f"跨MCP竞品关联与招采交锋探测异常: {exc}"],
        }
