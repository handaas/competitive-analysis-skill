#!/usr/bin/env python3
"""Competitive-analysis MCP orchestration: tool plan + multi-source collection + normalization.

Selects high-value tools across 7 MCP servers, tuned for competitive analysis:

  enterprise   : base_info / holders / investments / key persons
  operation    : business-scale / financing / company-trends / rankings
  patent       : patent_stats (专利统计)
  trademark    : trademark_profile / trademark_stats (商标概况+趋势)
  bidding      : bid_win_stats / bidding_info (中标统计+参与明细)
  news         : news_stats (舆情统计)
  qualification : qualification_stats (资质统计)

Two collection modes:
  * live  — connect to the 7 MCP servers via MultiMcpClient (richest data)
  * cache — read pre-existing atomic report JSONs (reports_探迹/) for dry-run

Both normalize into the SAME unified structure consumed by cross_analysis.
"""
from __future__ import annotations

import asyncio
import copy
import json
import pathlib
from typing import Any, Dict, List, Mapping, Optional

from common import adaptive_tail_pages, billing_unconfirmed, collect_detail_pages, format_source_ratio
from multi_mcp_client import MultiMcpClient, MultiMcpError
import risk_time_split

# Live detail interfaces traversed against their upstream total. Only tools
# whose input schema accepts pageIndex/pageSize AND that return a detail
# resultList+total are listed here; stats/summary, profile, fuzzy-resolution
# and single-shot interfaces stay one call.
#   key (from build_mcp_calls) -> safe interface label
PAGED_DETAIL_TOOLS: Dict[str, str] = {
    "bid_info": "招投标标讯明细",
    "op_rankings": "企业上榜榜单明细",
    "qual_list": "企业资质认定明细",
}

# Upstream tools strictly capped at pageSize <= 10.
_PAGE_SIZE_MAX_10_TOOLS = frozenset({
    "operation_insight_enterprise_rankings",
    "operation_insight_similar_projects",
    "qualification_bigdata_enterprise_qualifications",
})

# Detail-list interfaces that return resultList+total but whose tool input
# schema accepts only ``keyword`` (no pageIndex/pageSize). They stay a single
# call; when upstream total exceeds the rows returned we disclose the gap so
# consumers know the collection cannot be completed.
SCHEMA_LIMITED_DETAIL: Dict[str, str] = {
    "ent_invest": "对外投资明细",
    "ent_person": "主要人员明细",
}

# The first detail page also discovers the upstream total.
DEFAULT_DETAIL_MAX_PAGES = 5


def _canonical_request_key(domain: str, tool: str, arguments: Mapping[str, Any]) -> str:
    """Canonical identity for a paid request so identical calls are never repaid."""
    return json.dumps(
        [domain, tool, dict(arguments)], sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )

# --------------------------------------------------------------------------- #
# Generic extractors
# --------------------------------------------------------------------------- #

def _is_api_error(value: Any) -> bool:
    """Return True for protocol/tool/upstream failures, never for empty data."""
    markers = ("接口调用失败", "查询失败", "状态码：4", "状态码：5",
               "error executing tool", "unknown tool", "validation error",
               "signature", "credential", "unauthorized", "forbidden")
    if value is None:
        return False
    if isinstance(value, str):
        return any(m in value.lower() for m in markers)
    if isinstance(value, dict):
        if value.get("_error") or value.get("isError") is True or value.get("is_error") is True:
            return True
        code = value.get("code")
        if code not in (None, 0, "0", 200, "200"):
            return True
        return any(_is_api_error(v) for v in value.values())
    if isinstance(value, list):
        return any(_is_api_error(v) for v in value)
    return False


def _first_list(value: Any) -> List[Any]:
    if _is_api_error(value):
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("resultList", "list", "items", "data", "holderList", "stockHolderList",
                    "fpFinancingList", "tpQualificationList", "punishmentList", "anomalyList",
                    "tmTypeList", "tmStatusList", "winbidStatList", "winbidAreaStat", "tenderStatList",
                    "sentimentLabelList"):
            if isinstance(value.get(key), list):
                return value[key]
    return []


def _tool_errors(raw: Mapping[str, Any]) -> Dict[str, str]:
    errors: Dict[str, str] = {}
    for key, value in raw.items():
        if str(key).startswith("_"):
            continue
        pending = billing_unconfirmed(value)
        if pending:
            errors[str(key)] = pending["_error"]
        elif _is_api_error(value):
            errors[str(key)] = "工具调用失败"
    return errors

def _safe_total(value: Any) -> Optional[int]:
    if isinstance(value, dict):
        if _is_api_error(value):
            return None
        t = value.get("total")
        try:
            return int(t) if t is not None else None
        except (TypeError, ValueError):
            return None
    return None


def _text(value: Any, limit: int = 0) -> str:
    if value is None:
        return ""
    t = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
    t = " ".join(t.split())
    return (t[: limit - 1].rstrip() + "…") if (limit and len(t) > limit) else t


def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> Optional[float]:
    try:
        return float(str(value).replace(",", "").replace("万", "").replace("亿", ""))
    except (TypeError, ValueError):
        return None


def _amount(value: Any) -> str:
    """Parse a HandaaS amount field into readable text.

    Accepts: {"coinType":"人民币","value":2e9} | 20000 | "100万" | "人民币 100万"
    """
    if value in (None, "", "-"):
        return "-"
    if isinstance(value, dict):
        val = value.get("value")
        coin = value.get("coinType") or value.get("currency") or ""
        if val is None:
            return "-"
        try:
            fv = float(val)
        except (TypeError, ValueError):
            return f"{coin} {val}".strip()
        if fv >= 1e8:
            return f"{coin} {fv / 1e8:.2f}亿".strip()
        if fv >= 1e4:
            return f"{coin} {fv / 1e4:.0f}万".strip()
        return f"{coin} {fv:.0f}".strip()
    return str(value)


def _industry_text(value: Any) -> str:
    """Flatten a nested industry dict into '一级/二级/三级' text."""
    if not isinstance(value, dict):
        return str(value) if value else "-"
    parts = []
    for k in ("firstIndustry", "secondIndustry", "thirdIndustry", "fourthIndustry"):
        v = value.get(k)
        if v and str(v) not in parts:
            parts.append(str(v))
    return " / ".join(parts) if parts else "-"


def _amount_num(value: Any) -> Optional[float]:
    """Extract the numeric value from a HandaaS amount field."""
    if isinstance(value, dict):
        return _float(value.get("value"))
    return _float(value)


