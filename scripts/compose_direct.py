#!/usr/bin/env python3
"""Evidence-first single-enterprise competitive baseline without rankings."""

from __future__ import annotations
import datetime as dt
from pathlib import Path
import runpy
import json
from typing import Any, Dict, List, Mapping, Optional, Sequence
import mcp_orchestration as orch
from competitor_benchmark import build_competitor_benchmark_model
from comp_hygiene import clean_peer_list, clean_raw_domain_data, audit_benchmark_entities
from comp_forensics import build_comp_forensics
from comp_conclusions import synthesize_comp_conclusions
from comp_cross_probe import analyze_precollected_bidding_overlap, probe_competitor_links_and_clashes


repair_fusion_caliber = runpy.run_path(str(Path(__file__).with_name("fusion_evidence.py")))["repair_fusion_caliber"]

REPORT_TYPE = "competitive_analysis_direct"
BANNER = "企业竞争比较与风险分析"
SERVERS = [
    "enterprise-mcp-server",
    "enterprise-operation-mcp-server",
    "enterprise-risk-mcp-server",
    "patent-mcp-server",
    "trademark-mcp-server",
    "bidding-mcp-server",
    "news-mcp-server",
    "qualification-mcp-server",
    "recruitment-mcp-server",
]
PRODUCTS = [
    "企业工商与股权信息",
    "经营体量与上榜榜单",
    "专利结构统计",
    "45类商标与品牌防护",
    "招投标与终端甲方明细",
    "资质证书与权威认定",
    "招聘岗位与薪酬动能",
    "司法与行政风险",
    "舆情情感统计",
]
DOMAINS = [
    ("enterprise", "主体与工商基础"),
    ("patent", "专利事实"),
    ("trademark", "商标与45类防护"),
    ("bidding", "招投标与终端客户"),
    ("operation", "经营与行业榜单"),
    ("qualification", "资质证书与权威认定"),
    ("recruitment", "人才招聘动能"),
    ("risk_dual_track", "司法与行政风险"),
    ("news", "舆情统计"),
]


def _effective(v: Any) -> bool:
    if v in (None, "", "-", [], {}):
        return False
    if isinstance(v, dict):
        return any(_effective(x) for x in v.values())
    if isinstance(v, list):
        return any(_effective(x) for x in v)
    return True


def _int(v: Any):
    try:
        return int(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return None


def _base(data: Mapping[str, Any]) -> Dict[str, Any]:
    ent = data.get("enterprise") or {}
    return dict(ent.get("base") or data.get("base") or {})


def _identity(data: Mapping[str, Any], requested: str) -> tuple[str, bool, str]:
    meta = data.get("_meta") or {}
    resolved = meta.get("resolved") or {}
    canon = str(resolved.get("enterprise") or requested).strip()
    base = _base(data)
    name = str(base.get("企业名称") or base.get("name") or "").strip()
    code = str(
        base.get("统一社会信用代码") or base.get("socialCreditCode") or ""
    ).strip()
    confirmed = (
        name not in ("", "-")
        and (name == canon or name == requested)
        and code not in ("", "-")
    )
    reason = (
        "工商基础信息中的企业名称和统一社会信用代码已返回"
        if confirmed
        else "工商基础信息未返回可核验企业名称及统一社会信用代码"
    )
    return (name if confirmed else canon), confirmed, reason


def _section(
    sections: List[Dict[str, Any]],
    core: Dict[str, Any],
    key: str,
    title: str,
    body: Any,
) -> None:
    if _effective(body):
        sections.append({"key": key, "title": title, "kind": "kv"})
        core[key] = body


def _patent_total(p: Mapping[str, Any]):
    direct = _int(p.get("patentCount"))
    if direct is not None:
        return direct
    vals = [
        _int(p.get(k))
        for k in (
            "inventionAppPatentCount",
            "inventionLicPatentCount",
            "utilityModelPatentCount",
            "appearanceDesignPatentCount",
        )
    ]
    known = [v for v in vals if v is not None]
    return sum(known) if known else None


_FIELD_LABELS = {
    "staff": "人员规模",
    "turnover": "年营业额",
    "subjectMatter": "标的",
    "count": "数量",
    "percent": "占比",
    "area": "区域",
    "range": "金额区间",
    "year": "年份",
    "month": "月份",
    "negative": "负面",
    "neutral": "中立",
    "positive": "正面",
    "unknown": "未知",
    "inventionAppPatentCount": "发明申请",
    "inventionLicPatentCount": "发明授权",
    "utilityModelPatentCount": "实用新型",
    "appearanceDesignPatentCount": "外观设计",
    "patentDivAppLegal": "法律状态",
    "patentCount": "数量",
    "title": "标题",
    "publishDate": "发布日期",
    "infoType": "公告类型",
    "projectRegion": "项目区域",
    "province": "省份",
    "city": "城市",
    "district": "区县",
    "subjectMatterList": "标的",
    "purchasingBidderList": "相关方",
    "role": "角色",
    "name": "名称",
}


_ORGANIZED_KEYS = {
    "patent": (
        "专利总数",
        "发明申请",
        "发明授权",
        "实用新型",
        "外观设计",
        "专利申请年度趋势",
        "专利公开年度趋势",
        "专利法律状态",
    ),
    "trademark": (
        "商标总数",
        "有效商标数",
        "无效商标数",
        "本年新增",
        "45类覆盖数",
        "商标类别",
        "商标状态",
        "状态统计",
        "申请年度趋势",
        "注册年度趋势",
        "类型统计",
    ),
    "bidding": (
        "中标标的分布",
        "中标区域分布",
        "中标金额分布",
        "中标趋势",
        "累计中标统计",
        "招投标明细",
        "招投标记录总量",
    ),
    "news": ("情感分布", "月度情感趋势"),
    "operation": ("人员规模", "年营业额", "融资轮次", "融资记录", "上榜总数", "上榜记录"),
    "qualification": ("证书数量", "近一年获证数", "企业资质认定数", "国家级认定数", "省级认定数", "代表权威资质"),
    "recruitment": ("在招岗位数", "近三月岗位数", "平均薪资", "招聘城市数", "热门岗位关键词"),
}


def _num_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.2f}".rstrip("0").rstrip(".")
    return str(v)


