#!/usr/bin/env python3
"""Deep multi-dimensional forensics for competitive-analysis-skill.

Multi-dimensional matrix analysis (0 extra external calls):
  - Objective multi-dimension gap matrix (patent quality / structural ratios / bidding activity / risk exposure / scale / qualifications)
  - Relative strength & gap radar highlights (strictly single-enterprise safe: no rank claims when mode=single_baseline!)
  - Expansion cadence & structural quality ratio comparison (invention patent ratio / valid trademark rate / 1-yr cert activity / financing / bidding footprint)

Deep cross-domain equity & bidding probe (optional via comp_cross_probe.py):
  - Hidden equity / controller / executive links among apparent competitors (表面竞品实为关联方)
  - Head-to-head shared buyer bidding clashes (招投标同买家正面交锋)
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence

from competitor_benchmark import attach_structural_ratios


def _num(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").strip())
    except (ValueError, TypeError):
        return None


def _build_dry_run_cross_probe(entity_names: Sequence[str]) -> Dict[str, Any]:
    if len(entity_names) < 2:
        return {
            "probed_entities": len(entity_names),
            "hidden_links": [],
            "bidding_clashes": [],
            "bidding_overlap": {
                "overlapping_buyers": [],
                "overlapping_count": 0,
                "exclusive_strongholds": [],
                "bid_funnel": [],
                "agencies_filtered_total": 0,
            },
            "errors": [],
        }
    p0, p1 = entity_names[0], entity_names[1]
    p2 = entity_names[2] if len(entity_names) >= 3 else p1
    clashes = [
        {
            "buyer": "某省级数字化转型建设集团（样例终端甲方）",
            "region": "广东省深圳市",
            "competitor_count": 2,
            "breakdown": {p0: 2, p1: 3},
            "participants": f"{p0[:6]}(2次) vs {p1[:6]}(3次)",
            "total_bids": 5,
            "latest_date": "2026-08-15",
            "subjects": "智慧园区管控平台、数字化产线升级",
            "sample_projects": "智慧园区综合管控平台升级招标；智能制造产线数字化改造项目（样例）",
        }
    ]
    exclusive = [
        {
            "entity": p0,
            "buyer": "某市级智能制造示范基地（样例独占甲方）",
            "region": "广东省广州市",
            "bid_count": 4,
            "win_count": 4,
            "total_amount_wan": 680.0,
            "latest_date": "2026-09-10",
            "subjects": "工业物联网平台",
        },
        {
            "entity": p1,
            "buyer": "某华东新能源装备集团（样例独占甲方）",
            "region": "江苏省苏州市",
            "bid_count": 5,
            "win_count": 4,
            "total_amount_wan": 920.0,
            "latest_date": "2026-09-22",
            "subjects": "自动化检测系统",
        },
    ]
    funnel = [
        {
            "entity": en,
            "sample_count": 50,
            "vendor_wins": 32 - i * 4,
            "vendor_candidates": 6,
            "buyer_tenders": 12 + i * 4,
            "sample_win_rate_display": f"约 {(32 - i * 4) / (38 - i * 4) * 100:.1f}%",
            "unique_terminal_buyers": 18 - i * 2,
            "agencies_filtered": 3,
        }
        for i, en in enumerate(entity_names[:4])
    ]
    return {
        "probed_entities": len(entity_names),
        "hidden_links": [
            {
                "pair": f"{p1} ↔ {p2}" if p2 != p1 else f"{p0} ↔ {p1}",
                "link_type": "共同上层股东（样例演练）",
                "severity": "中警戒（交叉股权背景）",
                "evidence": "共同上层机构股东：华创产业投资合伙企业(第2层/12.5% vs 第2层/8.0%)（样例演示）",
            }
        ],
        "bidding_clashes": clashes,
        "bidding_overlap": {
            "overlapping_buyers": clashes,
            "overlapping_count": len(clashes),
            "exclusive_strongholds": exclusive,
            "bid_funnel": funnel,
            "agencies_filtered_total": 3 * len(entity_names[:4]),
        },
        "errors": [],
    }


def build_comp_forensics(
    benchmark_model: Mapping[str, Any],
    *,
    probe_result: Optional[Mapping[str, Any]] = None,
    bidding_overlap: Optional[Mapping[str, Any]] = None,
    dry_run: bool = False,
    deep_probe_enabled: bool = True,
) -> Dict[str, Any]:
    """Compute multi-dim gap matrix, dual-track risk matrix, structural quality ratios, hidden links & terminal buyer overlap."""
    mode = str(benchmark_model.get("mode") or "single_baseline")
    entities = [attach_structural_ratios(dict(e)) for e in (benchmark_model.get("entities") or []) if isinstance(e, Mapping)]
    entity_names = [str(e.get("name") or "-") for e in entities]
    primary = entities[0] if entities else {}
    peers = entities[1:] if len(entities) > 1 else []

    # 1. Objective multi-dimension gap matrix (raw totals + structural quality ratios; zero fabrication for missing values)
    gap_dims: Sequence[tuple[str, str, Optional[str], str, bool, bool]] = (
        ("专利总量(件)", "patent_total", None, "创新广度", False, False),
        ("发明授权数(件)", "invention_lic", None, "专利硬核质量", False, False),
        ("发明专利占比", "inv_patent_ratio_raw", "inv_patent_ratio_display", "研发结构质量", False, True),
        ("发明总占比(授权+申请)", "inv_all_ratio_raw", "inv_all_ratio_display", "研发布局纵深", False, True),
        ("有效商标数(件)", "tm_valid", None, "品牌资产沉淀", False, False),
        ("有效商标率", "tm_valid_ratio_raw", "tm_valid_ratio_display", "品牌资产效率", False, True),
        ("45类商标覆盖数", "tm_class_count", None, "全类品牌防护", False, False),
        ("资质证书数(项)", "cert_total", None, "行业准入壁垒", False, False),
        ("近一年获证活跃度", "cert_active_ratio_raw", "cert_active_ratio_display", "资质更新动能", False, True),
        ("权威资质认定数(项)", "ent_qual_total", None, "政策与行业资质", False, False),
        ("累计中标统计(次)", "winbid_total", None, "终端中标产出", False, False),
        ("招投标总量(条)", "bidding_total", None, "公开市场活跃度", False, False),
        ("在招岗位数(个)", "rec_current_jobs", None, "人才扩张动能", False, False),
        ("招聘平均薪资(元/月)", "rec_avg_salary", None, "薪酬与人才定位", False, False),
        ("上榜/荣誉榜单数", "ranking_count", None, "外部榜单认可", False, False),
        ("融资次数(轮)", "financing_count", None, "资本扩张节奏", False, False),
        ("当前/近12月风险项数", "risk_current_items_count", None, "当前风控压力（越低越优）", True, False),
        ("负面舆情(条)", "news_negative", None, "声誉风险暴露（越低越优）", True, False),
    )

    gap_matrix: List[Dict[str, Any]] = []
    strengths: List[str] = []
    gaps: List[str] = []

    for label, key, disp_key, domain_hint, lower_better, is_pct in gap_dims:
        p_val = _num(primary.get(key))
        peer_vals = [(_num(pe.get(key)), str(pe.get("name") or "-")) for pe in peers if _num(pe.get(key)) is not None]
        if is_pct:
            p_disp = str(primary.get(disp_key) or "-") if disp_key else ("-" if p_val is None else ("0%" if p_val == 0 else f"约 {p_val:.1f}%"))
        else:
            p_disp = int(p_val) if (p_val is not None and p_val.is_integer()) else (p_val if p_val is not None else "-")

        if mode == "multi_benchmark" and peer_vals:
            avg_peer_raw = sum(v for v, _ in peer_vals) / len(peer_vals)
            avg_peer = round(avg_peer_raw, 1)
            max_v, max_nm = max(peer_vals, key=lambda x: x[0])
            min_v, min_nm = min(peer_vals, key=lambda x: x[0])
            avg_disp = "0%" if (is_pct and avg_peer_raw == 0) else (f"约 {avg_peer_raw:.1f}%" if is_pct else f"约 {avg_peer}")
            if is_pct:
                ext_v = min_v if lower_better else max_v
                ext_nm = min_nm if lower_better else max_nm
                ext_fmt = "0%" if ext_v == 0 else f"约 {ext_v:.1f}%"
                extreme_disp = f"{ext_nm[:10]}({ext_fmt})"
            else:
                extreme_disp = f"{min_nm[:10]}({int(min_v)})" if lower_better else f"{max_nm[:10]}({int(max_v)})"

            if p_val is None:
                position = "主企未披露（保持缺失，不补0）"
                delta_str = "-"
            else:
                diff = round(p_val - avg_peer_raw, 1)
                delta_str = f"{diff:+.1f}pct" if is_pct else f"{diff:+.1f}"
                if lower_better:
                    if p_val <= avg_peer_raw:
                        position = "风险暴露低于/持平样本均值"
                        if p_val < avg_peer_raw:
                            strengths.append(f"{label}：主企 {int(p_val)} 条低于对标均值（约 {avg_peer} 条）")
                    else:
                        position = "风险暴露高于样本均值（需重点核验）"
                        gaps.append(f"{label}：主企 {int(p_val)} 条高于对标均值（约 {avg_peer} 条）")
                elif is_pct:
                    if p_val >= avg_peer_raw + 3.0:
                        position = "结构比率高于对标样本均值"
                        strengths.append(f"{label}：主企 {p_disp} 优于对标均值（{avg_disp}）")
                    elif p_val <= avg_peer_raw - 3.0:
                        position = "结构比率低于对标样本均值"
                        gaps.append(f"{label}：主企 {p_disp} 低于对标均值（{avg_disp}，最高为 {max_nm} {'0%' if max_v == 0 else f'约 {max_v:.1f}%'}）")
                    else:
                        position = "与对标样本均值基本持平"
                else:
                    if p_val > avg_peer_raw * 1.1:
                        position = "高于对标样本均值"
                        strengths.append(f"{label}：主企 {int(p_val)} 优于对标均值（约 {avg_peer}）")
                    elif p_val < avg_peer_raw * 0.9:
                        position = "低于对标样本均值（存在客观差距）"
                        gaps.append(f"{label}：主企 {int(p_val)} 低于对标均值（约 {avg_peer}，最高为 {max_nm} {int(max_v)}）")
                    else:
                        position = "与对标样本均值基本持平"
            gap_matrix.append({
                "dimension": domain_hint,
                "metric": label,
                "is_ratio": is_pct,
                "primary_val": p_disp,
                "peer_avg": avg_disp,
                "peer_extreme": extreme_disp,
                "delta": delta_str,
                "position": position,
            })
        else:
            # Single-enterprise baseline: strictly objective observation, zero rank or leading claims
            gap_matrix.append({
                "dimension": domain_hint,
                "metric": label,
                "is_ratio": is_pct,
                "primary_val": p_disp,
                "peer_avg": "-",
                "peer_extreme": "-",
                "delta": "-",
                "position": "单企基线客观事实（无横向对标池，不作排名）" if p_val is not None else "未披露/未返回",
            })

    # Structural quality ratios, IP/qualification & hiring momentum per entity
    expansion_cadence: List[Dict[str, Any]] = []
    risk_dual_matrix: List[Dict[str, Any]] = []
    for e in entities:
        expansion_cadence.append({
            "entity": e.get("name", "-"),
            "role": "研究主企" if e.get("role") == "primary" else "对标竞品",
            "inv_quality_ratio": e.get("inv_patent_ratio_display", "-"),
            "inv_all_ratio": e.get("inv_all_ratio_display", "-"),
            "tm_valid_ratio": e.get("tm_valid_ratio_display", "-"),
            "tm_class_display": e.get("tm_class_display", "-"),
            "cert_active_ratio": e.get("cert_active_ratio_display", "-"),
            "cert_recent_year": e.get("cert_year") if e.get("cert_year") is not None else "-",
            "ent_qual_total": e.get("ent_qual_total") if e.get("ent_qual_total") is not None else "-",
            "nat_qual_count": e.get("nat_qual_count") if e.get("nat_qual_count") is not None else "-",
            "qual_highlights": e.get("qual_highlights_display", "-"),
            "ranking_count": e.get("ranking_count") if e.get("ranking_count") is not None else "-",
            "financing_count": e.get("financing_count") if e.get("financing_count") is not None else "-",
            "winbid_total": e.get("winbid_total") if e.get("winbid_total") is not None else "-",
            "bidding_total": e.get("bidding_total") if e.get("bidding_total") is not None else "-",
            "rec_current_jobs": e.get("rec_current_jobs") if e.get("rec_current_jobs") is not None else "-",
            "rec_3m_jobs": e.get("rec_3m_jobs") if e.get("rec_3m_jobs") is not None else "-",
            "rec_avg_salary": e.get("rec_avg_salary_display", "-"),
            "rec_cities_count": e.get("rec_cities_count") if e.get("rec_cities_count") is not None else "-",
            "staff": e.get("staff_display", "-"),
        })
        rd = e.get("risk_dual_track") if isinstance(e.get("risk_dual_track"), Mapping) else {}
        risk_dual_matrix.append({
            "entity": e.get("name", "-"),
            "role": "研究主企" if e.get("role") == "primary" else "对标竞品",
            "cutoff_date": str(rd.get("cutoff_date") or "-"),
            "verdict": str(e.get("risk_verdict") or "-"),
            "current_count": e.get("risk_current_items_count"),
            "historical_count": e.get("risk_historical_items_count"),
            "current_summary": str(e.get("risk_current_summary") or "-"),
            "historical_summary": str(e.get("risk_historical_summary") or "-"),
            "enforcement_current": e.get("risk_enforcement_current"),
            "enforcement_historical": e.get("risk_enforcement_historical"),
            "judgment_current": e.get("risk_judgment_current"),
            "judgment_historical": e.get("risk_judgment_historical"),
            "hearing_current": e.get("risk_hearing_current"),
            "penalty_current": e.get("risk_penalty_current"),
            "anomaly_active": e.get("risk_anomaly_active"),
            "news_negative": e.get("news_negative"),
            "current_items": list(rd.get("current_items") or []),
            "historical_items": list(rd.get("historical_items") or []),
        })

    # Cross-domain hidden links & terminal buyer bidding overlap
    if probe_result is not None:
        cross_probe = {
            "probed_entities": int(probe_result.get("probed_entities") or 0) if deep_probe_enabled else 0,
            "hidden_links": list(probe_result.get("hidden_links") or []) if deep_probe_enabled else [],
            "bidding_clashes": list(probe_result.get("bidding_clashes") or []),
            "bidding_overlap": dict(probe_result.get("bidding_overlap") or {}),
            "errors": list(probe_result.get("errors") or []) if deep_probe_enabled else [],
        }
    elif dry_run and mode == "multi_benchmark":
        cp = _build_dry_run_cross_probe(entity_names)
        cross_probe = {
            "probed_entities": cp["probed_entities"] if deep_probe_enabled else 0,
            "hidden_links": cp["hidden_links"] if deep_probe_enabled else [],
            "bidding_clashes": cp["bidding_clashes"],
            "bidding_overlap": cp["bidding_overlap"],
            "errors": [],
        }
    else:
        ov = dict(bidding_overlap or {})
        cross_probe = {
            "probed_entities": len(entity_names) if (deep_probe_enabled and mode == "multi_benchmark") else 0,
            "hidden_links": [],
            "bidding_clashes": list(ov.get("overlapping_buyers") or []),
            "bidding_overlap": ov,
            "errors": [],
        }
    if bidding_overlap and not cross_probe.get("bidding_overlap"):
        cross_probe["bidding_overlap"] = dict(bidding_overlap)
        if not cross_probe["bidding_clashes"]:
            cross_probe["bidding_clashes"] = list(bidding_overlap.get("overlapping_buyers") or [])

    ov_obj = cross_probe.get("bidding_overlap") or {}
    return {
        "deep_probe_enabled": bool(deep_probe_enabled),
        "mode": mode,
        "gap_matrix": gap_matrix,
        "strength_highlights": strengths,
        "gap_highlights": gaps,
        "expansion_cadence": expansion_cadence,
        "risk_dual_matrix": risk_dual_matrix,
        "hidden_links": cross_probe["hidden_links"],
        "bidding_clashes": cross_probe["bidding_clashes"],
        "bidding_overlap": ov_obj,
        "probed_entities": cross_probe["probed_entities"],
        "probe_errors": cross_probe["errors"],
        "summary_kpis": {
            "entities_count": len(entities),
            "strength_dims": len(strengths),
            "gap_dims": len(gaps),
            "hidden_links_count": len(cross_probe["hidden_links"]) if deep_probe_enabled else 0,
            "bidding_clashes_count": len(cross_probe["bidding_clashes"]),
            "overlapping_buyers_count": int(ov_obj.get("overlapping_count") or len(cross_probe["bidding_clashes"])),
            "agencies_filtered_total": int(ov_obj.get("agencies_filtered_total") or 0),
            "probed_entities": cross_probe["probed_entities"] if deep_probe_enabled else 0,
        },
    }