def _kv_addr(value: Any) -> str:
    """Extract address string from a nested addressValue dict."""
    if isinstance(value, dict):
        return str(value.get("value") or value.get("address") or "-")
    return str(value) if value else ""


def _clamp_tool_args(tool: str, arguments: Mapping[str, Any]) -> Dict[str, Any]:
    """Clamp pageSize <= 10 for upstream tools that enforce a 10-row page ceiling."""
    out = dict(arguments)
    if tool in _PAGE_SIZE_MAX_10_TOOLS and "pageSize" in out:
        try:
            ps = int(out["pageSize"])
        except (TypeError, ValueError):
            ps = 10
        out["pageSize"] = max(1, min(10, ps))
    return out


# --------------------------------------------------------------------------- #
# Live collection: MCP tool plan
# --------------------------------------------------------------------------- #
def build_mcp_calls(enterprise: str, keyword_type: str) -> List[tuple[str, str, str, Dict[str, Any]]]:
    """Return [(key, domain, tool, args), ...] for all 9-domain competitive-analysis tools."""
    ent_kw: Dict[str, Any] = {"keyword": enterprise}
    mk_kw: Dict[str, Any] = {"matchKeyword": enterprise, "keywordType": keyword_type}
    return [
        # --- enterprise (工商) ---
        ("ent_base", "enterprise", "enterprise_get_enterprise_base_info", ent_kw),
        ("ent_holder", "enterprise", "enterprise_get_enterprise_holder_info", ent_kw),
        ("ent_invest", "enterprise", "enterprise_get_enterprise_invest_info", ent_kw),
        ("ent_person", "enterprise", "enterprise_get_enterprise_main_person_info", ent_kw),
        # --- operation (经营) ---
        ("op_scale", "operation", "operation_insight_business_scale", mk_kw),
        ("op_financing", "operation", "operation_insight_financing_info", mk_kw),
        ("op_trends", "operation", "operation_insight_company_trends", mk_kw),
        ("op_rankings", "operation", "operation_insight_enterprise_rankings", {**mk_kw, "pageSize": 10}),
        # --- patent (专利) ---
        ("patent_stats", "patent", "patent_bigdata_patent_stats", mk_kw),
        # --- trademark (商标) ---
        ("tm_profile", "trademark", "trademark_bigdata_trademark_profile", mk_kw),
        ("tm_stats", "trademark", "trademark_bigdata_trademark_stats", mk_kw),
        # --- bidding (招投标) ---
        ("bid_win_stats", "bidding", "bid_bigdata_bid_win_stats", mk_kw),
        ("bid_info", "bidding", "bid_bigdata_bidding_info", {**mk_kw, "pageSize": 50}),
        # --- news (舆情) ---
        ("news_stats", "news", "news_bigdata_news_stats", mk_kw),
        # --- qualification (资质) ---
        ("qual_stats", "qualification", "qualification_bigdata_qualification_certificate_profile", mk_kw),
        ("qual_list", "qualification", "qualification_bigdata_enterprise_qualifications", {**mk_kw, "pageSize": 10}),
        # --- risk (司法与行政双轨风控) ---
        ("risk_litigation", "risk", "risk_insight_litigation_risk_profile", mk_kw),
        ("risk_penalties", "risk", "risk_insight_penalties", mk_kw),
        ("risk_anomalies", "risk", "risk_insight_business_anomalies", mk_kw),
        ("risk_serious", "risk", "risk_insight_serious_violations", mk_kw),
        ("risk_restrictions", "risk", "risk_insight_consumption_restrictions", {**mk_kw, "pageIndex": 1, "pageSize": 10}),
        ("risk_tax", "risk", "risk_insight_tax_arrears", {**mk_kw, "pageIndex": 1, "pageSize": 10}),
        ("risk_bankruptcy", "risk", "risk_insight_bankruptcy", mk_kw),
        # --- recruitment (招聘人才动能) ---
        ("rec_profile", "recruitment", "recruitment_employer_profile", mk_kw),
        ("rec_trend", "recruitment", "recruitment_trend", mk_kw),
    ]


_ENTERPRISE_SUFFIXES = ("公司", "集团", "有限", "院", "厂", "中心", "事务所", "合作社", "合伙")


def is_full_name(raw: str) -> bool:
    return any(s in (raw or "") for s in _ENTERPRISE_SUFFIXES)


async def resolve_enterprise(client: MultiMcpClient, keyword: str, *, call: Any = None) -> Dict[str, Any]:
    """Resolve a keyword to a canonical enterprise name via enterprise MCP fuzzy search."""
    keyword = (keyword or "").strip()
    if not keyword:
        return {"keyword": "", "enterprise": "", "resolved": False}
    if is_full_name(keyword):
        return {"keyword": keyword, "enterprise": keyword, "resolved": True, "reason": "视为企业全称"}
    fuzzy = await (call or client.call)(
        "enterprise", "enterprise_get_keyword_search", {"matchKeyword": keyword, "pageSize": 5}
    )
    pending = billing_unconfirmed(fuzzy)
    if pending:
        raise ValueError(pending["_error"])
    candidates = [str(rec.get("name") or "").strip() for rec in _first_list(fuzzy)
                  if isinstance(rec, dict) and str(rec.get("name") or "").strip()]
    exact = next((name for name in candidates if name == keyword), None)
    if exact:
        return {"keyword": keyword, "enterprise": exact, "resolved": True, "reason": "精确名称命中"}
    if len(candidates) == 1:
        return {"keyword": keyword, "enterprise": candidates[0], "resolved": True, "reason": "唯一候选补全"}
    reason = "模糊查询存在多个候选，未自动确认主体" if candidates else "模糊查询未命中，停止后续查询"
    return {"keyword": keyword, "enterprise": keyword, "resolved": False, "reason": reason, "candidates": candidates}


