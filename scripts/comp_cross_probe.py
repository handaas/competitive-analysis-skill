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

from common import format_source_ratio
from multi_mcp_client import _make_sse_safe_http_client

from mcp_server_wrapper import local_stdio_env

_AGENCY_RE = re.compile(
    r"(?:招标代理|招标有限|招标咨询|招标公司|项目管理|工程咨询|造价咨询|工程代理|咨询有限|咨询服务"
    r"|招采中心|交易中心|政府采购中心|公共资源交易|拍卖有限|采购代理|招标服务中心|国际招标|机电设备招标)"
)


def is_agency_name(name: str) -> bool:
    s = str(name or "").strip()
    if not s or len(s) < 4:
        return True
    return bool(_AGENCY_RE.search(s))


def _short_label(name: str) -> str:
    s = str(name or "").strip()
    if len(s) <= 8:
        return s
    s2 = re.sub(r"^(?:深圳|上海|北京|杭州|浙江|广州|江苏|合肥|成都|武汉|惠州|福建|中国)", "", s)
    for suf in (
        "生物医疗电子股份有限公司", "新能源科技股份有限公司", "医疗科技股份有限公司",
        "数字技术股份有限公司", "技术股份有限公司", "科技股份有限公司",
        "股份有限公司", "集团有限公司", "有限责任公司", "有限公司",
    ):
        if s2.endswith(suf) and len(s2) - len(suf) >= 2:
            return s2[: -len(suf)]
    for suf in ("股份有限公司", "集团有限公司", "有限责任公司", "有限公司"):
        if s.endswith(suf) and len(s) - len(suf) >= 2:
            return s[: -len(suf)]
    return s[:10]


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
                    _make_sse_safe_http_client(httpx, headers=headers, timeout=httpx.Timeout(60, read=120), follow_redirects=True)
                )
                streams = await self._stack.enter_async_context(streamable_http_client(url=conn["url"], http_client=hc))
                r, w, *_ = streams
            else:
                from mcp.client.stdio import stdio_client

                spath = pathlib.Path(conn["server_path"])
                cwd = str(spath.resolve().parents[1])
                wrapper = str(pathlib.Path(__file__).resolve().parent / "mcp_server_wrapper.py")
                params = StdioServerParameters(command=_sys_exec(), args=[wrapper, str(spath)], env=local_stdio_env(), cwd=cwd)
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

    # 4. Head-to-head shared terminal buyer bidding overlap + exclusive strongholds + bidding funnel
    buyer_hits: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"buyer": "", "region": "", "entities": defaultdict(list), "dates": [], "subjects": []}
    )
    bid_funnel: List[Dict[str, Any]] = []
    agencies_filtered_total = 0

    for ename, prof in profiles.items():
        enorm = _norm(ename)
        raw_bids = list(prof.get("bids") or [])
        wins = 0
        cands = 0
        tenders = 0
        agencies_filtered = 0
        ent_unique_buyers: set[str] = set()
        for b in raw_bids:
            role = _text(b.get("role"))
            itype = _text(b.get("infoType") or b.get("info_type"))
            is_tender = role == "招标"
            if is_tender:
                tenders += 1
            elif "中标" in role or ("中标" in itype and "候选" not in role):
                wins += 1
            elif "候选" in role:
                cands += 1

            # Extract buyer(s) only for non-buyer-side records (vendor wins / bids)
            if is_tender:
                continue
            buyer = _text(b.get("buyer"))
            if not buyer:
                continue
            bk = _norm(buyer)
            if not bk or bk == enorm:
                continue
            if is_agency_name(buyer):
                agencies_filtered += 1
                continue
            ent_unique_buyers.add(bk)
            slot = buyer_hits[bk]
            slot["buyer"] = slot["buyer"] or buyer
            reg = _text(b.get("region"))
            if reg and not slot["region"]:
                slot["region"] = reg
            pdate = _text(b.get("date"))[:10]
            if pdate:
                slot["dates"].append(pdate)
            subj = _text(b.get("subject"))
            if subj and subj not in slot["subjects"] and len(slot["subjects"]) < 5:
                slot["subjects"].append(subj)
            slot["entities"][ename].append({
                "title": _text(b.get("title"), limit=55) or "-",
                "date": pdate,
                "role": role or ("中标" if "中标" in itype else "参标"),
                "amount": b.get("amount"),
                "subject": subj,
            })

        agencies_filtered_total += agencies_filtered
        vendor_total = wins + cands
        if vendor_total > 0:
            rate_str = "0%" if wins == 0 else f"约 {wins / vendor_total * 100:.1f}%"
        else:
            rate_str = "-"
        bid_funnel.append({
            "entity": ename,
            "sample_count": int(prof.get("raw_bid_count") if prof.get("raw_bid_count") is not None else len(raw_bids)),
            "vendor_wins": wins,
            "vendor_candidates": cands,
            "buyer_tenders": tenders,
            "sample_win_rate_display": rate_str,
            "unique_terminal_buyers": len(ent_unique_buyers),
            "agencies_filtered": agencies_filtered,
        })

    clashes: List[Dict[str, Any]] = []
    exclusive_by_entity: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for bk, info in buyer_hits.items():
        ents = info["entities"]
        latest = max(info["dates"]) if info["dates"] else "-"
        subj_str = "、".join(info["subjects"][:3]) or "-"
        if len(ents) >= 2:
            breakdown = {en: len(recs) for en, recs in ents.items()}
            ent_parts = [f"{_short_label(en)}({len(recs)}次)" for en, recs in ents.items()]
            sample_titles = [
                r["title"] for recs in ents.values() for r in recs[:1] if r.get("title") and r["title"] != "-"
            ][:2]
            clashes.append({
                "buyer": info["buyer"],
                "region": info["region"] or "-",
                "competitor_count": len(ents),
                "breakdown": breakdown,
                "participants": " vs ".join(ent_parts),
                "total_bids": sum(len(v) for v in ents.values()),
                "latest_date": latest,
                "subjects": subj_str,
                "sample_projects": "；".join(sample_titles) or "-",
            })
        elif len(ents) == 1:
            en, recs = next(iter(ents.items()))
            win_c = sum(1 for r in recs if "中标" in str(r.get("role") or ""))
            amt_vals = [float(r["amount"]) for r in recs if isinstance(r.get("amount"), (int, float)) and float(r["amount"]) > 0]
            amt_sum = round(sum(amt_vals), 2) if amt_vals else None
            exclusive_by_entity[en].append({
                "entity": en,
                "buyer": info["buyer"],
                "region": info["region"] or "-",
                "bid_count": len(recs),
                "win_count": win_c,
                "total_amount_wan": amt_sum,
                "latest_date": latest,
                "subjects": subj_str,
            })

    clashes.sort(key=lambda x: (-x["competitor_count"], -x["total_bids"], x["buyer"]))
    exclusive_strongholds: List[Dict[str, Any]] = []
    for ename in names:
        items = sorted(
            exclusive_by_entity.get(ename) or [],
            key=lambda x: (-x["bid_count"], -(x["total_amount_wan"] or 0.0), x["latest_date"] or "", x["buyer"]),
        )
        exclusive_strongholds.extend(items[:5])

    return {
        "probed_entities": len(names),
        "hidden_links": hidden_links,
        "bidding_clashes": clashes[:25],
        "bidding_overlap": {
            "overlapping_buyers": clashes[:25],
            "overlapping_count": len(clashes),
            "exclusive_strongholds": exclusive_strongholds,
            "bid_funnel": bid_funnel,
            "agencies_filtered_total": agencies_filtered_total,
        },
    }