def _one_line(value: Any) -> str:
    """Readable text for nested upstream values; retains every item."""
    if isinstance(value, dict):
        if {"subjectMatter", "count"} <= set(value):
            pct = value.get("percent")
            pct_text = f"，占比 {_num_text(pct)}%" if pct is not None else ""
            return f"{value.get('subjectMatter')} {value.get('count')} 条{pct_text}"
        if {"area", "count"} <= set(value):
            return f"{value.get('area')} {value.get('count')} 条"
        if {"range", "count"} <= set(value):
            pct = value.get("percent")
            pct_text = f"，占比 {_num_text(pct)}%" if pct is not None else ""
            return f"{value.get('range')} {value.get('count')} 条{pct_text}"
        if {"year", "count"} <= set(value):
            return f"{value.get('year')} 年 {value.get('count')} 条"
        if "patentDivAppLegal" in value:
            return (
                f"{value.get('patentDivAppLegal')} "
                f"{value.get('patentCount', 0)} 条"
            )
        if "month" in value and isinstance(value.get("stats"), dict):
            stats = value["stats"]
            return (
                f"{value.get('month')} 负面 {stats.get('negative', 0)} / "
                f"正面 {stats.get('positive', 0)}"
            )
        if any(k in value for k in ("biddingId", "purchasingBidderList", "subjectMatterList")) and (
            value.get("title") or value.get("infoType")
        ):
            date_s = str(value.get("publishDate") or "").strip()[:10]
            itype = str(value.get("infoType") or "").strip()
            title = str(value.get("title") or "").strip()
            reg = value.get("projectRegion")
            reg_s = ""
            if isinstance(reg, dict):
                reg_s = "".join(str(reg.get(k) or "").strip() for k in ("province", "city", "district"))
            elif isinstance(reg, str):
                reg_s = reg.strip()
            matters = value.get("subjectMatterList")
            if isinstance(matters, (list, tuple)):
                mat_s = "、".join(str(x).strip() for x in matters if str(x).strip())
            else:
                mat_s = str(matters or "").strip()
            parties_raw = value.get("purchasingBidderList") or []
            party_parts: List[str] = []
            if isinstance(parties_raw, (list, tuple)):
                for p in parties_raw[:4]:
                    if isinstance(p, dict):
                        pn = str(p.get("name") or "").strip()
                        pr = str(p.get("role") or "").strip()
                        if pn:
                            party_parts.append(f"{pn}[{pr}]" if pr else pn)
                    elif p:
                        party_parts.append(str(p).strip())
            meta_bits = [
                b
                for b in (
                    reg_s,
                    f"标的：{mat_s}" if mat_s else "",
                    f"相关方：{'、'.join(party_parts)}" if party_parts else "",
                )
                if b
            ]
            prefix = " ".join(x for x in (date_s, f"[{itype}]" if itype else "") if x)
            core_t = f"{prefix} {title}".strip() if prefix else title
            return f"{core_t}（{'；'.join(meta_bits)}）" if meta_bits else (core_t or "-")
        if "year" in value and any(str(k).endswith("Count") for k in value):
            parts = [
                f"{_FIELD_LABELS.get(str(k), k)} {_num_text(v)}"
                for k, v in value.items()
                if v not in (None, "", "-") and k != "year"
            ]
            return f"{value.get('year')} 年：" + "、".join(parts)
        parts = []
        for key, item in value.items():
            if item in (None, "", "-", [], {}) or str(key) in ("biddingId", "nameId", "entityId"):
                continue
            parts.append(f"{_FIELD_LABELS.get(str(key), key)} {_one_line(item)}")
        return "；".join(parts)
    if isinstance(value, (list, tuple)):
        if all(not isinstance(x, (dict, list, tuple)) for x in value):
            return "、".join(_num_text(x) for x in value if x not in (None, "", "-"))
        return "；".join(_one_line(x) for x in value if x not in (None, "", "-"))
    return _num_text(value)


