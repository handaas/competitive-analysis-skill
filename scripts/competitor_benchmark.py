#!/usr/bin/env python3
"""1 vs N Competitor Benchmark & Single-Baseline model for competitive-analysis-skill."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence


def _num(v: Any) -> Optional[float]:
    if v in (None, "", "-", "—", []):
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace(",", "").strip()
    m = re.search(r"(-?\d+(?:\.\d+)?)", s)
    if not m:
        return None
    num = float(m.group(1))
    if "亿" in s:
        return round(num * 10000.0, 2)  # 万元统一刻度
    return round(num, 2)


def _int_or_none(v: Any) -> Optional[int]:
    n = _num(v)
    return int(round(n)) if n is not None else None


def compute_derived_ratio(numerator: Any, denominator: Any) -> tuple[Optional[float], Optional[float], str]:
    """Compute derived structural ratio (%) from raw numeric counts.

    Follows AGENTS.md numerical discipline:
      - Missing numerator/denominator or denominator <= 0 -> (None, None, "-")
      - True zero numerator (0 / N, N > 0) -> (0.0, 0.0, "0%")
      - Positive derived ratio -> (raw_pct, round(raw_pct, 1), f"约 {raw_pct:.1f}%")
    """
    num = _num(numerator)
    den = _num(denominator)
    if num is None or den is None or den <= 0 or num < 0:
        return None, None, "-"
    if num == 0:
        return 0.0, 0.0, "0%"
    raw_pct = (num / den) * 100.0
    return raw_pct, round(raw_pct, 1), f"约 {raw_pct:.1f}%"


def attach_structural_ratios(profile: Dict[str, Any]) -> Dict[str, Any]:
    """Attach derived structural quality ratios alongside raw totals on an entity profile."""
    inv_raw, inv_num, inv_disp = compute_derived_ratio(profile.get("invention_lic"), profile.get("patent_total"))
    il = _num(profile.get("invention_lic"))
    ia = _num(profile.get("invention_app"))
    inv_comb = (il + ia) if (il is not None and ia is not None) else (il if il is not None else ia)
    inv_all_raw, inv_all_num, inv_all_disp = compute_derived_ratio(inv_comb, profile.get("patent_total"))
    tm_raw, tm_num, tm_disp = compute_derived_ratio(profile.get("tm_valid"), profile.get("tm_total"))
    cert_raw, cert_num, cert_disp = compute_derived_ratio(profile.get("cert_year"), profile.get("cert_total"))
    profile["inv_patent_ratio_raw"] = inv_raw
    profile["inv_patent_ratio_num"] = inv_num
    profile["inv_patent_ratio_display"] = inv_disp
    profile["inv_all_ratio_raw"] = inv_all_raw
    profile["inv_all_ratio_num"] = inv_all_num
    profile["inv_all_ratio_display"] = inv_all_disp
    profile["tm_valid_ratio_raw"] = tm_raw
    profile["tm_valid_ratio_num"] = tm_num
    profile["tm_valid_ratio_display"] = tm_disp
    profile["cert_active_ratio_raw"] = cert_raw
    profile["cert_active_ratio_num"] = cert_num
    profile["cert_active_ratio_display"] = cert_disp
    tm_cls = _int_or_none(profile.get("tm_class_count"))
    if tm_cls is not None:
        profile["tm_class_display"] = f"{tm_cls}/45 类" + ("（全类防护）" if tm_cls >= 45 else "")
    elif not profile.get("tm_class_display"):
        profile["tm_class_display"] = "-"
    sal = _num(profile.get("rec_avg_salary"))
    if sal is not None and sal > 0:
        profile["rec_avg_salary_display"] = f"{int(round(sal)):,} 元/月"
    elif not profile.get("rec_avg_salary_display"):
        profile["rec_avg_salary_display"] = "-"
    return profile


def _text(v: Any, limit: int = 0) -> str:
    if v is None:
        return "-"
    if isinstance(v, (dict, list)):
        s = json.dumps(v, ensure_ascii=False)
    else:
        s = str(v).strip()
    s = " ".join(s.split()) or "-"
    if limit and len(s) > limit:
        return s[: limit - 1].rstrip() + "…"
    return s


def _parse_sentiment_str(text: Any) -> Dict[str, Optional[int]]:
    out: Dict[str, Optional[int]] = {"positive": None, "neutral": None, "negative": None}
    if isinstance(text, dict):
        return {
            "positive": _int_or_none(text.get("positive") if text.get("positive") is not None else text.get("正面")),
            "neutral": _int_or_none(text.get("neutral") if text.get("neutral") is not None else text.get("中立")),
            "negative": _int_or_none(text.get("negative") if text.get("negative") is not None else text.get("负面")),
        }
    s = str(text or "")
    for label, key in (("正面", "positive"), ("中立", "neutral"), ("负面", "negative")):
        m = re.search(rf"{label}\s*[:：]?\s*(\d+)", s)
        if m:
            out[key] = int(m.group(1))
    return out


def _summarize_risk_dual(dual: Mapping[str, Any]) -> Dict[str, Any]:
    if not isinstance(dual, Mapping) or not (dual.get("verdict") or dual.get("current_items") or dual.get("historical_items")):
        return {
            "risk_dual_track": {},
            "risk_verdict": "-",
            "risk_current_items_count": None,
            "risk_historical_items_count": None,
            "risk_current_summary": "-",
            "risk_historical_summary": "-",
            "risk_enforcement_current": None,
            "risk_enforcement_historical": None,
            "risk_judgment_current": None,
            "risk_judgment_historical": None,
            "risk_hearing_current": None,
            "risk_penalty_current": None,
            "risk_anomaly_active": None,
        }
    cur_items = [x for x in (dual.get("current_items") or []) if isinstance(x, Mapping)]
    hist_items = [x for x in (dual.get("historical_items") or []) if isinstance(x, Mapping)]
    dims = dual.get("dimensions") if isinstance(dual.get("dimensions"), Mapping) else {}
    cur_txt = "；".join(str(x.get("label") or "") for x in cur_items[:4]) or "近12个月及当前存续无新增实质风险"
    hist_txt = "；".join(str(x.get("label") or "") for x in hist_items[:4]) or "未检出12个月前历史风险记录"
    return {
        "risk_dual_track": dict(dual),
        "risk_verdict": str(dual.get("verdict") or "-"),
        "risk_current_items_count": len(cur_items),
        "risk_historical_items_count": len(hist_items),
        "risk_current_summary": cur_txt,
        "risk_historical_summary": hist_txt,
        "risk_enforcement_current": int((dims.get("enforcement") or {}).get("current") or 0),
        "risk_enforcement_historical": int((dims.get("enforcement") or {}).get("historical") or 0),
        "risk_judgment_current": int((dims.get("judgments") or {}).get("current") or 0),
        "risk_judgment_historical": int((dims.get("judgments") or {}).get("historical") or 0),
        "risk_hearing_current": int((dims.get("court_hearings") or {}).get("current") or 0),
        "risk_penalty_current": int((dims.get("penalties") or {}).get("current") or 0),
        "risk_anomaly_active": int((dims.get("anomalies") or {}).get("active_in_list") or 0),
    }


def extract_entity_profile(
    name: str,
    raw_or_report: Mapping[str, Any],
    *,
    role: str = "competitor",
    source_tag: str = "实采",
) -> Dict[str, Any]:
    """Normalize either an `orch.collect_direct` dict or an assembled report dict."""
    if "core_analysis" in raw_or_report:
        core = raw_or_report.get("core_analysis") or {}
        subj = raw_or_report.get("subject") or {}
        ds = raw_or_report.get("data_source") or {}
        base = core.get("enterprise") or {}
        pat = core.get("patent") or {}
        tm = core.get("trademark") or {}
        bid = core.get("bidding") or {}
        op = core.get("operation") or {}
        qual = core.get("qualification") or {}
        news = core.get("news") or {}
        rec = core.get("recruitment") or {}
        risk_dual = raw_or_report.get("risk_dual_track") or core.get("risk_dual_track") or {}
        resolved = bool(subj.get("resolved"))
        canon = str(subj.get("enterprise") or name or "-").strip()
        cov = int((ds.get("quality_report") or {}).get("coverage_pct") or 0)
    else:
        meta = raw_or_report.get("_meta") or {}
        ent = raw_or_report.get("enterprise") or {}
        base = ent.get("base") or {}
        pat = raw_or_report.get("patent") or {}
        tm = raw_or_report.get("trademark") or {}
        bid = raw_or_report.get("bidding") or {}
        op = raw_or_report.get("operation") or {}
        qual = raw_or_report.get("qualification") or {}
        news = raw_or_report.get("news") or {}
        rec = raw_or_report.get("recruitment") or {}
        risk_dual = raw_or_report.get("risk_dual_track") or {}
        res_meta = meta.get("resolved") or {}
        resolved = bool(res_meta.get("resolved", bool(base.get("企业名称") and base.get("统一社会信用代码"))))
        canon = str(base.get("企业名称") or res_meta.get("enterprise") or name or "-").strip()
        cov_cnt = sum(
            1 for d in (base, pat, tm, bid, op, qual, news, rec, risk_dual)
            if isinstance(d, dict) and any(v not in (None, "", "-", [], {}) for v in d.values())
        )
        cov = round(cov_cnt / 9 * 100)

    scale = op.get("scale") if isinstance(op.get("scale"), dict) else {}
    staff_display = _text(op.get("人员规模") or scale.get("staff"))
    turnover_display = _text(op.get("年营业额") or scale.get("turnover"))
    fin_count = _int_or_none(op.get("融资轮次") if op.get("融资轮次") is not None else op.get("financing_count"))
    rankings_total = _int_or_none(op.get("上榜总数") if op.get("上榜总数") is not None else op.get("rankings_total"))
    rankings = op.get("上榜记录") or op.get("rankings")
    if rankings_total is not None:
        ranking_cnt = rankings_total
    elif isinstance(rankings, list):
        ranking_cnt = len(rankings)
    elif isinstance(rankings, str) and rankings not in ("", "-"):
        ranking_cnt = len(str(rankings).split("；"))
    else:
        ranking_cnt = None

    reg_cap_raw = base.get("注册资本")
    reg_cap_wan = _num(reg_cap_raw)
    paid_cap_raw = base.get("实缴资本")
    paid_cap_wan = _num(paid_cap_raw)

    patent_total = _int_or_none(pat.get("专利总数") if pat.get("专利总数") is not None else pat.get("patentCount"))
    inv_lic = _int_or_none(pat.get("发明授权") if pat.get("发明授权") is not None else pat.get("inventionLicPatentCount"))
    inv_app = _int_or_none(pat.get("发明申请") if pat.get("发明申请") is not None else pat.get("inventionAppPatentCount"))
    utility = _int_or_none(pat.get("实用新型") if pat.get("实用新型") is not None else pat.get("utilityModelPatentCount"))
    if patent_total is None:
        parts = [x for x in (inv_app, inv_lic, utility, _int_or_none(pat.get("外观设计") if pat.get("外观设计") is not None else pat.get("appearanceDesignPatentCount"))) if x is not None]
        if parts:
            patent_total = sum(parts)

    tm_total = _int_or_none(tm.get("商标总数") if tm.get("商标总数") is not None else tm.get("tmCount"))
    tm_valid = _int_or_none(tm.get("有效商标数") if tm.get("有效商标数") is not None else tm.get("tmValidNumber"))
    tm_year = _int_or_none(tm.get("本年新增") if tm.get("本年新增") is not None else tm.get("tmNumberThisYear"))
    tm_cls = _int_or_none(tm.get("45类覆盖数") if tm.get("45类覆盖数") is not None else tm.get("tmClassCount"))
    if tm_cls is None:
        tl = tm.get("tmTypeList") or tm.get("商标类别")
        if isinstance(tl, list) and tl:
            tm_cls = len(tl)
        elif isinstance(tl, str) and tl not in ("", "-"):
            tm_cls = len([x for x in re.split(r"[、；,]+", tl) if x.strip()])

    bid_total = _int_or_none(bid.get("招投标记录总量") if bid.get("招投标记录总量") is not None else bid.get("bidding_total"))
    winbid_total = _int_or_none(bid.get("累计中标统计") if bid.get("累计中标统计") is not None else bid.get("winbid_total"))
    cert_total = _int_or_none(qual.get("证书数量") if qual.get("证书数量") is not None else qual.get("certificateCount"))
    cert_year = _int_or_none(qual.get("近一年获证数") if qual.get("近一年获证数") is not None else qual.get("certNumberThisYear"))
    high_tech = _int_or_none(qual.get("高新企业认证数") if qual.get("高新企业认证数") is not None else qual.get("highTechCount"))
    ent_qual_total = _int_or_none(qual.get("企业资质认定数") if qual.get("企业资质认定数") is not None else qual.get("enterpriseQualTotal"))
    nat_qual_cnt = _int_or_none(qual.get("国家级认定数") if qual.get("国家级认定数") is not None else qual.get("nationalQualCount"))
    prov_qual_cnt = _int_or_none(qual.get("省级认定数") if qual.get("省级认定数") is not None else qual.get("provincialQualCount"))
    q_hl_raw = qual.get("代表权威资质") or qual.get("qualHighlights")
    if isinstance(q_hl_raw, list):
        qual_hl_disp = "、".join(str(x) for x in q_hl_raw[:4] if str(x).strip()) or "-"
    else:
        qual_hl_disp = _text(q_hl_raw)

    # Recruitment
    rec_cur = _int_or_none(rec.get("在招岗位数") if rec.get("在招岗位数") is not None else rec.get("current_jobs"))
    rec_3m = _int_or_none(rec.get("近三月岗位数") if rec.get("近三月岗位数") is not None else rec.get("recent_3m_jobs"))
    rec_sal = _num(rec.get("平均薪资") if rec.get("平均薪资") is not None else rec.get("avg_salary"))
    rec_cities = _int_or_none(rec.get("招聘城市数") if rec.get("招聘城市数") is not None else rec.get("cities_count"))
    rec_pos_raw = rec.get("热门岗位关键词") or rec.get("position_keywords")
    if isinstance(rec_pos_raw, list):
        rec_pos_disp = "、".join(str(x) for x in rec_pos_raw[:4] if str(x).strip()) or "-"
    else:
        rec_pos_disp = _text(rec_pos_raw)

    sent = _parse_sentiment_str(news.get("情感分布") if "情感分布" in news else news.get("newsSentimentStats"))
    neg_cnt = sent["negative"]
    pos_cnt = sent["positive"]
    neu_cnt = sent["neutral"]
    sent_vals = [v for v in (neg_cnt, pos_cnt, neu_cnt) if v is not None]
    news_total = sum(sent_vals) if sent_vals else None

    risk_fields = _summarize_risk_dual(risk_dual)

    return attach_structural_ratios({
        "name": canon,
        "role": role,  # "primary" | "competitor"
        "resolved": resolved,
        "coverage_pct": cov,
        "source_tag": source_tag,
        "credit_code": _text(base.get("统一社会信用代码")),
        "found_date": _text(base.get("成立日期")),
        "industry": _text(base.get("行业")),
        "reg_capital_display": _text(reg_cap_raw),
        "reg_capital_wan": reg_cap_wan,
        "paid_capital_display": _text(paid_cap_raw),
        "paid_capital_wan": paid_cap_wan,
        "staff_display": staff_display,
        "staff_num": _num(staff_display),
        "turnover_display": turnover_display,
        "financing_count": fin_count,
        "ranking_count": ranking_cnt,
        "patent_total": patent_total,
        "invention_lic": inv_lic,
        "invention_app": inv_app,
        "utility_model": utility,
        "tm_total": tm_total,
        "tm_valid": tm_valid,
        "tm_year": tm_year,
        "tm_class_count": tm_cls,
        "cert_total": cert_total,
        "cert_year": cert_year,
        "high_tech": high_tech,
        "ent_qual_total": ent_qual_total,
        "nat_qual_count": nat_qual_cnt,
        "prov_qual_count": prov_qual_cnt,
        "qual_highlights_display": qual_hl_disp,
        "bidding_total": bid_total,
        "winbid_total": winbid_total,
        "rec_current_jobs": rec_cur,
        "rec_3m_jobs": rec_3m,
        "rec_avg_salary": int(round(rec_sal)) if rec_sal is not None else None,
        "rec_cities_count": rec_cities,
        "rec_top_positions": rec_pos_disp,
        "news_total": news_total,
        "news_positive": pos_cnt,
        "news_neutral": neu_cnt,
        "news_negative": neg_cnt,
        **risk_fields,
    })


def _dry_run_sample_profile(name: str, idx: int, *, role: str = "competitor") -> Dict[str, Any]:
    """Generate clearly tagged sample 9-dimension numbers for offline dry-run demo ONLY."""
    presets = [
        dict(reg_w=8500.0, paid_w=6200.0, staff="500-999人", staff_n=750.0, turn="5-10亿元", fin=4, rnk=12, pat=142, inv=48, app=62, uti=32, tm=96, tmv=84, tmy=11, tmcls=38, cert=28, cy=6, ht=1, eq=14, nat=2, prov=5, qhl="国家级·专精特新小巨人、省级·企业技术中心", bid=68, win=52, rjobs=185, r3m=140, rsal=14200, rcity=16, np=120, nn=45, ng=2, rcur=1, rhist=3, rverdict="中度关注（存在近12月一般涉诉/公告动态，需核验进展）", rcur_s="近12月新增开庭公告 2 条（样例）", rhist_s="12个月前历史裁判文书 6 份；历史被执行 1 条（样例）"),
        dict(reg_w=12000.0, paid_w=9500.0, staff="1000-4999人", staff_n=1800.0, turn="10-20亿元", fin=5, rnk=24, pat=215, inv=82, app=89, uti=44, tm=140, tmv=128, tmy=16, tmcls=45, cert=36, cy=8, ht=1, eq=22, nat=4, prov=8, qhl="国家级·企业技术中心、国家级·绿色工厂", bid=112, win=94, rjobs=420, r3m=310, rsal=16500, rcity=28, np=180, nn=60, ng=4, rcur=0, rhist=4, rverdict="近12个月未见新增重大风险，历史记录单列", rcur_s="近12个月及当前存续无新增实质风险", rhist_s="12个月前历史裁判文书 12 份；历史被执行 3 条（样例）"),
        dict(reg_w=5000.0, paid_w=3800.0, staff="200-499人", staff_n=350.0, turn="1-5亿元", fin=3, rnk=6, pat=78, inv=22, app=34, uti=22, tm=64, tmv=55, tmy=7, tmcls=24, cert=19, cy=4, ht=1, eq=9, nat=1, prov=3, qhl="省级·高新技术企业、市级·创新示范中心", bid=44, win=31, rjobs=92, r3m=68, rsal=11800, rcity=9, np=65, nn=30, ng=1, rcur=2, rhist=2, rverdict="高风险关注（存在当前存续或近12月重大风险）", rcur_s="近12月新增被执行 1 条；近12月裁判文书 3 份（样例）", rhist_s="12个月前历史行政处罚 1 次（样例）"),
        dict(reg_w=6800.0, paid_w=5100.0, staff="500-999人", staff_n=620.0, turn="3-8亿元", fin=2, rnk=8, pat=116, inv=35, app=48, uti=33, tm=88, tmv=79, tmy=9, tmcls=32, cert=24, cy=5, ht=1, eq=11, nat=1, prov=4, qhl="省级·专精特新企业", bid=85, win=63, rjobs=156, r3m=110, rsal=13100, rcity=14, np=92, nn=38, ng=3, rcur=1, rhist=2, rverdict="中度关注（存在近12月一般涉诉/公告动态，需核验进展）", rcur_s="近12月新增法院公告 1 条（样例）", rhist_s="12个月前历史裁判文书 5 份（样例）"),
    ]
    p = presets[idx % len(presets)]
    dual_stub = {
        "cutoff_date": "2025-12-09",
        "months": 12,
        "verdict": p["rverdict"],
        "current_count": p["rcur"],
        "historical_count": p["rhist"],
        "current_items": ([{"category": "近期涉诉动态（样例）", "count": p["rcur"], "label": p["rcur_s"], "severity": "high" if p["rcur"] >= 2 else "medium"}] if p["rcur"] > 0 else []),
        "historical_items": ([{"category": "历史已结记录（样例）", "count": p["rhist"], "label": p["rhist_s"]}] if p["rhist"] > 0 else []),
        "dimensions": {},
    }
    return attach_structural_ratios({
        "name": name,
        "role": role,
        "resolved": True,
        "coverage_pct": 100,
        "source_tag": "样例演练",
        "credit_code": f"91440100SAMPLE0{idx + 1}",
        "found_date": f"201{5 + (idx % 4)}-06-18",
        "industry": "软件与信息服务业",
        "reg_capital_display": f"{p['reg_w']:,.0f} 万元 人民币",
        "reg_capital_wan": p["reg_w"],
        "paid_capital_display": f"{p['paid_w']:,.0f} 万元 人民币",
        "paid_capital_wan": p["paid_w"],
        "staff_display": p["staff"],
        "staff_num": p["staff_n"],
        "turnover_display": p["turn"],
        "financing_count": p["fin"],
        "ranking_count": p["rnk"],
        "patent_total": p["pat"],
        "invention_lic": p["inv"],
        "invention_app": p["app"],
        "utility_model": p["uti"],
        "tm_total": p["tm"],
        "tm_valid": p["tmv"],
        "tm_year": p["tmy"],
        "tm_class_count": p["tmcls"],
        "cert_total": p["cert"],
        "cert_year": p["cy"],
        "high_tech": p["ht"],
        "ent_qual_total": p["eq"],
        "nat_qual_count": p["nat"],
        "prov_qual_count": p["prov"],
        "qual_highlights_display": p["qhl"],
        "bidding_total": p["bid"],
        "winbid_total": p["win"],
        "rec_current_jobs": p["rjobs"],
        "rec_3m_jobs": p["r3m"],
        "rec_avg_salary": p["rsal"],
        "rec_cities_count": p["rcity"],
        "rec_top_positions": "研发工程师、产品经理、销售专家",
        "news_total": p["np"] + p["nn"] + p["ng"],
        "news_positive": p["np"],
        "news_neutral": p["nn"],
        "news_negative": p["ng"],
        **_summarize_risk_dual(dual_stub),
    })


def _relative_index_rows(entities: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Compute sample-pool relative min-max/max-ratio indices (0-100) for multi-entity radar ONLY."""
    dims = [
        ("reg_capital_wan", "资本规模(注册)"),
        ("patent_total", "专利存量规模"),
        ("invention_lic", "发明授权深度"),
        ("tm_valid", "有效商标品牌"),
        ("cert_total", "资质证书壁垒"),
        ("bidding_total", "招投标活跃度"),
    ]
    if sum(1 for e in entities if isinstance(e.get("rec_current_jobs"), (int, float))) >= 2:
        dims.append(("rec_current_jobs", "招聘人才动能"))
    else:
        dims.append(("staff_num", "团队与经营体量"))
    if sum(1 for e in entities if isinstance(e.get("ranking_count"), (int, float))) >= 2:
        dims.append(("ranking_count", "行业榜单认可"))
    indicators = [{"name": label, "max": 100} for _, label in dims]
    series = []
    dim_max: Dict[str, float] = {}
    for key, _label in dims:
        vals = [e.get(key) for e in entities if isinstance(e.get(key), (int, float))]
        mx = max(vals) if vals else 0.0
        dim_max[key] = float(mx)

    for ent in entities:
        vec: List[Optional[int]] = []
        raw_map: Dict[str, Optional[float]] = {}
        for key, label in dims:
            val = ent.get(key)
            mx = dim_max[key]
            if isinstance(val, (int, float)) and mx > 0:
                score = min(100, max(10, round((float(val) / mx) * 100)))
            elif isinstance(val, (int, float)) and val == 0:
                score = 0
            else:
                score = None  # missing stays missing in table, 0 only as chart fallback
            vec.append(score)
            raw_map[label] = score
        series.append({
            "name": ent["name"],
            "role": ent["role"],
            "value": [v if v is not None else 0 for v in vec],
            "raw_scores": raw_map,
        })
    return {"indicators": indicators, "series": series}