def _extract_bid_rows_for_probe(raw_rows: Sequence[Mapping[str, Any]]) -> tuple[List[Dict[str, Any]], int]:
    """Normalize raw bid_bigdata_bidding_info records into buyer-attributed entries for overlap analysis."""
    bids: List[Dict[str, Any]] = []
    raw_count = 0
    for b in raw_rows or []:
        if not isinstance(b, Mapping) or b.get("text") == "查询数据为空":
            continue
        raw_count += 1
        role = _text(b.get("role"))
        itype = _text(b.get("infoType"))
        pdate = _text(b.get("publishDate") or b.get("biddingPublishTime"))[:10]
        reg_obj = b.get("projectRegion")
        if isinstance(reg_obj, Mapping):
            prov = str(reg_obj.get("province") or "").strip()
            city = str(reg_obj.get("city") or "").strip()
            if prov and city and (city.startswith(prov) or prov.startswith(city)):
                reg = city if len(city) >= len(prov) else prov
            else:
                reg = f"{prov}{city}".strip()
        else:
            reg = _text(reg_obj)
        matters = b.get("subjectMatterList")
        if isinstance(matters, list):
            subj = "、".join(_text(x) for x in matters[:2] if _text(x))
        else:
            subj = _text(matters)
        amt = b.get("projectAmount")
        try:
            amt_num = float(amt) if amt not in (None, "", "-") else None
        except (TypeError, ValueError):
            amt_num = None
        ttl = _text(b.get("title") or b.get("projectName"), limit=55) or "-"

        buyers: List[str] = []
        for lk in ("purchasingBidderList", "biddingPurchasingInfoList"):
            plist = b.get(lk)
            if isinstance(plist, list):
                for bp in plist:
                    bn = _text(bp.get("name") if isinstance(bp, Mapping) else bp)
                    if bn and bn not in buyers:
                        buyers.append(bn)
        if not buyers:
            for fk in ("purchasingUnit", "buyerName", "purchaser", "biddingUnit"):
                bn = _text(b.get(fk))
                if bn:
                    buyers.append(bn)
                    break

        if buyers:
            for buyer in buyers:
                bids.append({
                    "buyer": buyer, "title": ttl, "role": role, "infoType": itype,
                    "date": pdate, "region": reg, "subject": subj, "amount": amt_num,
                })
        else:
            bids.append({
                "buyer": "", "title": ttl, "role": role, "infoType": itype,
                "date": pdate, "region": reg, "subject": subj, "amount": amt_num,
            })
    return bids, raw_count