def _organized_core(core: Mapping[str, Any]) -> Dict[str, Any]:
    """Replace raw nested payloads with readable Chinese field/value text."""
    out = dict(core)
    patent = core.get("patent")
    if isinstance(patent, dict) and not any(
        k in patent for k in _ORGANIZED_KEYS["patent"]
    ):
        organized = {
            "专利总数": patent.get("patentCount"),
            "发明申请": patent.get("inventionAppPatentCount"),
            "发明授权": patent.get("inventionLicPatentCount"),
            "实用新型": patent.get("utilityModelPatentCount"),
            "外观设计": patent.get("appearanceDesignPatentCount"),
            "专利申请年度趋势": _one_line(patent.get("patentTypeAppTimeStat")),
            "专利公开年度趋势": _one_line(patent.get("patentTypePubTimeStat")),
            "专利法律状态": _one_line(patent.get("patentDivAppLegalStat")),
        }
        out["patent"] = {k: v for k, v in organized.items() if v not in (None, "", "-", [], {})}
    tm = core.get("trademark")
    if isinstance(tm, dict) and not any(
        k in tm for k in _ORGANIZED_KEYS["trademark"]
    ):
        organized = {
            "商标总数": tm.get("tmCount"),
            "有效商标数": tm.get("tmValidNumber"),
            "无效商标数": tm.get("tmInvalidNumber"),
            "本年新增": tm.get("tmNumberThisYear"),
            "45类覆盖数": tm.get("tmClassCount"),
            "商标类别": _one_line(tm.get("tmTypeList")),
            "商标状态": _one_line(tm.get("tmStatusList")),
            "状态统计": _one_line(tm.get("tmStatusStat")),
            "申请年度趋势": _one_line(tm.get("tmAppTimeStat")),
            "注册年度趋势": _one_line(tm.get("tmRegTimeStat")),
            "类型统计": _one_line(tm.get("tmTypeStats")),
        }
        out["trademark"] = {k: v for k, v in organized.items() if v not in (None, "", "-", [], {})}
    bid = core.get("bidding")
    if isinstance(bid, dict) and not any(
        k in bid for k in _ORGANIZED_KEYS["bidding"]
    ):
        organized = {
            "中标标的分布": _one_line(bid.get("winbidStatList")),
            "中标区域分布": _one_line(bid.get("winbidAreaStat")),
            "中标金额分布": _one_line(bid.get("winbidAmountStatList")),
            "中标趋势": _one_line(bid.get("winbidTrend")),
            "累计中标统计": bid.get("winbid_total"),
            "招投标明细": _one_line((bid.get("bidding_info") or [])[:20]),
            "招投标记录总量": bid.get("bidding_total"),
        }
        out["bidding"] = {k: v for k, v in organized.items() if v not in (None, "", "-", [], {})}
    news = core.get("news")
    if isinstance(news, dict) and not any(
        k in news for k in _ORGANIZED_KEYS["news"]
    ):
        organized = {
            "情感分布": _one_line(news.get("newsSentimentStats")),
            "月度情感趋势": _one_line(news.get("newsSentimentTrend")),
        }
        out["news"] = {k: v for k, v in organized.items() if v not in (None, "", "-", [], {})}
    op = core.get("operation")
    if isinstance(op, dict) and not any(
        k in op for k in _ORGANIZED_KEYS["operation"]
    ):
        scale = op.get("scale") if isinstance(op.get("scale"), dict) else {}
        organized = {
            "人员规模": scale.get("staff"),
            "年营业额": scale.get("turnover"),
            "融资轮次": op.get("financing_count"),
            "融资记录": _one_line(op.get("financing_list")),
            "上榜总数": op.get("rankings_total"),
            "上榜记录": _one_line((op.get("rankings") or [])[:15]),
        }
        out["operation"] = {k: v for k, v in organized.items() if v not in (None, "", "-", [], {})}
    qual = core.get("qualification")
    if isinstance(qual, dict) and not any(
        k in qual for k in _ORGANIZED_KEYS["qualification"]
    ):
        organized = {
            "证书数量": qual.get("certificateCount"),
            "近一年获证数": qual.get("certNumberThisYear"),
            "荣誉资质数": qual.get("honorCount"),
            "企业资质数": qual.get("enterpriseCount"),
            "行政许可数": qual.get("licenseCount"),
            "高新企业认证数": qual.get("highTechCount"),
            "企业资质认定数": qual.get("enterpriseQualTotal"),
            "国家级认定数": qual.get("nationalQualCount"),
            "省级认定数": qual.get("provincialQualCount"),
            "代表权威资质": _one_line(qual.get("qualHighlights")),
        }
        out["qualification"] = {k: v for k, v in organized.items() if v not in (None, "", "-", [], {})}
    rec = core.get("recruitment")
    if isinstance(rec, dict) and not any(
        k in rec for k in _ORGANIZED_KEYS["recruitment"]
    ):
        organized = {
            "在招岗位数": rec.get("current_jobs"),
            "近三月岗位数": rec.get("recent_3m_jobs"),
            "平均薪资": rec.get("avg_salary"),
            "招聘城市数": rec.get("cities_count"),
            "热门岗位关键词": _one_line(rec.get("position_keywords")),
        }
        out["recruitment"] = {k: v for k, v in organized.items() if v not in (None, "", "-", [], {})}
    return out