_MATRIX_METRICS = [
    ("工商基础", "注册资本(万元)", "reg_capital_wan", "reg_capital_display", "万元", None),
    ("工商基础", "实缴资本(万元)", "paid_capital_wan", "paid_capital_display", "万元", None),
    ("工商基础", "成立日期", None, "found_date", "日期", None),
    ("经营成长", "人员规模", "staff_num", "staff_display", "人数区间/均值", None),
    ("经营成长", "年营业额", None, "turnover_display", "公开口径", None),
    ("经营成长", "公开融资次数", "financing_count", "financing_count", "次", None),
    ("经营成长", "上榜/荣誉榜单数", "ranking_count", "ranking_count", "项", None),
    ("人才招聘", "在招岗位数", "rec_current_jobs", "rec_current_jobs", "个", None),
    ("人才招聘", "近三月招聘岗位数", "rec_3m_jobs", "rec_3m_jobs", "个", None),
    ("人才招聘", "招聘平均薪资", "rec_avg_salary", "rec_avg_salary_display", "元/月", None),
    ("人才招聘", "招聘覆盖城市数", "rec_cities_count", "rec_cities_count", "城", None),
    ("专利创新", "专利总数", "patent_total", "patent_total", "件", None),
    ("专利创新", "发明授权数", "invention_lic", "invention_lic", "件", None),
    ("专利创新", "发明申请数", "invention_app", "invention_app", "件", None),
    ("专利创新", "发明专利占比", "inv_patent_ratio_num", "inv_patent_ratio_display", "推算%(发明授权/总量)", "inv_patent_ratio_raw"),
    ("专利创新", "发明总占比(授权+申请)", "inv_all_ratio_num", "inv_all_ratio_display", "推算%((授权+申请)/总量)", "inv_all_ratio_raw"),
    ("专利创新", "实用新型数", "utility_model", "utility_model", "件", None),
    ("商标品牌", "商标总数", "tm_total", "tm_total", "件", None),
    ("商标品牌", "有效商标数", "tm_valid", "tm_valid", "件", None),
    ("商标品牌", "有效商标率", "tm_valid_ratio_num", "tm_valid_ratio_display", "推算%(有效/总量)", "tm_valid_ratio_raw"),
    ("商标品牌", "45类商标覆盖数", "tm_class_count", "tm_class_display", "类(满45类)", None),
    ("商标品牌", "本年新增商标", "tm_year", "tm_year", "件", None),
    ("资质壁垒", "资质证书总数", "cert_total", "cert_total", "项", None),
    ("资质壁垒", "近一年获证数", "cert_year", "cert_year", "项", None),
    ("资质壁垒", "近一年获证活跃度", "cert_active_ratio_num", "cert_active_ratio_display", "推算%(近一年/总量)", "cert_active_ratio_raw"),
    ("资质壁垒", "权威资质认定数", "ent_qual_total", "ent_qual_total", "项", None),
    ("资质壁垒", "国家级资质认定", "nat_qual_count", "nat_qual_count", "项", None),
    ("市场标讯", "招投标记录总量", "bidding_total", "bidding_total", "条", None),
    ("市场标讯", "累计中标统计(全量)", "winbid_total", "winbid_total", "次", None),
    ("司法风险", "当前/近12月风险项数", "risk_current_items_count", "risk_current_items_count", "类(近12月/存续)", None),
    ("司法风险", "历史已结风险项数", "risk_historical_items_count", "risk_historical_items_count", "类(12月前/移出)", None),
    ("司法风险", "风险时效分层研判", None, "risk_verdict", "分期评估", None),
    ("舆情声誉", "已判定情感舆情数", "news_total", "news_total", "条", None),
    ("舆情声誉", "正面舆情条数", "news_positive", "news_positive", "条", None),
    ("舆情声誉", "负面舆情条数(单列)", "news_negative", "news_negative", "条", None),
]