async def _collect_live(
    enterprise: str, keyword_type: str, *, detail_max_pages: Optional[int] = None
) -> Dict[str, Any]:
    """Connect to 7 MCP servers, resolve name, fan out all tool calls with
    bounded total-driven pagination for detail-list interfaces.

    An explicit detail_max_pages is a hard per-interface cap. Without it,
    the default budget can grow within the configured limit for a stable tail.
    """
    budget = detail_max_pages if detail_max_pages is not None else DEFAULT_DETAIL_MAX_PAGES
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < 1:
        raise ValueError("detail_max_pages 必须为正整数或 None")
    tail_pages = adaptive_tail_pages() if detail_max_pages is None else 0
    loop = asyncio.get_running_loop()
    async with MultiMcpClient() as client:

        # Client-scoped request reuse: identical domain+tool+params within this
        # task share ONE in-flight awaitable (failures included) and are never
        # repaid. Lives and dies with this client/task; no persistent cache.
        inflight: Dict[str, asyncio.Future] = {}
        executed = 0
        reused = 0

        async def _call_once(domain: str, tool: str, arguments: Dict[str, Any]) -> Any:
            nonlocal executed, reused
            clamped = _clamp_tool_args(tool, arguments)
            key = _canonical_request_key(domain, tool, clamped)
            existing = inflight.get(key)
            if existing is not None:
                reused += 1
                return copy.deepcopy(await asyncio.shield(existing))
            task = asyncio.ensure_future(client.call(domain, tool, clamped))
            inflight[key] = task
            executed += 1
            return copy.deepcopy(await task)
        if keyword_type == "name":
            resolved = await resolve_enterprise(client, enterprise, call=_call_once)
        else:
            resolved = {"keyword": enterprise, "enterprise": enterprise,
                        "resolved": bool(enterprise.strip()), "reason": "使用显式企业标识"}
        if not resolved.get("resolved"):
            candidates = "；".join(resolved.get("candidates") or [])
            detail = f"候选企业：{candidates}。" if candidates else "请核对企业查询工具状态与输入。"
            raise ValueError("企业主体未唯一确认，已停止后续付费查询；请确认企业全称或明确企业标识。" + detail)
        canon = resolved["enterprise"] or enterprise
        calls = build_mcp_calls(canon, keyword_type)
        paged = [c for c in calls if c[0] in PAGED_DETAIL_TOOLS]
        plain = [c for c in calls if c[0] not in PAGED_DETAIL_TOOLS]

        needed: List[str] = []
        for _k, domain, _t, _a in calls:
            if domain not in needed:
                needed.append(domain)
        await client.warmup(needed)

        async def _one(key: str, domain: str, tool: str, args: Dict[str, Any]) -> tuple[str, Any]:
            return key, await _call_once(domain, tool, args)

        raw: Dict[str, Any] = {}
        tasks = [asyncio.ensure_future(_one(k, d, t, a)) for k, d, t, a in plain]
        for coro in asyncio.as_completed(tasks):
            try:
                key, value = await coro
                raw[key] = value
            except Exception as exc:  # last-resort isolation, mirrors call_many
                raw[f"_task_error_{len(raw)}"] = {"_error": str(exc)}

        pagination_payloads: Dict[str, Any] = {}
        for key, domain, tool, args in paged:
            label = PAGED_DETAIL_TOOLS[key]

            def _sync_call(_tool: str, _arguments: Dict[str, Any]) -> Any:
                future = asyncio.run_coroutine_threadsafe(
                    _call_once(domain, _tool, _arguments), loop
                )
                return future.result()

            collected = await asyncio.to_thread(
                collect_detail_pages,
                _sync_call, tool, args,
                get_rows=_first_list,
                get_total=lambda payload: payload.get("total") if isinstance(payload, dict) else None,
                is_error=_is_api_error,
                max_pages=budget,
                tail_pages=tail_pages,
            )
            raw[key] = collected
            pagination_payloads[label] = collected
        schema_limited: Dict[str, str] = {}
        for key, label in SCHEMA_LIMITED_DETAIL.items():
            payload = raw.get(key)
            total = _safe_total(payload)
            rows = _first_list(payload)
            if total is not None and total > len(rows):
                schema_limited[label] = (
                    f"{label}工具参数不含分页（仅 keyword），上游 total={total}、"
                    f"实际取得 {len(rows)} 条，其余 {total - len(rows)} 条无法遍历，采集不完整。"
                )
    raw["_resolved"] = resolved
    if pagination_payloads:
        raw["_pagination_payloads"] = pagination_payloads
    if schema_limited:
        raw["_schema_limited"] = schema_limited
    raw["_detail_max_pages"] = detail_max_pages
    raw["_call_usage"] = {
        "executed_requests": executed,
        "reused_requests": reused,
        "scope": "current_task_client_lifecycle",
    }
    return normalize_mcp(raw)


# --------------------------------------------------------------------------- #
# Cache collection: read pre-existing atomic report JSONs (dry-run)
# --------------------------------------------------------------------------- #
def _metric_value(report: Mapping[str, Any], label: str) -> Optional[str]:
    for m in report.get("metrics", []):
        if isinstance(m, dict) and label in str(m.get("label", "")):
            return str(m.get("value", ""))
    return None


def _metric_int(report: Mapping[str, Any], label: str) -> Optional[int]:
    v = _metric_value(report, label)
    return _int(v.replace(",", "").replace("万", "").replace("%", "")) if v else None