def _quality_nonempty(value: Any) -> bool:
    """0/False are real values; only None/''/[]/{} count as empty."""
    if value is None or value == "":
        return False
    if isinstance(value, dict):
        return any(_quality_nonempty(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_quality_nonempty(v) for v in value)
    return True


def _refresh_quality_report(report: Dict[str, Any]) -> None:
    data_source = report.get("data_source")
    core = report.get("core_analysis")
    if not isinstance(data_source, dict) or not isinstance(core, dict):
        return
    sections = core.get("sections")
    if not isinstance(sections, list):
        return
    declared = [s for s in sections if isinstance(s, dict)]
    populated = sum(
        1 for section in declared if _quality_nonempty(core.get(section.get("key")))
    )
    quality = data_source.get("quality_report")
    if not isinstance(quality, dict):
        quality = {}
    # The composer declares every section it attempted before empty bodies are
    # dropped. Keep that declared total so a review pass cannot turn missing
    # dimensions into a false 100% coverage; grow it only when a section was
    # added, and fall back to the current count for foreign payloads.
    try:
        previous_total = int(quality.get("total_sections") or 0)
    except (TypeError, ValueError):
        previous_total = 0
    total = max(len(declared), populated, previous_total)
    quality["total_sections"] = total
    quality["populated_sections"] = populated
    quality["empty_sections"] = max(0, total - populated)
    quality["coverage_pct"] = round(populated / total * 100) if total else 0
    data_source["quality_report"] = quality


def apply_content_review(
    report: Mapping[str, Any], calls: Any = None
) -> Dict[str, Any]:
    """Offline content normalization for an existing competitive-analysis report."""
    reviewed = json.loads(json.dumps(report, ensure_ascii=False))
    core = reviewed.get("core_analysis")
    if isinstance(core, dict):
        sections = core.get("sections")
        organized = _organized_core({k: v for k, v in core.items() if k != "sections"})
        if isinstance(sections, list):
            organized["sections"] = sections
        reviewed["core_analysis"] = organized
    # Patent label: direct patentCount is a total, not merely a type sum.
    patent = (reviewed.get("core_analysis") or {}).get("patent") or {}
    for metric in reviewed.get("metrics") or []:
        if metric.get("label") == "专利类型统计合计" and patent.get("专利总数") is not None:
            metric["label"] = "专利总数"
            metric["hint"] = "上游 patentCount 总数；不代表质量或领先"
    subject = reviewed.get("subject") or {}
    if subject.get("resolved") is False:
        caveat = "主体未确认，仅为同名检索线索，不归属该主体"
        for metric in reviewed.get("metrics") or []:
            if caveat not in str(metric.get("hint") or ""):
                metric["hint"] = f"{metric.get('hint') or ''}（{caveat}）"
            if metric.get("label") == "招投标记录总量" and str(metric.get("value")) == "0":
                metric["hint"] = (
                    "接口明确返回 0 条；主体未确认，仅作检索线索，"
                    "不视为该主体无市场活动"
                )
        for insight in reviewed.get("insights") or []:
            interpretation = str(insight.get("interpretation") or "")
            if caveat not in interpretation:
                updated = interpretation + f" {caveat}，不能据此归属该主体。"
                insight["interpretation"] = updated
                if isinstance(reviewed.get("executive_summary"), list):
                    reviewed["executive_summary"] = [
                        str(item).replace(interpretation, updated)
                        for item in reviewed["executive_summary"]
                    ]
    caliber = reviewed.get("caliber")
    if isinstance(caliber, dict):
        note = "字段已整理为中文可读文本，数值逐项保留，未新增推断。"
        if note not in str(caliber.get("limit") or ""):
            caliber["limit"] = str(caliber.get("limit") or "") + note
    _refresh_quality_report(reviewed)
    return reviewed


def build_direct_payload(
    enterprise: str,
    keyword_type: str,
    *,
    dry_run: bool,
    skills_root: str,
    max_pages: Optional[int] = None,
    calls: Any = None,
    competitors: Optional[Sequence[str]] = None,
    discover_peers: bool = False,
    auto_peers: int = 0,
    deep_probe: bool = False,
    probe_top: int = 10,
) -> Dict[str, Any]:
    data = orch.collect_direct(
        enterprise, keyword_type, dry_run=dry_run, skills_root=skills_root,
        detail_max_pages=max_pages,
    )
    data, raw_list_stats = clean_raw_domain_data(data)
    meta = data.get("_meta") or {}
    evidence = calls
    if evidence is None:
        evidence = data.get("calls")
    if evidence is None:
        evidence = meta.get("calls")
    errors = meta.get("errors") or {}
    canon, confirmed, reason = _identity(data, enterprise)
    primary_raw_bids = list((data.get("bidding") or {}).get("bidding_info") or [])
    primary_risk_dual = dict(data.get("risk_dual_track") or {})
    sections: List[Dict[str, Any]] = []
    core: Dict[str, Any] = {}
    for key, title in (
        ("enterprise", "主体与工商基础"),
        ("patent", "专利事实"),
        ("trademark", "商标与45类防护"),
        ("bidding", "招投标与终端客户"),
        ("operation", "经营与行业榜单"),
        ("qualification", "资质证书与权威认定"),
        ("recruitment", "人才招聘动能"),
        ("risk_dual_track", "司法与行政风险"),
        ("news", "舆情情感统计"),
    ):
        _section(
            sections,
            core,
            key,
            title,
            _base(data) if key == "enterprise" else data.get(key),
        )
    patent = data.get("patent") or {}
    tm = data.get("trademark") or {}
    bid = data.get("bidding") or {}
    qual = data.get("qualification") or {}
    news = data.get("news") or {}
    rec = data.get("recruitment") or {}
    metrics = []
    insights = []
    records = []
    pt = _patent_total(patent)
    tmn = _int(tm.get("tmCount"))
    valid_tm = _int(tm.get("tmValidNumber"))
    tm_cls = _int(tm.get("tmClassCount"))
    cert = _int(qual.get("certificateCount"))
    recent_cert = _int(qual.get("certNumberThisYear"))
    bid_total = _int(bid.get("bidding_total"))
    winbid_total = _int(bid.get("winbid_total"))
    rec_jobs = _int(rec.get("current_jobs"))
    for label, value, hint in (
        ("专利类型统计合计", pt, "由已返回专利类型字段合计；不代表质量或领先"),
        ("商标总数", tmn, "商标数量事实"),
        ("有效商标数", valid_tm, "接口有效状态统计"),
        ("45类商标覆盖数", f"{tm_cls}/45" if tm_cls is not None else None, "覆盖国际商标分类数（满分45类）"),
        ("资质证书数", cert, "证书概况数量"),
        ("近一年获证数", recent_cert, "证书接口年度口径"),
        ("招投标记录总量", bid_total, "公开招投标活动记录（含采购与中标角色）"),
        ("累计中标统计", winbid_total, "中标统计年度趋势合计"),
        ("在招岗位数", rec_jobs, "当前活跃招聘岗位规模"),
    ):
        if value is not None:
            metrics.append({"label": label, "value": str(value), "hint": hint})
    sentiment = news.get("newsSentimentStats") or {}
    neg = _int(sentiment.get("negative"))
    total = sum(
        _int(sentiment.get(k)) or 0
        for k in ("negative", "neutral", "positive", "unknown")
    )
    if total:
        metrics.append(
            {
                "label": "舆情统计总量",
                "value": str(total),
                "hint": "接口情感分类合计，不是竞争分",
            }
        )
    if neg is not None:
        metrics.append(
            {
                "label": "负面舆情统计",
                "value": str(neg),
                "hint": "需人工复核样本，不作法律定性",
            }
        )
    if pt is not None and tmn is not None:
        insights.append(
            {
                "feature": "专利与商标并存事实",
                "evidence": f"专利类型统计合计 {pt}，商标 {tmn}（其中有效 {valid_tm if valid_tm is not None else '未知'}）。",
                "interpretation": "说明知识产权两类公开记录均存在；未提供同业分母、专利质量和权利人逐项核验，不能称领先或形成排名。",
            }
        )
    if pt is not None and bid_total is not None:
        insights.append(
            {
                "feature": "创新记录与市场活动并存",
                "evidence": f"专利类型统计合计 {pt}，招投标记录 {bid_total}。",
                "interpretation": "两个独立域均有公开活动；不能据此归因商业化收入、履约质量或市场份额。",
            }
        )
    if neg is not None and neg > 0:
        insights.append(
            {
                "feature": "负面舆情提示",
                "evidence": f"情感统计中负面 {neg} 条，总量 {total} 条。",
                "interpretation": "竞争基准必须保留该风险线索；需复核时间、样本相关性，不能用正面声量抵消。",
            }
        )
    for m in metrics[:8]:
        records.append({"维度": m["label"], "关键记录": f"{m['value']}（{m['hint']}）"})
    missing = [
        title
        for key, title in DOMAINS
        if not _effective(_base(data) if key == "enterprise" else data.get(key))
    ]
    if not confirmed:
        missing.insert(0, "主体工商确认")
    verdict = {
        "level": "单企业基准事实可用" if confirmed else "数据不足",
        "recommendation": "用于人工对标准备" if confirmed else "先确认主体",
        "summary": (
            "本报告只给出单企业客观基准事实，不生成竞争总分、域分、领先性、排名或市场份额结论。"
            if confirmed
            else "主体未通过工商名称和统一社会信用代码确认，不形成竞争判断。"
        ),
        "blockers": [],
        "key_concerns": ([f"负面舆情统计 {neg} 条"] if neg else [])
        + [f"缺口：{x}" for x in missing],
        "specialty_average": None,
    }
    total_sections = len(DOMAINS)
    populated = len(sections)
    abstract = f"本报告整理「{canon}」的单企业竞争基准事实。" + str(verdict["summary"])
    report = {
        "report_type": REPORT_TYPE,
        "title": f"{canon} 企业竞争基准画像",
        "banner": BANNER,
        "subject": {
            "enterprise": canon,
            "match_raw": enterprise,
            "keywordType": keyword_type,
            "resolved": confirmed,
            "resolve_reason": reason,
        },
        "abstract": abstract,
        "summary": abstract,
        "executive_summary": [verdict["summary"]]
        + [x["interpretation"] for x in insights[:4]],
        "verdict": verdict,
        "specialty_scores": {"items": [], "average": None, "rating_eligible": False},
        "metrics": metrics,
        "caliber": {
            "match_target": canon,
            "match_type": "单企业竞争基准（非多企业横向对比）",
            "data_scope": f"有效覆盖 {populated}/{total_sections} 个主题域；生成时间 {dt.datetime.now().astimezone().isoformat(timespec='seconds')}",
            "products": PRODUCTS,
            "limit": "无可比企业和行业分母，不作排名、领先性、市场份额、收入归因或履约质量结论。缺口："
            + "；".join(missing),
        },
        "core_analysis": {**core, "sections": sections},
        "risk_dual_track": primary_risk_dual,
        "representative_records": records,
        "insights": insights,
        "data_source": {
            "mcp_server": f"{len(SERVERS)} MCP",
            "mcp_servers": SERVERS,
            "mode": "live_mcp" if meta.get("source") == "live" else "cached_reports",
            "dry_run": dry_run,
            "generated_at": dt.datetime.now()
            .astimezone()
            .isoformat(timespec="seconds"),
            "quality_report": {
                "total_sections": total_sections,
                "populated_sections": populated,
                "empty_sections": total_sections - populated,
                "coverage_pct": round(populated / total_sections * 100),
            },
            "tool_errors": list(errors),
            "products": [{"name": p} for p in PRODUCTS],
        },
    }
    if meta.get("source") == "live":
        from common import attach_pagination

        report = attach_pagination(report, meta.get("pagination_payloads") or {})
        call_usage = meta.get("call_usage")
        if isinstance(call_usage, dict) and call_usage:
            report["data_source"]["call_usage"] = call_usage
        pending_sources = meta.get("billing_unconfirmed_sources")
        if pending_sources:
            report["data_source"]["billing_status"] = "unconfirmed"
            report["data_source"]["billing_unconfirmed_sources"] = pending_sources
            report["caliber"]["limit"] += "部分来源的查询计费状态待确认，已保留取得的记录。"
        if max_pages is not None:
            report["caliber"]["limit"] += f"每项明细最多采集 {max_pages} 页。"
        report["caliber"]["limit"] += "各项明细的采集量及披露总量见分页统计。招投标每页最多 50 条，企业榜单和资质认定每页最多 10 条。"
        for note in (meta.get("schema_limited") or {}).values():
            report["caliber"]["limit"] += note
    reviewed = apply_content_review(report, evidence)
    comp_list, peer_audit = clean_peer_list(canon, list(competitors or []), max_peers=4)
    auto_peers_discovered: List[Dict[str, Any]] = []
    want_auto = max(0, min(4, int(auto_peers or 0)))
    if want_auto == 0 and discover_peers and not comp_list:
        want_auto = 3
    if want_auto > 0 and len(comp_list) < 4:
        need_n = min(4 - len(comp_list), want_auto)
        if dry_run:
            auto_peers_discovered = [
                {
                    "enterprise": f"同赛道对标样例企业{i}有限公司",
                    "project_name": f"同赛道样例项目{i}",
                    "financing_series": "上市" if i == 1 else "C轮",
                    "intro": "离线演练模式自动生成的同赛道对标样例主体。",
                }
                for i in range(1, need_n + 1)
            ]
        else:
            auto_peers_discovered = orch.discover_peers_detailed(
                canon, keyword_type, max_peers=need_n, dry_run=False
            )
        merged_req = list(comp_list) + [p["enterprise"] for p in auto_peers_discovered if p.get("enterprise")]
        comp_list, peer_audit = clean_peer_list(canon, merged_req, max_peers=4)

    peer_profiles: Optional[List[tuple[str, Any]]] = None
    precollected_bids: Dict[str, List[Dict[str, Any]]] = {canon: primary_raw_bids}
    if comp_list and not dry_run:
        raw_peers = orch.collect_peer_profiles(
            comp_list, keyword_type, dry_run=False, skills_root=skills_root, detail_max_pages=max_pages
        )
        peer_items: List[tuple[str, Any]] = []
        if isinstance(raw_peers, Mapping):
            peer_items = list(raw_peers.items())
        elif isinstance(raw_peers, (list, tuple)):
            for entry in raw_peers:
                if isinstance(entry, (list, tuple)) and len(entry) == 2:
                    peer_items.append((str(entry[0]), entry[1]))
        if peer_items:
            peer_profiles = []
            for pname, pdata in peer_items:
                if isinstance(pdata, Mapping):
                    cleaned_p, p_stats = clean_raw_domain_data(pdata)
                    raw_list_stats["raw_rows"] += p_stats["raw_rows"]
                    raw_list_stats["removed_rows"] += p_stats["removed_rows"]
                    raw_list_stats["clean_rows"] += p_stats["clean_rows"]
                    peer_canon = str(((cleaned_p.get("enterprise") or {}).get("base") or {}).get("企业名称") or pname).strip()
                    precollected_bids[peer_canon] = list((cleaned_p.get("bidding") or {}).get("bidding_info") or [])
                    peer_profiles.append((pname, cleaned_p))
                else:
                    peer_profiles.append((pname, pdata))
    bench = build_competitor_benchmark_model(
        reviewed,
        peer_profiles=peer_profiles,
        competitors_requested=comp_list,
        auto_peers_discovered=auto_peers_discovered,
        dry_run=dry_run,
    )
    reviewed.setdefault("core_analysis", {})["competitor_benchmark"] = bench

    # Wire multi-entity Dual-Track Risk onto top-level payload["risk_dual_track"]
    entities_list = list(bench.get("entities") or [])
    by_entity_risk = {
        str(e.get("name")): dict(e.get("risk_dual_track") or {})
        for e in entities_list
        if e.get("name") and isinstance(e.get("risk_dual_track"), Mapping) and (
            (e["risk_dual_track"].get("current_items") or e["risk_dual_track"].get("historical_items") or e["risk_dual_track"].get("verdict"))
        )
    }
    primary_rd = dict(entities_list[0].get("risk_dual_track") or primary_risk_dual) if entities_list else primary_risk_dual
    if primary_rd or by_entity_risk:
        rd_payload = dict(primary_rd)
        rd_payload["by_entity"] = by_entity_risk
        reviewed["risk_dual_track"] = rd_payload

    probe_res: Optional[Dict[str, Any]] = None
    bidding_ov: Optional[Dict[str, Any]] = None
    entity_names = list(bench.get("entity_names") or [])
    if (not dry_run) and len(entity_names) >= 2:
        if deep_probe and probe_top > 0:
            probe_res = probe_competitor_links_and_clashes(
                entity_names, max_entities=probe_top, precollected_bids=precollected_bids
            )
            bidding_ov = probe_res.get("bidding_overlap")
        else:
            bidding_ov = analyze_precollected_bidding_overlap(precollected_bids)
    forensics = build_comp_forensics(
        bench,
        probe_result=probe_res,
        bidding_overlap=bidding_ov,
        dry_run=dry_run,
        deep_probe_enabled=bool(deep_probe),
    )
    reviewed["core_analysis"]["comp_forensics"] = forensics
    agencies_filtered = int((forensics.get("bidding_overlap") or {}).get("agencies_filtered_total") or 0)
    data_hygiene = audit_benchmark_entities(
        entities_list,
        peer_audit=peer_audit,
        raw_list_stats=raw_list_stats,
        agencies_filtered=agencies_filtered,
    )
    reviewed.setdefault("data_source", {})["data_hygiene"] = data_hygiene
    reviewed["data_source"]["enabled_modules"] = {
        "deep_probe_enabled": bool(deep_probe),
        "auto_peers_count": len(auto_peers_discovered),
    }

    # Align title/verdict/caliber cleanly when operating in 1 vs N multi_benchmark mode
    if bench.get("mode") == "multi_benchmark" and len(entity_names) >= 2:
        peers_only = entity_names[1:]
        reviewed["title"] = f"{canon} 竞争对手比较分析（对比 {len(peers_only)} 家）"
        reviewed["verdict"]["level"] = f"对比 {len(peers_only)} 家企业的公开记录"
        reviewed["verdict"]["recommendation"] = "核查差异较大的指标、共同采购单位和近期风险事项"
        reviewed["verdict"]["summary"] = (
            f"已完成「{canon}」与 {'、'.join(peers_only)} 的九类公开记录比较，另列近期风险、历史记录及共同采购单位。"
        )
        reviewed["caliber"]["match_type"] = (
            f"1 vs {len(peers_only)} 多主体同口径横向对标"
            + (f"（含自动发现同赛道竞品 {len(auto_peers_discovered)} 家）" if auto_peers_discovered else "")
        )
        reviewed["caliber"]["data_scope"] = (
            f"分析主企业「{canon}」及 {len(peers_only)} 家对标竞品（{'、'.join(peers_only)}），"
            f"覆盖 {populated}/{total_sections} 个业务主题域；生成时间 {reviewed['data_source']['generated_at']}"
        )
        reviewed["caliber"]["limit"] = (
            "横向对标与雷达相对刻度严格限定于本次纳入样本池内部，不构成全行业绝对排名或营收归因；"
            "缺失指标标为「-」。负面舆情与近12个月新增风险分别列示。"
            + (f"本次已自动剥离招标代理机构记录 {agencies_filtered} 条次，确保重合甲方统计仅反映真实终端采购单位。" if agencies_filtered else "")
        )

    result = synthesize_comp_conclusions(reviewed)
    repair_fusion_caliber(result)
    return result