async def _probe_async(
    entity_names: Sequence[str],
    precollected_bids: Optional[Mapping[str, Sequence[Mapping[str, Any]]]] = None,
) -> Dict[str, Any]:
    errors: List[str] = []
    profiles: Dict[str, Dict[str, Any]] = {}
    pre_map = precollected_bids or {}
    need_bidding = any(not pre_map.get(en) for en in entity_names)
    domains = ["enterprise", "bidding"] if need_bidding else ["enterprise"]

    async with _SiblingClient(domains) as cli:
        async def _one(name: str) -> tuple[str, Dict[str, Any]]:
            pre_rows = pre_map.get(name)
            if pre_rows:
                g4_res, mp_res = await asyncio.gather(
                    cli.call("enterprise", "enterprise_get_four_level_graph", {"matchKeyword": name, "keywordType": "name"}),
                    cli.call("enterprise", "enterprise_get_enterprise_main_person_info", {"keyword": name}),
                )
                bid_res: Any = None
            else:
                g4_res, mp_res, bid_res = await asyncio.gather(
                    cli.call("enterprise", "enterprise_get_four_level_graph", {"matchKeyword": name, "keywordType": "name"}),
                    cli.call("enterprise", "enterprise_get_enterprise_main_person_info", {"keyword": name}),
                    cli.call("bidding", "bid_bigdata_bidding_info", {"matchKeyword": name, "keywordType": "name", "pageIndex": 1, "pageSize": 50}),
                )
            for lbl, r in (("四级股权图谱", g4_res), ("主要人员", mp_res), ("招投标明细", bid_res)):
                if r is not None and _is_err(r):
                    errors.append(f"{lbl}失败({name}): {r.get('_error')}")

            g4 = _as_result(g4_res) if not _is_err(g4_res) else {}
            holders: List[Dict[str, Any]] = []
            controllers: List[str] = []
            if isinstance(g4, Mapping):
                for h in (g4.get("calHolderList") or g4.get("holders") or []):
                    if isinstance(h, Mapping) and _text(h.get("name")):
                        raw_r = h.get("ratio") if h.get("ratio") is not None else h.get("fundedRatio")
                        holders.append({
                            "name": _text(h.get("name")),
                            "level": h.get("level") or 1,
                            "ratio": format_source_ratio(raw_r),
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

            bid_source_rows = list(pre_rows) if pre_rows else (_first_list(bid_res) if (bid_res is not None and not _is_err(bid_res)) else [])
            bids, raw_bid_count = _extract_bid_rows_for_probe(bid_source_rows)

            return name, {
                "holders": holders,
                "controllers": controllers,
                "executives": executives,
                "bids": bids,
                "raw_bid_count": raw_bid_count,
            }

        results = await asyncio.gather(*[_one(en) for en in entity_names])
        for en, prof in results:
            profiles[en] = prof

    analyzed = analyze_competitor_links_and_clashes(profiles)
    analyzed["errors"] = errors[:8]
    return analyzed


def analyze_precollected_bidding_overlap(
    bids_by_entity: Mapping[str, Sequence[Mapping[str, Any]]],
) -> Dict[str, Any]:
    """Offline/zero-extra-call terminal buyer overlap analyzer using already-collected multi-page bids."""
    profiles: Dict[str, Dict[str, Any]] = {}
    for ename, rows in bids_by_entity.items():
        bids, raw_cnt = _extract_bid_rows_for_probe(rows)
        profiles[ename] = {"holders": [], "controllers": [], "executives": [], "bids": bids, "raw_bid_count": raw_cnt}
    return analyze_competitor_links_and_clashes(profiles).get("bidding_overlap") or {}


def probe_competitor_links_and_clashes(
    entity_names: Sequence[str],
    *,
    max_entities: int = 10,
    precollected_bids: Optional[Mapping[str, Sequence[Mapping[str, Any]]]] = None,
) -> Dict[str, Any]:
    """Synchronously cross-probe target + peer competitors for hidden equity/exec links & terminal buyer overlap."""
    uniq = [n.strip() for n in entity_names if str(n or "").strip()][:max_entities]
    if len(uniq) < 2:
        return {"probed_entities": len(uniq), "hidden_links": [], "bidding_clashes": [], "bidding_overlap": {}, "errors": []}
    try:
        return asyncio.run(_probe_async(uniq, precollected_bids=precollected_bids))
    except Exception as exc:
        return {
            "probed_entities": 0,
            "hidden_links": [],
            "bidding_clashes": [],
            "bidding_overlap": analyze_precollected_bidding_overlap(precollected_bids or {}) if precollected_bids else {},
            "errors": [f"竞品关联与招采交锋探测异常: {exc}"],
        }