def _build_dry_run_fixture(enterprise: str) -> Dict[str, Any]:
    """Self-contained dry-run fixture for cold-start smoke tests when no reports_探迹/ cache exists."""
    name = str(enterprise or "示例竞品标杆股份有限公司").strip() or "示例竞品标杆股份有限公司"
    seed = sum(ord(ch) for ch in name) % 5
    resolved_meta = {
        "keyword": name,
        "enterprise": name,
        "resolved": True,
        "reason": "离线演练样例（dry-run）",
    }
    base = {
        "企业名称": name,
        "统一社会信用代码": f"91440300MA5DRYCP{seed}X",
        "法定代表人": "李示例",
        "企业类型": "股份有限公司（上市）",
        "行业": "制造业/专用设备制造业/高端装备",
        "注册资本": f"人民币 {6 + seed}.00亿",
        "实缴资本": f"人民币 {6 + seed}.00亿",
        "资本实缴率": "100.0%",
        "成立日期": f"{2010 + seed}-06-15",
        "经营状态": "存续",
        "注册地址": "广东省深圳市南山区科技园",
        "经营范围": "高端智能装备、工业传感器及数字化控制系统研发与制造。",
    }
    operation = {
        "scale": {"staff": "2000-4999人", "turnover": "10亿以上"},
        "financing_count": 3 + (seed % 2),
        "financing_list": [
            {"financingSeries": "IPO上市", "financingTime": "2022-08-18", "financingAmount": "18亿元", "investorList": ["公开发行"]},
            {"financingSeries": "C轮", "financingTime": "2020-05-12", "financingAmount": "4亿元", "investorList": ["产业创新基金"]},
        ],
        "trends": {"isStaffExpandIn6Month": 1, "isDiffAreaWinBidIn12Month": 1},
        "rankings": [
            {"rankingListName": "2025年中国高端装备500强（样例）", "rankingListYear": 2025, "rankingListLevel": "国家级", "rank": 60 + seed * 15},
        ],
    }
    pat_total = 360 + seed * 45
    patent = {
        "patentCount": pat_total,
        "inventionAppPatentCount": 140 + seed * 18,
        "inventionLicPatentCount": 95 + seed * 12,
        "utilityModelPatentCount": 90 + seed * 10,
        "appearanceDesignPatentCount": 35 + seed * 5,
        "patentTypeAppTimeStat": [{"year": "2024", "count": 78 + seed * 5}, {"year": "2025", "count": 96 + seed * 8}],
        "patentTypePubTimeStat": [],
        "patentDivAppLegalStat": [],
    }
    trademark = {
        "tmCount": 120 + seed * 18,
        "tmValidNumber": 98 + seed * 14,
        "tmInvalidNumber": 22 + seed * 4,
        "tmNumberThisYear": 8 + seed,
        "tmTypeList": ["7-机械设备", "9-科学仪器", "35-广告销售", "42-设计研究"],
        "tmClassCount": 4,
        "tmStatusList": [],
        "tmStatusStat": {"商标已注册": 98 + seed * 14, "商标无效": 22 + seed * 4},
        "tmAppTimeStat": [],
        "tmRegTimeStat": [],
        "tmTypeStats": [],
    }
    wb_total = 72 + seed * 14
    bidding = {
        "winbidStatList": [{"name": "高端装备及系统集成", "count": wb_total}],
        "winbidAreaStat": [
            {"area": "广东省", "count": 26 + seed * 4},
            {"area": "江苏省", "count": 20 + seed * 3},
            {"area": "浙江省", "count": 14 + seed * 3},
            {"area": "上海市", "count": 12 + seed * 4},
        ],
        "winbidAmountStatList": [
            {"range": "100万~500万", "count": 30 + seed * 5, "percent": 42.0},
            {"range": "500万及以上", "count": 12 + seed * 2, "percent": 17.0},
        ],
        "winbidTrend": [{"year": "2024", "count": 32 + seed * 6}, {"year": "2025", "count": 40 + seed * 8}],
        "winbid_total": wb_total,
        "bidding_info": [
            {"biddingId": f"DRY-CP-{seed}-1", "title": "华东智能制造产线采购中标公告（样例）", "publishTime": "2026-10-08"},
            {"biddingId": f"DRY-CP-{seed}-2", "title": "华南检测系统升级项目中标公告（样例）", "publishTime": "2026-09-14"},
        ],
        "bidding_total": wb_total + 35,
    }
    news = {
        "newsSentimentStats": {"positive": 180 + seed * 20, "neutral": 110 + seed * 10, "negative": 6 + seed, "unknown": 2},
        "newsSentimentTrend": [{"month": "2026-08", "positive": 32, "negative": 1}, {"month": "2026-09", "positive": 38, "negative": 1}],
    }
    qualification = {
        "certificateCount": 42 + seed * 6,
        "certNumberThisYear": 7 + seed,
        "honorCount": 14 + seed * 2,
        "enterpriseCount": 10 + seed,
        "licenseCount": 6 + seed,
        "highTechCount": 2,
        "enterpriseQualifications": [
            {"qualificationType": "国家高新技术企业", "qualificationLevel": "国家级", "publishYear": "2025", "agency": "科技部火炬中心"},
            {"qualificationType": "专精特新小巨人", "qualificationLevel": "国家级", "publishYear": "2024", "agency": "工信部"},
        ],
        "enterpriseQualTotal": 10 + seed,
        "nationalQualCount": 4,
        "provincialQualCount": 6,
        "qualHighlights": ["国家级·国家高新技术企业", "国家级·专精特新小巨人"],
    }
    risk_dual = risk_time_split.analyze_risk_bundle_dual(
        litigation_profile={"sxbzxTotal": 0, "bzxTotal": 0, "cpwsTotal": 4, "caKaitingTotal": 1},
        penalties=[],
        anomalies=[],
        serious_violations=[],
        consumption_restrictions=[],
        tax_arrears=[],
        bankruptcy=[],
    )
    recruitment = {
        "current_jobs": 110 + seed * 15,
        "recent_3m_jobs": 86 + seed * 10,
        "recent_3m_total": 120 + seed * 12,
        "avg_salary": 15800 + seed * 400,
        "cities_count": 6,
        "position_keywords": ["研发工程师", "算法工程师", "产品经理"],
        "business_keywords": ["高端装备", "工业自动化"],
        "business_tags": ["高新技术", "专精特新"],
    }
    return _wrap(
        resolved_meta,
        {},
        "cache",
        enterprise=name,
        base=base,
        holders=[{"name": "示例控股集团", "ratio": "48.0%"}],
        investments=[{"name": f"{name[:6]}研究院有限公司", "ratio": "100%"}],
        persons=[],
        operation=operation,
        patent=patent,
        trademark=trademark,
        bidding=bidding,
        news=news,
        qualification=qualification,
        risk_dual_track=risk_dual,
        recruitment=recruitment,
    )


def _collect_cache(skills_root: str, enterprise: str) -> Dict[str, Any]:
    """Load atomic report JSONs from reports_探迹/ or build a clean self-contained dry-run fixture."""
    root = pathlib.Path(skills_root)
    reports_dir = root / "reports_探迹"
    if not reports_dir.exists():
        return _build_dry_run_fixture(enterprise)
    reports: Dict[str, Any] = {}
    for p in sorted(reports_dir.glob("*.json")):
        try:
            reports[p.stem] = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    if not reports:
        return _build_dry_run_fixture(enterprise)
    return normalize_reports(reports, enterprise)


