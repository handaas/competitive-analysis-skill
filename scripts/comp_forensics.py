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
        return {"probed_entities": len(entity_names), "hidden_links": [], "bidding_clashes": [], "errors": []}
    p0, p1 = entity_names[0], entity_names[1]
    p2 = entity_names[2] if len(entity_names) >= 3 else p1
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
        "bidding_clashes": [
            {
                "buyer": "某省级数字化转型建设集团（样例买家）",
                "competitor_count": 2,
                "participants": f"{p0}(2次) vs {p1}(3次)",
                "total_bids": 5,
                "sample_projects": "智慧园区综合管控平台升级招标；智能制造产线数字化改造项目（样例）",
            }
        ],
        "errors": [],
    }


def build_comp_forensics(
    benchmark_model: Mapping[str, Any],
    *,
    probe_result: Optional[Mapping[str, Any]] = None,
    dry_run: bool = False,
    deep_probe_enabled: bool = True,
) -> Dict[str, Any]:
    """Compute multi-dim gap matrix/strength-gap/structural quality ratios + hidden links & bidding clashes."""
    mode = str(benchmark_model.get("mode") or "single_baseline")
    entities = [attach_structural_ratios(dict(e)) for e in (benchmark_model.get("entities") or []) if isinstance(e, Mapping)]
    entity_names = [str(e.get("name") or "-") for e in entities]
    primary = entities[0] if entities else {}
    peers = entities[1:] if len(entities) > 1 else []

    # 1. Objective multi-dimension gap matrix (raw totals + structural quality ratios; zero fabrication for missing values)
    # Tuple: (label, raw_key, display_key_or_none, domain_hint, lower_better, is_pct)
    gap_dims: Sequence[tuple[str, str, Optional[str], str, bool, bool]] = (
        ("专利总量(件)", "patent_total", None, "创新广度", False, False),
        ("发明授权数(件)", "invention_lic", None, "专利硬核质量", False, False),
        ("发明专利占比", "inv_patent_ratio_raw", "inv_patent_ratio_display", "研发结构质量", False, True),
        ("有效商标数(件)", "tm_valid", None, "品牌资产沉淀", False, False),
        ("有效商标率", "tm_valid_ratio_raw", "tm_valid_ratio_display", "品牌资产效率", False, True),
        ("资质证书数(项)", "cert_total", None, "行业准入壁垒", False, False),
        ("近一年获证活跃度", "cert_active_ratio_raw", "cert_active_ratio_display", "资质更新动能", False, True),
        ("招投标总量(条)", "bidding_total", None, "公开市场活跃度", False, False),
        ("融资次数(轮)", "financing_count", None, "资本扩张节奏", False, False),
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

    # Structural quality ratios & expansion cadence per entity (reusing exact display strings)
    expansion_cadence: List[Dict[str, Any]] = []
    for e in entities:
        expansion_cadence.append({
            "entity": e.get("name", "-"),
            "role": "研究主企" if e.get("role") == "primary" else "对标竞品",
            "inv_quality_ratio": e.get("inv_patent_ratio_display", "-"),
            "tm_valid_ratio": e.get("tm_valid_ratio_display", "-"),
            "cert_active_ratio": e.get("cert_active_ratio_display", "-"),
            "cert_recent_year": e.get("cert_year") if e.get("cert_year") is not None else "-",
            "financing_count": e.get("financing_count") if e.get("financing_count") is not None else "-",
            "bidding_total": e.get("bidding_total") if e.get("bidding_total") is not None else "-",
            "staff": e.get("staff_display", "-"),
        })

    # Cross-domain hidden links & bidding clashes
    if not deep_probe_enabled:
        cross_probe = {"probed_entities": 0, "hidden_links": [], "bidding_clashes": [], "errors": []}
    elif probe_result is not None:
        cross_probe = {
            "probed_entities": int(probe_result.get("probed_entities") or 0),
            "hidden_links": list(probe_result.get("hidden_links") or []),
            "bidding_clashes": list(probe_result.get("bidding_clashes") or []),
            "errors": list(probe_result.get("errors") or []),
        }
    elif dry_run and mode == "multi_benchmark":
        cross_probe = _build_dry_run_cross_probe(entity_names)
    else:
        cross_probe = {"probed_entities": len(entity_names) if mode == "multi_benchmark" else 0, "hidden_links": [], "bidding_clashes": [], "errors": []}

    return {
        "deep_probe_enabled": bool(deep_probe_enabled),
        "mode": mode,
        "gap_matrix": gap_matrix,
        "strength_highlights": strengths,
        "gap_highlights": gaps,
        "expansion_cadence": expansion_cadence,
        "hidden_links": cross_probe["hidden_links"],
        "bidding_clashes": cross_probe["bidding_clashes"],
        "probed_entities": cross_probe["probed_entities"],
        "probe_errors": cross_probe["errors"],
        "summary_kpis": {
            "entities_count": len(entities),
            "strength_dims": len(strengths),
            "gap_dims": len(gaps),
            "hidden_links_count": len(cross_probe["hidden_links"]) if deep_probe_enabled else 0,
            "bidding_clashes_count": len(cross_probe["bidding_clashes"]) if deep_probe_enabled else 0,
            "probed_entities": cross_probe["probed_entities"] if deep_probe_enabled else 0,
        },
    }