def _build_matrix_rows(entities: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    matrix_rows: List[Dict[str, Any]] = []
    for cat, label, num_key, disp_key, unit, raw_key in _MATRIX_METRICS:
        values: Dict[str, Any] = {}
        raw_values: Dict[str, Optional[float]] = {}
        displays: Dict[str, str] = {}
        num_pool: List[float] = []
        is_ratio = bool(raw_key)
        for ent in entities:
            raw_val = ent.get(disp_key)
            disp = "-" if raw_val in (None, "", []) else str(raw_val)
            displays[ent["name"]] = disp
            nv = ent.get(num_key) if num_key else None
            values[ent["name"]] = nv if isinstance(nv, (int, float)) else None
            rv = ent.get(raw_key) if raw_key else nv
            raw_values[ent["name"]] = float(rv) if isinstance(rv, (int, float)) else None
            if isinstance(nv, (int, float)):
                num_pool.append(float(nv))
        matrix_rows.append({
            "category": cat,
            "metric": label,
            "unit": unit,
            "num_key": num_key,
            "is_ratio": is_ratio,
            "values": values,
            "raw_values": raw_values,
            "displays": displays,
            "has_numeric": bool(num_key and len(num_pool) >= 2),
        })
    return matrix_rows


def enrich_benchmark_structural_ratios(model: Dict[str, Any]) -> Dict[str, Any]:
    """Idempotently attach derived structural ratios onto an existing benchmark model (incl. cached data.json)."""
    if not isinstance(model, dict):
        return model
    entities = [attach_structural_ratios(dict(e)) for e in (model.get("entities") or []) if isinstance(e, Mapping)]
    if not entities:
        return model
    model["entities"] = entities
    model["entity_names"] = [e["name"] for e in entities]
    model["matrix_rows"] = _build_matrix_rows(entities)
    if model.get("mode") == "multi_benchmark" and len(entities) >= 2:
        model["battlecards"] = [_build_battlecard(entities[0], ent) for ent in entities[1:]]
    return model


def _build_battlecard(primary: Mapping[str, Any], comp: Mapping[str, Any]) -> Dict[str, Any]:
    """Generate strictly factual battlecard without subjective ranking words."""
    diffs_comp_higher: List[str] = []
    diffs_primary_higher: List[str] = []
    gaps: List[str] = []

    checks = [
        ("专利总数", "patent_total", "件"),
        ("发明授权", "invention_lic", "件"),
        ("有效商标", "tm_valid", "件"),
        ("45类商标覆盖", "tm_class_count", "类"),
        ("资质证书", "cert_total", "项"),
        ("累计中标", "winbid_total", "次"),
        ("在招岗位", "rec_current_jobs", "个"),
    ]
    for label, key, unit in checks:
        pv, cv = primary.get(key), comp.get(key)
        if pv is None or cv is None:
            if cv is None:
                gaps.append(f"{label}未披露")
            continue
        if float(cv) > float(pv):
            diffs_comp_higher.append(f"{label} {int(cv)}{unit}（主企 {int(pv)}{unit}）")
        elif float(pv) > float(cv):
            diffs_primary_higher.append(f"{label}主企为 {int(pv)}{unit}（该竞品 {int(cv)}{unit}）")

    ratio_checks = [
        ("发明专利占比", "inv_patent_ratio_raw", "inv_patent_ratio_display"),
        ("发明总占比", "inv_all_ratio_raw", "inv_all_ratio_display"),
        ("有效商标率", "tm_valid_ratio_raw", "tm_valid_ratio_display"),
        ("近一年获证活跃度", "cert_active_ratio_raw", "cert_active_ratio_display"),
    ]
    for label, rkey, dkey in ratio_checks:
        pv, cv = primary.get(rkey), comp.get(rkey)
        if pv is None or cv is None:
            continue
        pdisp, cdisp = primary.get(dkey, "-"), comp.get(dkey, "-")
        if float(cv) - float(pv) >= 3.0:
            diffs_comp_higher.append(f"{label} {cdisp}（主企 {pdisp}）")
        elif float(pv) - float(cv) >= 3.0:
            diffs_primary_higher.append(f"{label}主企为 {pdisp}（该竞品 {cdisp}）")

    neg_c = comp.get("news_negative")
    news_note = f"负面舆情 {neg_c} 条（单列核验）" if isinstance(neg_c, int) and neg_c > 0 else ("负面舆情 0 条" if neg_c == 0 else "舆情维度未返回")
    r_verdict = str(comp.get("risk_verdict") or "-")
    r_cur = str(comp.get("risk_current_summary") or "-")
    r_hist = str(comp.get("risk_historical_summary") or "-")
    risk_dual_note = f"风险评估：{r_verdict}｜当前/近12月：{r_cur}｜历史已结：{r_hist}" if r_verdict != "-" else "暂无近期及历史司法记录"
    sal_disp = str(comp.get("rec_avg_salary_display") or "-")
    qual_hl = str(comp.get("qual_highlights_display") or "-")

    return {
        "enterprise": comp["name"],
        "resolved": comp["resolved"],
        "source_tag": comp["source_tag"],
        "coverage_pct": comp["coverage_pct"],
        "higher_count_facts": "；".join(diffs_comp_higher) or "公开定量指标未显著高于主企或样本缺口",
        "primary_higher_facts": "；".join(diffs_primary_higher) or "暂无对照主体更高的定量字段",
        "risk_and_gaps": f"{risk_dual_note}；{news_note}；缺口：{'、'.join(gaps) if gaps else '无明显定量缺口'}",
        "field_focus": (
            f"核查重合终端甲方中标格局与核心产品定价；"
            f"招聘均薪 {sal_disp}（在招 {comp.get('rec_current_jobs') if comp.get('rec_current_jobs') is not None else '-'} 岗）；"
            f"权威资质：{qual_hl}"
        ),
    }


def build_competitor_benchmark_model(
    primary_report_or_data: Mapping[str, Any],
    *,
    peer_profiles: Optional[Sequence[tuple[str, Mapping[str, Any]]]] = None,
    competitors_requested: Optional[Sequence[str]] = None,
    auto_peers_discovered: Optional[Sequence[Mapping[str, Any]]] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Build 1 vs N benchmark matrix (or 1 vs 0 single baseline without rank/score)."""
    subject_name = str((primary_report_or_data.get("subject") or {}).get("enterprise") or (primary_report_or_data.get("_meta") or {}).get("enterprise") or "目标企业")
    primary = extract_entity_profile(subject_name, primary_report_or_data, role="primary", source_tag="样例演练" if dry_run else "实采")

    entities: List[Dict[str, Any]] = [primary]
    comp_list = [c.strip() for c in (competitors_requested or []) if str(c).strip() and c.strip() != primary["name"]][:4]

    if peer_profiles:
        for idx, (cname, cdata) in enumerate(peer_profiles, start=1):
            cprof = extract_entity_profile(cname, cdata, role="competitor", source_tag="实采")
            if dry_run and not cprof["resolved"] and cprof["coverage_pct"] == 0:
                cprof = _dry_run_sample_profile(cname, idx, role="competitor")
            entities.append(cprof)
    elif comp_list and dry_run:
        if primary["coverage_pct"] == 0:
            entities[0] = _dry_run_sample_profile(primary["name"], 0, role="primary")
        for idx, cname in enumerate(comp_list, start=1):
            entities.append(_dry_run_sample_profile(cname, idx, role="competitor"))

    primary = entities[0]
    multi_mode = len(entities) >= 2

    matrix_rows = _build_matrix_rows(entities)

    radar = _relative_index_rows(entities) if multi_mode else {"indicators": [], "series": []}
    battlecards = [_build_battlecard(primary, ent) for ent in entities[1:]] if multi_mode else []

    if multi_mode:
        methodology_note = (
            f"1 vs {len(entities) - 1} 多主体横向对标：跨工商、经营榜单、专利、45类商标、资质认定、招投标与终端甲方、招聘情况、司法风险与舆情 9 大业务域同口径对比；"
            "同步提供发明专利占比、有效商标率与近一年获证活跃度等结构比率（标“约”），缺失项保持“-”不补 0；"
            "风险严格按当前存续/近12个月 vs 历史已结风险分期，雷达图仅反映本次样本池相对归一化刻度，不构成全行业排名。"
        )
    else:
        methodology_note = (
            "单企业基准事实模式：仅包含目标企业自身多业务域的客观公开事实记录与近期风险与历史记录，未引入可比企业分母，不计算相对刻度、排名或竞争力结论；"
            "补充对标竞品名单或启用同赛道竞品自动发现后即可展开 1 vs N 横向对标与重合甲方分析。"
        )
    if dry_run:
        methodology_note = "【样例演练】" + methodology_note

    return {
        "mode": "multi_benchmark" if multi_mode else "single_baseline",
        "primary_name": primary["name"],
        "entity_names": [e["name"] for e in entities],
        "methodology_note": methodology_note,
        "entities": entities,
        "matrix_rows": matrix_rows,
        "radar": radar,
        "battlecards": battlecards,
        "auto_peers_discovered": [dict(x) for x in (auto_peers_discovered or []) if isinstance(x, Mapping)],
    }