# --------------------------------------------------------------------------- #
# Normalization — both modes produce THIS structure
# --------------------------------------------------------------------------- #
def normalize_mcp(raw: Mapping[str, Any]) -> Dict[str, Any]:
    """Normalize live MCP results into the unified cross-analysis structure."""
    resolved = raw.get("_resolved") or {}
    errors = _tool_errors(raw)
    pending_sources = sorted(
        str(key) for key, value in raw.items()
        if not str(key).startswith("_") and billing_unconfirmed(value)
    )

    # --- enterprise ---
    base_raw = raw.get("ent_base") or {}
    bi = base_raw.get("base_info") if isinstance(base_raw, dict) else {}
    if not isinstance(bi, dict):
        bi = {}
    base = {
        "企业名称": bi.get("name") or "-",
        "统一社会信用代码": bi.get("socialCreditCode") or bi.get("orgCode") or "-",
        "法定代表人": bi.get("legalRepresentative") or "-",
        "企业类型": bi.get("enterpriseType") or "-",
        "行业": _industry_text(bi.get("industry")),
        "注册资本": _amount(bi.get("regCapital")),
        "实缴资本": _amount(bi.get("realCapital") or bi.get("payAmountCount")),
        "成立日期": str(bi.get("foundTime") or "-"),
        "经营状态": bi.get("operStatus") or "-",
        "注册地址": bi.get("address") or _kv_addr(bi.get("addressValue")) or "-",
        "经营范围": _text(bi.get("business") or bi.get("businessScope"), limit=400) or "-",
    }
    # 实缴率：若实缴与注册资本都可量化则计算
    reg_v = _amount_num(bi.get("regCapital"))
    paid_v = _amount_num(bi.get("realCapital") or bi.get("payAmountCount"))
    if reg_v and paid_v is not None and reg_v > 0:
        base["资本实缴率"] = f"{paid_v / reg_v * 100:.1f}%"
    holders = []
    for h in _first_list(raw.get("ent_holder")):
        if isinstance(h, dict):
            hc = dict(h)
            for rk in ("fundedRatio", "ratio", "stockPercent", "holdRatio", "percent"):
                if rk in hc and hc.get(rk) not in (None, ""):
                    hc[rk] = format_source_ratio(hc.get(rk))
            holders.append(hc)
        else:
            holders.append(h)
    investments = []
    for inv in _first_list(raw.get("ent_invest")):
        if isinstance(inv, dict):
            ic = dict(inv)
            for rk in ("fundedRatio", "investRatio", "ratio", "percent"):
                if rk in ic and ic.get(rk) not in (None, ""):
                    ic[rk] = format_source_ratio(ic.get(rk))
            investments.append(ic)
        else:
            investments.append(inv)
    persons = _first_list(raw.get("ent_person"))

    # --- operation ---
    os_ = raw.get("op_scale") or {}
    of = raw.get("op_financing") or {}
    ot = raw.get("op_trends") or {}
    rankings_list = _first_list(raw.get("op_rankings"))
    rankings_total = _safe_total(raw.get("op_rankings"))
    if rankings_total is None:
        rankings_total = len(rankings_list) if rankings_list else None
    operation = {
        "scale": {
            "staff": os_.get("enterpriseScale") if isinstance(os_, dict) else None,
            "turnover": os_.get("annualTurnover") if isinstance(os_, dict) else None,
        },
        "financing_count": _int(of.get("fpFinancingCount")) if isinstance(of, dict) else None,
        "financing_list": _first_list(of.get("fpFinancingList")) if isinstance(of, dict) else [],
        "trends": ot if isinstance(ot, dict) else {},
        "rankings": rankings_list,
        "rankings_total": rankings_total,
    }

    # --- patent (专利统计) ---
    ps = raw.get("patent_stats") or {}
    if isinstance(ps, dict) and ps.get("text") == "查询数据为空":
        patent_stats = {}
    else:
        patent_stats = ps if isinstance(ps, dict) else {}

    type_stat = patent_stats.get("patentTypeStat") if isinstance(patent_stats.get("patentTypeStat"), dict) else {}
    patent = {
        "patentCount": _int(patent_stats.get("patentCount") or type_stat.get("patentCount")),
        "inventionAppPatentCount": _int(patent_stats.get("inventionAppPatentCount") or type_stat.get("inventionAppPatentCount")),
        "inventionLicPatentCount": _int(patent_stats.get("inventionLicPatentCount") or type_stat.get("inventionLicPatentCount")),
        "utilityModelPatentCount": _int(patent_stats.get("utilityModelPatentCount") or type_stat.get("utilityModelPatentCount")),
        "appearanceDesignPatentCount": _int(patent_stats.get("appearanceDesignPatentCount") or type_stat.get("appearanceDesignPatentCount")),
        "patentTypeAppTimeStat": _first_list(patent_stats.get("patentTypeAppTimeStat")),
        "patentTypePubTimeStat": _first_list(patent_stats.get("patentTypePubTimeStat")),
        "patentDivAppLegalStat": _first_list(patent_stats.get("patentDivAppLegalStat")),
    }
    if patent["patentCount"] is None:
        known = [patent[k] for k in ("inventionAppPatentCount", "inventionLicPatentCount", "utilityModelPatentCount", "appearanceDesignPatentCount") if patent[k] is not None]
        patent["patentCount"] = sum(known) if known else None

    # --- trademark (商标) ---
    tmp = raw.get("tm_profile") or {}
    tms = raw.get("tm_stats") or {}
    if isinstance(tmp, dict) and tmp.get("text") == "查询数据为空":
        tm_profile = {}
        tm_stats = {}
    else:
        tm_profile = tmp if isinstance(tmp, dict) else {}
        tm_stats = tms if isinstance(tms, dict) else {}

    tm_type_list = _first_list(tm_profile.get("tmTypeList"))
    tm_type_stats = _first_list(tm_stats.get("tmTypeStats"))
    tm_class_count = len(tm_type_list) if tm_type_list else (len(tm_type_stats) if tm_type_stats else (0 if tm_profile.get("tmCount") == 0 else None))
    trademark = {
        "tmCount": _int(tm_profile.get("tmCount")),
        "tmValidNumber": _int(tm_profile.get("tmValidNumber")),
        "tmInvalidNumber": _int(tm_profile.get("tmInvalidNumber")),
        "tmNumberThisYear": _int(tm_profile.get("tmNumberThisYear")),
        "tmTypeList": tm_type_list,
        "tmClassCount": tm_class_count,
        "tmStatusList": _first_list(tm_profile.get("tmStatusList")),
        "tmStatusStat": tm_profile.get("tmStatusStat") if isinstance(tm_profile.get("tmStatusStat"), dict) else {},
        "tmAppTimeStat": _first_list(tm_stats.get("tmAppTimeStat")),
        "tmRegTimeStat": _first_list(tm_stats.get("tmRegTimeStat")),
        "tmTypeStats": tm_type_stats,
    }

    # --- bidding (招投标) ---
    bws = raw.get("bid_win_stats") or {}
    if isinstance(bws, dict) and bws.get("text") == "查询数据为空":
        bid_win_stats = {}
    else:
        bid_win_stats = bws if isinstance(bws, dict) else {}
    bidding_info = [b for b in _first_list(raw.get("bid_info")) if isinstance(b, dict) and b.get("text") != "查询数据为空"]
    winbid_trend = _first_list(bid_win_stats.get("winbidTrend"))
    winbid_total: Optional[int] = None
    if winbid_trend:
        winbid_total = sum(_int(x.get("count")) or 0 for x in winbid_trend if isinstance(x, dict))
    elif _first_list(bid_win_stats.get("winbidAreaStat")):
        winbid_total = sum(_int(x.get("count")) or 0 for x in _first_list(bid_win_stats.get("winbidAreaStat")) if isinstance(x, dict))

    bidding = {
        "winbidStatList": _first_list(bid_win_stats.get("winbidStatList")),
        "winbidAreaStat": _first_list(bid_win_stats.get("winbidAreaStat")),
        "winbidAmountStatList": _first_list(bid_win_stats.get("winbidAmountStatList")),
        "winbidTrend": winbid_trend,
        "winbid_total": winbid_total,
        "bidding_info": bidding_info,
        "bidding_total": _safe_total(raw.get("bid_info")) if _safe_total(raw.get("bid_info")) is not None else len(bidding_info),
    }

    # --- news (舆情) ---
    ns = raw.get("news_stats") or {}
    if isinstance(ns, dict) and ns.get("text") == "查询数据为空":
        news_stats = {}
    else:
        news_stats = ns if isinstance(ns, dict) else {}

    news = {
        "newsSentimentStats": news_stats.get("newsSentimentStats") if isinstance(news_stats.get("newsSentimentStats"), dict) else {},
        "newsSentimentTrend": _first_list(news_stats.get("newsSentimentTrend")),
    }

    # --- qualification (资质) ---
    qs = raw.get("qual_stats") or {}
    if isinstance(qs, dict) and qs.get("text") == "查询数据为空":
        qual_stats = {}
    else:
        qual_stats = qs if isinstance(qs, dict) else {}

    qual_items_raw = [q for q in _first_list(raw.get("qual_list")) if isinstance(q, dict) and q.get("text") != "查询数据为空"]
    # Deduplicate enterprise qualifications by (qualificationType, qualificationLevel, publishYear, agency)
    seen_q: set[tuple[str, str, str, str]] = set()
    qual_items: List[Dict[str, Any]] = []
    for q in qual_items_raw:
        qk = (
            str(q.get("qualificationType") or "").strip(),
            str(q.get("qualificationLevel") or "").strip(),
            str(q.get("publishYear") or "").strip(),
            str(q.get("agency") or "").strip(),
        )
        if any(qk) and qk in seen_q:
            continue
        if any(qk):
            seen_q.add(qk)
        qual_items.append(q)
    qual_list_total = _safe_total(raw.get("qual_list"))
    if qual_list_total is None:
        qual_list_total = len(qual_items) if qual_items else None
    nat_q_cnt = sum(1 for q in qual_items if "国家" in str(q.get("qualificationLevel") or ""))
    prov_q_cnt = sum(1 for q in qual_items if "省" in str(q.get("qualificationLevel") or ""))
    q_highlights: List[str] = []
    for q in sorted(
        qual_items,
        key=lambda x: (0 if "国家" in str(x.get("qualificationLevel") or "") else (1 if "省" in str(x.get("qualificationLevel") or "") else 2), -(int(_int(x.get("publishYear")) or 0))),
    ):
        qt = str(q.get("qualificationType") or "").strip()
        ql = str(q.get("qualificationLevel") or "").strip()
        if qt:
            lbl = f"{ql}·{qt}" if ql else qt
            if lbl not in q_highlights:
                q_highlights.append(lbl)
        if len(q_highlights) >= 5:
            break

    qualification = {
        "certificateCount": _int(qual_stats.get("certificateCount")),
        "certNumberThisYear": _int(qual_stats.get("certNumberThisYear")),
        "honorCount": _int(qual_stats.get("honorCount")),
        "enterpriseCount": _int(qual_stats.get("enterpriseCount")),
        "licenseCount": _int(qual_stats.get("licenseCount")),
        "highTechCount": _int(qual_stats.get("highTechCount")),
        "enterpriseQualifications": qual_items,
        "enterpriseQualTotal": qual_list_total,
        "nationalQualCount": nat_q_cnt if qual_items else (0 if qual_list_total == 0 else None),
        "provincialQualCount": prov_q_cnt if qual_items else (0 if qual_list_total == 0 else None),
        "qualHighlights": q_highlights,
    }

    # --- risk (司法与行政双轨风控: 当前存续/近12月 vs 历史已结) ---
    def _clean_risk_obj(key: str) -> Any:
        val = raw.get(key)
        if val is None or _is_api_error(val):
            return None
        if isinstance(val, dict) and val.get("text") == "查询数据为空":
            return None
        return val

    risk_dual = risk_time_split.analyze_risk_bundle_dual(
        litigation_profile=_clean_risk_obj("risk_litigation"),
        penalties=_clean_risk_obj("risk_penalties"),
        anomalies=_clean_risk_obj("risk_anomalies"),
        serious_violations=_clean_risk_obj("risk_serious"),
        consumption_restrictions=_clean_risk_obj("risk_restrictions"),
        tax_arrears=_clean_risk_obj("risk_tax"),
        bankruptcy=_clean_risk_obj("risk_bankruptcy"),
    )

    # --- recruitment (招聘人才动能) ---
    rp = raw.get("rec_profile") if isinstance(raw.get("rec_profile"), dict) and not _is_api_error(raw.get("rec_profile")) else {}
    rt = raw.get("rec_trend") if isinstance(raw.get("rec_trend"), dict) and not _is_api_error(raw.get("rec_trend")) else {}
    if rp.get("text") == "查询数据为空":
        rp = {}
    if rt.get("text") == "查询数据为空":
        rt = {}
    rec_cur = _int(rp.get("recruitingCurrentCount") if rp.get("recruitingCurrentCount") is not None else rt.get("recruitingCurrentCount"))
    rec_3m = _int(rp.get("recruitingLastThreeMonthNo") if rp.get("recruitingLastThreeMonthNo") is not None else rt.get("recruitingLastThreeMonthNo"))
    rec_3m_cnt = _int(rp.get("recruitingLastThreeMonthCount") if rp.get("recruitingLastThreeMonthCount") is not None else rt.get("recruitingLastThreeMonthCount"))
    rec_sal_raw = rp.get("recruitingAvgWorkingSalary") if rp.get("recruitingAvgWorkingSalary") is not None else rt.get("recruitingAvgWorkingSalary")
    rec_sal = round(float(rec_sal_raw), 0) if isinstance(rec_sal_raw, (int, float)) and float(rec_sal_raw) > 0 else None
    trunc_cities = ((rp.get("truncatedFields") or {}).get("recruitingCities") or {}) if isinstance(rp.get("truncatedFields"), dict) else {}
    rec_cities_total = _int(trunc_cities.get("total"))
    if rec_cities_total is None and isinstance(rp.get("recruitingCities"), list):
        rec_cities_total = len(rp.get("recruitingCities") or [])
    recruitment = {
        "current_jobs": rec_cur,
        "recent_3m_jobs": rec_3m if rec_3m is not None else rec_3m_cnt,
        "recent_3m_total": rec_3m_cnt,
        "avg_salary": int(rec_sal) if rec_sal is not None else None,
        "cities_count": rec_cities_total,
        "position_keywords": _first_list(rp.get("recruitingPositionKeyWords")),
        "business_keywords": _first_list(rp.get("recruitingBusinessKeyWords")),
        "business_tags": _first_list(rp.get("businessTags"))[:8],
    }

    return _wrap(resolved, errors, "live", enterprise=resolved.get("enterprise", ""),
                 base=base, holders=holders, investments=investments, persons=persons,
                 operation=operation, patent=patent, trademark=trademark,
                 bidding=bidding, news=news, qualification=qualification,
                 risk_dual_track=risk_dual, recruitment=recruitment,
                 pagination_payloads=raw.get("_pagination_payloads") or {},
                 schema_limited=raw.get("_schema_limited") or {},
                 detail_max_pages=raw.get("_detail_max_pages"),
                 billing_unconfirmed_sources=pending_sources,
                 call_usage=raw.get("_call_usage") or {})


def normalize_reports(reports: Mapping[str, Any], enterprise: str, *, resolved: bool = True) -> Dict[str, Any]:
    """Normalize cached atomic report JSONs into the unified structure (dry-run)."""
    er = reports.get("enterprise-report", {}) if isinstance(reports, dict) else {}
    opr = reports.get("enterprise-operation-report", {}) if isinstance(reports, dict) else {}
    pr = reports.get("patent-report", {}) if isinstance(reports, dict) else {}
    tr = reports.get("trademark-report", {}) if isinstance(reports, dict) else {}
    br = reports.get("bidding-report", {}) if isinstance(reports, dict) else {}
    nr = reports.get("news-report", {}) if isinstance(reports, dict) else {}
    qr = reports.get("qualification-report", {}) if isinstance(reports, dict) else {}

    def _ca(report: Mapping[str, Any]) -> Mapping[str, Any]:
        return report.get("core_analysis", {}) if isinstance(report, dict) else {}

    # enterprise
    ec = _ca(er)
    base = _kv_to_dict(ec.get("enterprise_base")) if isinstance(ec.get("enterprise_base"), list) else (ec.get("enterprise_base") or {})
    # 补充 metrics 里的资本充实性字段
    for mlabel, bkey in [("资本实缴率", "资本实缴率"), ("注册资本", "注册资本"), ("实缴资本", "实缴资本")]:
        mv = _metric_value(er, mlabel)
        if mv and not base.get(bkey):
            base[bkey] = mv
    holders = ec.get("holders") or []
    investments = ec.get("investments") or []
    persons = ec.get("key_persons") or []

    # operation
    opc = _ca(opr)
    operation = {
        "scale": _kv_to_dict(opc.get("business_scale")),
        "financing_count": _metric_int(opr, "融资次数"),
        "financing_list": opc.get("financing_info") or [],
        "trends": _kv_to_dict(opc.get("company_trends")),
        "rankings": opc.get("enterprise_rankings") or [],
    }

    # patent
    pc = _ca(pr)
    patent = {
        "patentCount": _metric_int(pr, "专利数量"),
        "inventionAppPatentCount": _metric_int(pr, "发明申请数"),
        "inventionLicPatentCount": _metric_int(pr, "发明授权数"),
        "utilityModelPatentCount": _metric_int(pr, "实用新型数"),
        "appearanceDesignPatentCount": _metric_int(pr, "外观设计数"),
        "patentTypeAppTimeStat": _first_list(_pick(pc, "专利申请趋势", "patentTypeAppTimeStat")),
        "patentTypePubTimeStat": _first_list(_pick(pc, "专利授权趋势", "patentTypePubTimeStat")),
        "patentDivAppLegalStat": _first_list(_pick(pc, "专利状态分布", "patentDivAppLegalStat")),
    }

    # trademark
    tc = _ca(tr)
    trademark = {
        "tmCount": _metric_int(tr, "商标数量"),
        "tmValidNumber": _metric_int(tr, "有效商标数"),
        "tmInvalidNumber": _metric_int(tr, "无效商标数"),
        "tmNumberThisYear": _metric_int(tr, "近一年申请数"),
        "tmTypeList": _first_list(_pick(tc, "商标类别", "tmTypeList")),
        "tmStatusList": _first_list(_pick(tc, "商标状态", "tmStatusList")),
        "tmStatusStat": _kv_to_dict(_pick(tc, "商标状态统计", "tmStatusStat")),
        "tmAppTimeStat": _first_list(_pick(tc, "申请趋势", "tmAppTimeStat")),
        "tmRegTimeStat": _first_list(_pick(tc, "注册趋势", "tmRegTimeStat")),
    }

    # bidding
    bc = _ca(br)
    bidding = {
        "winbidStatList": _first_list(_pick(bc, "中标标的分布", "winbidStatList")),
        "winbidAreaStat": _first_list(_pick(bc, "中标区域分布", "winbidAreaStat")),
        "winbidAmountStatList": _first_list(_pick(bc, "中标金额分布", "winbidAmountStatList")),
        "winbidTrend": _first_list(_pick(bc, "中标趋势", "winbidTrend")),
        "bidding_info": bc.get("bidding_info") or [],
        "bidding_total": _metric_int(br, "招投标参与数"),
    }

    # news
    nc = _ca(nr)
    news = {
        "newsSentimentStats": _kv_to_dict(_pick(nc, "情感分布", "newsSentimentStats")),
        "newsSentimentTrend": _first_list(_pick(nc, "情感趋势", "newsSentimentTrend")),
    }

    # qualification
    qualification = {
        "certificateCount": _metric_int(qr, "证书数量"),
        "certNumberThisYear": _metric_int(qr, "近一年获证数"),
        "honorCount": _metric_int(qr, "荣誉资质数"),
        "enterpriseCount": _metric_int(qr, "企业资质数"),
        "licenseCount": _metric_int(qr, "行政许可数"),
        "highTechCount": _metric_int(qr, "高新企业认证数"),
    }

    resolved_meta = {"keyword": enterprise, "enterprise": enterprise, "resolved": resolved,
                     "reason": "缓存报告（dry-run）" if not resolved else "已有报告"}
    return _wrap(resolved_meta, {}, "cache", enterprise=enterprise,
                 base=base, holders=holders, investments=investments, persons=persons,
                 operation=operation, patent=patent, trademark=trademark,
                 bidding=bidding, news=news, qualification=qualification)


def _kv_to_dict(value: Any) -> Dict[str, Any]:
    """Convert a [{字段/名称, 内容/值}] KV list (report style) to a plain dict."""
    out: Dict[str, Any] = {}
    if isinstance(value, list):
        for row in value:
            if isinstance(row, dict):
                k = row.get("字段") or row.get("名称") or row.get("指标") or row.get("维度") or ""
                v = row.get("内容") or row.get("值") or row.get("数量") or row.get("占比") or row.get("值/说明") or ""
                if k:
                    out[str(k)] = v
    elif isinstance(value, dict):
        out = dict(value)
    return out


def _pick(d: Any, *keys: str) -> Any:
    """Tolerant field extractor."""
    if not isinstance(d, dict):
        return None
    for k in keys:
        v = d.get(k)
        if v not in (None, "", "-", []):
            return v
    return None


def _wrap(resolved: Mapping[str, Any], errors: Mapping[str, Any], source: str, **domain: Any) -> Dict[str, Any]:
    enterprise = domain.pop("enterprise", resolved.get("enterprise", ""))
    pagination_payloads = domain.pop("pagination_payloads", {})
    schema_limited = domain.pop("schema_limited", {})
    detail_max_pages = domain.pop("detail_max_pages", None)
    call_usage = domain.pop("call_usage", {})
    pending_sources = domain.pop("billing_unconfirmed_sources", [])
    return {
        "_meta": {
            "enterprise": enterprise,
            "resolved": dict(resolved),
            "source": source,  # "live" | "cache"
            "errors": dict(errors),
            "pagination_payloads": dict(pagination_payloads),
            "schema_limited": dict(schema_limited),
            "detail_max_pages": detail_max_pages,
            "call_usage": dict(call_usage),
            **({"billing_unconfirmed_sources": list(pending_sources)} if pending_sources else {}),
        },
        "enterprise": {
            "base": domain.get("base", {}),
            "holders": domain.get("holders", []),
            "investments": domain.get("investments", []),
            "persons": domain.get("persons", []),
        },
        "operation": domain.get("operation", {}),
        "patent": domain.get("patent", {}),
        "trademark": domain.get("trademark", {}),
        "bidding": domain.get("bidding", {}),
        "news": domain.get("news", {}),
        "qualification": domain.get("qualification", {}),
        "risk_dual_track": domain.get("risk_dual_track", {}),
        "recruitment": domain.get("recruitment", {}),
    }


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def collect_direct(
    enterprise: str, keyword_type: str, *, dry_run: bool, skills_root: str,
    detail_max_pages: Optional[int] = None,
) -> Dict[str, Any]:
    """Collect multi-source data: live MCP (default) or cached reports (dry-run).

    An explicit detail_max_pages caps each paginated interface in live mode.
    An omitted cap allows extra pages when the source can be covered within the configured budget.
    """
    if dry_run:
        return _collect_cache(skills_root, enterprise)
    try:
        return asyncio.run(_collect_live(enterprise, keyword_type, detail_max_pages=detail_max_pages))
    except MultiMcpError as exc:
        # No MCP connection available — gracefully degrade to cached reports.
        print(f"⚠️  MCP 连接不可用 ({exc})，回退到缓存报告模式", file=__import__("sys").stderr)
        return _collect_cache(skills_root, enterprise)


async def _discover_peers_detailed_async(
    enterprise: str, keyword_type: str, max_peers: int = 3
) -> List[Dict[str, Any]]:
    """Probe operation_insight_similar_projects (clamped pageSize <= 10) for top same-track peers."""
    peers: List[Dict[str, Any]] = []
    seen: set[str] = {str(enterprise or "").strip()}
    target_n = max(1, min(4, int(max_peers or 2)))
    page_size = min(10, max(target_n * 2, 10))
    try:
        async with MultiMcpClient() as client:
            session = await client.ensure_session("operation")
            tools_res = await session.list_tools()
            tool_names = {t.name for t in getattr(tools_res, "tools", []) or []}
            if "operation_insight_similar_projects" not in tool_names:
                return []
            res = await client.call(
                "operation",
                "operation_insight_similar_projects",
                _clamp_tool_args(
                    "operation_insight_similar_projects",
                    {
                        "matchKeyword": enterprise,
                        "keywordType": keyword_type,
                        "pageIndex": 1,
                        "pageSize": page_size,
                    },
                ),
            )
            for item in _first_list(res):
                if isinstance(item, dict):
                    cname = str(item.get("enterpriseName") or item.get("name") or item.get("companyName") or "").strip()
                    if cname and cname not in seen:
                        seen.add(cname)
                        peers.append({
                            "enterprise": cname,
                            "project_name": str(item.get("projectName") or "").strip() or "-",
                            "financing_series": str(item.get("financingSeries") or "").strip() or "-",
                            "intro": _text(item.get("fpIntroduction"), limit=120) or "-",
                        })
                if len(peers) >= target_n:
                    break
    except Exception:
        return []
    return peers


def discover_peers_detailed(
    enterprise: str, keyword_type: str = "name", *, max_peers: int = 2, dry_run: bool = False
) -> List[Dict[str, Any]]:
    """Auto-discover same-track competitors with metadata (empty on dry-run or unavailable MCP)."""
    if dry_run:
        return []
    return asyncio.run(_discover_peers_detailed_async(enterprise, keyword_type, max_peers=max_peers))


def discover_peers(enterprise: str, keyword_type: str = "name", *, max_peers: int = 3, dry_run: bool = False) -> List[str]:
    """Optional peer discovery returning enterprise names (backward-compatible wrapper)."""
    return [p["enterprise"] for p in discover_peers_detailed(enterprise, keyword_type, max_peers=max_peers, dry_run=dry_run)]


def collect_peer_profiles(
    peers: List[str],
    keyword_type: str,
    *,
    dry_run: bool,
    skills_root: str,
    detail_max_pages: Optional[int] = None,
) -> List[tuple[str, Dict[str, Any]]]:
    """Collect multi-domain normalized profiles for each requested competitor (max 4)."""
    out: List[tuple[str, Dict[str, Any]]] = []
    for comp in peers[:4]:
        cname = str(comp or "").strip()
        if not cname:
            continue
        try:
            data = collect_direct(
                cname,
                keyword_type,
                dry_run=dry_run,
                skills_root=skills_root,
                detail_max_pages=detail_max_pages,
            )
        except Exception:
            data = {"_meta": {"enterprise": cname, "resolved": {"enterprise": cname, "resolved": False}}}
        out.append((cname, data))
    return out
