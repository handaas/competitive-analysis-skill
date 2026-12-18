#!/usr/bin/env python3
"""Executive Conclusion Synthesis Engine for competitive-analysis-skill (Severity x Confidence ranked, sample-gated)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_SEV_WEIGHT = {
    "P0红线": 100.0,
    "P0阻断": 100.0,
    "高关注": 86.0,
    "合规核查(控股/管理)": 82.0,
    "合规核查(集团关联)": 74.0,
    "合规核查": 74.0,
    "中关注": 66.0,
    "核心发现": 58.0,
    "样本观察": 48.0,
    "提示参考": 42.0,
}

_PROTECTED_PHRASES = (
    "未提供当事人角色",
    "未按事件去重",
    "跨产品数量不可相加",
    "不代表独立案件数",
    "负面舆情提示",
    "主体未确认",
    "未返回下游行业",
    "不作违法定性",
    "采购侧统计为空，不能据此宣称该企业存在采购需求",
)

_PROTECTED_FEATURES = (
    "司法记录核验",
    "关联投资与司法暴露",
    "扩张活动与司法暴露",
    "扩张活动交叉线索",
    "采购与中标角色区分",
    "负面舆情提示",
)

_GAP_PREFIXES = ("主体解析受阻", "数据缺口", "数据状态", "输入未唯一")

_HEDGE_ONLY_RE = re.compile(
    r"(仅描述|仅表示|仅为|仅说明|仅按|不能据此|不代表|不等同|不直接|不作|不推断|不足以)"
)
_ACTION_RE = re.compile(r"(建议|优先|应当|核查|核验|跟进|重点|立即|纳入|锁定|预警|排查|切入|拓展)")


def _s(v: Any, default: str = "-") -> str:
    if v in (None, "", [], {}):
        return default
    return " ".join(str(v).split()) or default


def _num(v: Any) -> Optional[float]:
    if v in (None, "", "-", "—") or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v).replace(",", ""))
    return float(m.group(0)) if m else None


def _is_blocked_or_empty(report: Mapping[str, Any]) -> bool:
    subj = report.get("subject") or {}
    ds = report.get("data_source") or {}
    qr = ds.get("quality_report") or {}
    if subj.get("blocked_reason") or subj.get("requires_confirmation") or ds.get("blocked_reason"):
        return True
    if subj.get("resolved") is False:
        return True
    if "populated_sections" in qr and int(qr.get("populated_sections") or 0) == 0:
        return True
    return False


def _pagination_gate(report: Mapping[str, Any]) -> Dict[str, Any]:
    """Compute sample-size gate and truncation status from pagination + data_hygiene."""
    ds = report.get("data_source") or {}
    pag = ds.get("pagination") or {}
    hyg = ds.get("data_hygiene") or {}
    truncated: List[Tuple[str, int, int]] = []
    max_total = 0
    total_fetched = 0
    items = pag.items() if isinstance(pag, Mapping) else []
    for lbl, info in items:
        if not isinstance(info, Mapping):
            continue
        f = int(info.get("fetched") or info.get("count") or 0)
        t = int(info.get("total") or 0)
        total_fetched += f
        max_total = max(max_total, t)
        if t > f and f > 0:
            truncated.append((str(lbl), f, t))
    clean_n = int(hyg.get("clean_records") or hyg.get("clean_rows") or hyg.get("raw_records") or hyg.get("raw_total") or total_fetched or 0)
    small_truncated = any(f < 30 and t > f for _, f, t in truncated)
    return {
        "clean_n": clean_n,
        "max_total": max_total,
        "truncated": truncated,
        "small_truncated": small_truncated,
    }


def _detail_conf(sample_n: int, gate: Mapping[str, Any], *, is_stats: bool = False, is_l4: bool = False) -> Tuple[str, float]:
    if is_l4:
        return "高置信(多维交叉核验)", 1.0
    if is_stats:
        return "高置信(全量统计)", 0.95
    trunc = gate.get("truncated") or []
    if sample_n >= 30:
        return f"中置信(样本{sample_n}条)", 0.85
    if trunc and sample_n > 0:
        lbl, f, t = trunc[0]
        return f"样本观察({f}/{t}条，建议扩大分页采样范围)", 0.68
    if sample_n > 0:
        return f"样本观察(样本{sample_n}条)", 0.72
    return "线索观察(待补采)", 0.60


def _mk(
    severity: str,
    confidence: str,
    conf_score: float,
    layer: str,
    headline: str,
    evidence: str,
    action: str,
) -> Dict[str, Any]:
    sev = severity.strip() or "核心发现"
    w = _SEV_WEIGHT.get(sev, 52.0) * max(0.5, min(1.0, conf_score))
    act = action.strip().rstrip("。")
    if not act.startswith("建议"):
        act = "建议" + act
    hl = headline.strip().rstrip("。")
    ev = evidence.strip().rstrip("。")
    return {
        "severity": sev,
        "confidence": confidence,
        "score": round(w, 1),
        "layer": layer,
        "headline": hl,
        "evidence": ev,
        "action": act + "。",
        "summary_line": f"【{sev}｜{confidence}】{hl}；{act}。",
    }


def _apply_conclusions(
    report: Dict[str, Any],
    forensics_key: str,
    findings: List[Dict[str, Any]],
    *,
    consolidated_limit_note: str = "",
) -> Dict[str, Any]:
    if not findings:
        return report

    # Deduplicate by headline prefix and rank by severity * confidence
    seen: set[str] = set()
    uniq: List[Dict[str, Any]] = []
    for item in sorted(findings, key=lambda x: (-float(x.get("score") or 0), x.get("headline", ""))):
        key = re.sub(r"\s+", "", item.get("headline", ""))[:26]
        if not key or key in seen:
            continue
        seen.add(key)
        uniq.append(item)

    top = uniq[:6]
    for idx, item in enumerate(top, 1):
        item["rank"] = idx

    # Store structured conclusions under forensics (never affects quality_report section count)
    core = report.setdefault("core_analysis", {})
    fobj = core.get(forensics_key)
    if isinstance(fobj, dict):
        fobj["synthesized_conclusions"] = top
    else:
        report["synthesized_conclusions"] = top

    # 1. Wire executive_summary: preserve leading gap lines, then Top 5 ranked conclusions
    existing_exec = list(report.get("executive_summary") or [])
    gap_lines = [str(x) for x in existing_exec if any(str(x).startswith(p) for p in _GAP_PREFIXES)]
    new_exec = gap_lines + [c["summary_line"] for c in top[:5]]
    report["executive_summary"] = list(dict.fromkeys(new_exec))

    # 2. Wire insights: prepend actionable forensic insights + retain protected compliance insights
    old_insights = [x for x in (report.get("insights") or []) if isinstance(x, Mapping)]
    protected: List[Dict[str, Any]] = []
    other_informative: List[Dict[str, Any]] = []
    for ins in old_insights:
        feat = str(ins.get("feature") or "")
        blob = f"{feat} {ins.get('evidence', '')} {ins.get('interpretation', '')}"
        if feat in _PROTECTED_FEATURES or any(p in blob for p in _PROTECTED_PHRASES):
            protected.append(dict(ins))
        elif _ACTION_RE.search(str(ins.get("interpretation") or "")) and not _HEDGE_ONLY_RE.search(str(ins.get("interpretation") or "")):
            other_informative.append(dict(ins))

    synth_insights: List[Dict[str, Any]] = [
        {
            "feature": f"[{c['severity']}] {c['layer']}",
            "evidence": f"{c['evidence']}（{c['confidence']}）。",
            "interpretation": f"{c['headline']}；{c['action']}",
        }
        for c in top[:5]
    ]
    report["insights"] = synth_insights + protected + other_informative[:2]

    # 3. Consolidate boundary disclaimer once in caliber.limit
    caliber = report.get("caliber")
    if isinstance(caliber, dict):
        gate = _pagination_gate(report)
        extra_bits: List[str] = []
        if consolidated_limit_note and consolidated_limit_note not in str(caliber.get("limit") or ""):
            extra_bits.append(consolidated_limit_note)
        if gate["small_truncated"]:
            lbl, f, t = gate["truncated"][0]
            gate_txt = f"采样边界提示：{lbl}当前仅采集 {f}/{t} 条，明细级规律标注为「样本观察」，如需全量统计建议扩大分页采样范围。"
            if "采样边界提示" not in str(caliber.get("limit") or ""):
                extra_bits.append(gate_txt)
        if extra_bits:
            caliber["limit"] = (str(caliber.get("limit") or "").rstrip("；。") + "；" + "；".join(extra_bits)).lstrip("；")

    return report


def _extract_findings(report: Mapping[str, Any]) -> List[Dict[str, Any]]:
    core = report.get("core_analysis") or {}
    bench = core.get("competitor_benchmark") or {}
    f = core.get("comp_forensics") or {}
    gate = _pagination_gate(report)
    out: List[Dict[str, Any]] = []

    mode = str(bench.get("mode") or "single_baseline")
    entities = list(bench.get("entity_names") or [])
    primary = str(bench.get("primary_name") or (report.get("subject") or {}).get("enterprise") or "目标企业")
    peers = [e for e in entities if e != primary]

    # Fix abstract/summary contradiction when actually running in 1 vs N multi_benchmark mode!
    if mode == "multi_benchmark" and peers:
        s_cnt = len(f.get("strength_highlights") or [])
        g_cnt = len(f.get("gap_highlights") or [])
        hl_cnt = len(f.get("hidden_links") or [])
        ov_obj = f.get("bidding_overlap") or {}
        cl_cnt = int(ov_obj.get("overlapping_count") or len(f.get("bidding_clashes") or []))
        ag_cnt = int(ov_obj.get("agencies_filtered_total") or 0)
        high_risk_ents = [
            str(r.get("entity") or "")
            for r in (f.get("risk_dual_matrix") or [])
            if "高风险" in str(r.get("verdict") or "")
        ]
        risk_clause = (
            f"司法风险识别近12个月高风险关注主体 {len(high_risk_ents)} 家（{'、'.join(high_risk_ents)}）；"
            if high_risk_ents
            else "司法风险下各主体近12个月未见重大风险（历史记录单列）；"
        )
        ag_clause = f"（已自动剥离招标代理机构 {ag_cnt} 条次）" if ag_cnt else ""
        new_abs = (
            f"本报告完成「{primary}」与 {len(peers)} 家对标竞品（{'、'.join(peers)}）的 1 vs {len(peers)} 九类公开资料比较分析。"
            f"横向矩阵识别主企领先项 {s_cnt} 项、相对短板项 {g_cnt} 项；{risk_clause}"
            f"检出重合终端甲方 {cl_cnt} 家{ag_clause}、隐性股权/高管关联 {hl_cnt} 组（所有对比严格限定于本次样本池内部，不构成全行业排名）。"
        )
        report["abstract"] = new_abs
        report["summary"] = new_abs

    # 1. Dual-Track Risk Comparison (Current/12m vs Historical) — ALWAYS prioritized!
    rdm = [r for r in (f.get("risk_dual_matrix") or []) if isinstance(r, Mapping) and str(r.get("verdict") or "-") != "-"]
    if rdm:
        high_ents = [r for r in rdm if "高风险" in str(r.get("verdict") or "")]
        rd_parts = [
            f"{str(r.get('entity') or '')[:10]}（当前/近12月 {r.get('current_count') or 0} 类 ｜ 历史 {r.get('historical_count') or 0} 类：{str(r.get('verdict') or '').split('（')[0]}）"
            for r in rdm[:4]
        ]
        conf, cs = _detail_conf(len(rdm), gate, is_l4=True)
        if high_ents:
            hi_desc = "；".join(
                f"{r.get('entity')}：{r.get('current_summary')}" for r in high_ents[:2]
            )
            out.append(_mk(
                "高关注", conf, cs, "风险时效分层对照（当前存续 vs 历史已结）",
                f"样本池中 {len(high_ents)} 家主体存在近12个月需关注的重大风险事项：{hi_desc}",
                f"各主体风险分期：{'；'.join(rd_parts)}（历史记录单列）",
                "优先核查近12个月新增被执行、破产重整关联或行政处罚案件角色与履行进展，避免以旧案误判或漏判新风险",
            ))
        else:
            out.append(_mk(
                "核心发现", conf, cs, "风险时效分层对照（当前存续 vs 历史已结）",
                f"样本池 {len(rdm)} 家主体近12个月均未见失信、限制高消费或经营异常记录；{'；'.join(rd_parts)}",
                "已将近12个月新增涉诉与12个月前历史陈案严格分轨展示",
                "重点跟进近12个月新增裁判文书与开庭公告中的知识产权/商业合同纠纷动向",
            ))

    # 2. Terminal Bidding Client Overlap & Exclusive Strongholds
    ov_obj = f.get("bidding_overlap") or {}
    overlaps = list(ov_obj.get("overlapping_buyers") or f.get("bidding_clashes") or [])
    strongholds = list(ov_obj.get("exclusive_strongholds") or [])
    ag_filtered = int(ov_obj.get("agencies_filtered_total") or 0)
    if overlaps:
        conf, cs = _detail_conf(len(overlaps), gate, is_l4=True)
        top_ov = "；".join(f"{o['buyer']}（{o['participants']}）" for o in overlaps[:3])
        out.append(_mk(
            "高关注", conf, cs, "重合终端甲方争夺分析",
            f"在多页标讯样本中识别 {len(overlaps)} 家正面重合终端甲方（已剔除招标代理 {ag_filtered} 条次），高频争夺阵地：{top_ov}",
            f"对比主体：{'、'.join(entities)}；同步沉淀各主体独占高价值客户阵地 {len(strongholds)} 处",
            "针对重合重点甲方复盘历史中标产品线与定价区间，围绕对手独占高频甲方制定差异化切入方案",
        ))
    elif strongholds and mode == "multi_benchmark":
        conf, cs = _detail_conf(len(strongholds), gate, is_stats=True)
        top_sh = "；".join(f"{str(s.get('entity') or '')[:8]}→{s.get('buyer')}({s.get('bid_count')}次)" for s in strongholds[:3])
        out.append(_mk(
            "核心发现", conf, cs, "招采客群错位与独占阵地",
            f"多页标讯样本内未检出重合终端甲方（客群明显错位或采购/中标角色分化），代表独占甲方：{top_sh}",
            f"已自动剥离招标代理机构 {ag_filtered} 条次，区分供应商中标与甲方招标角色",
            "重点核验各方核心终端客户的区域与产品线边界，评估交叉渗透机会",
        ))

    # 3. Quantitative gaps vs peers
    gaps = list(f.get("gap_highlights") or [])
    if gaps:
        conf, cs = _detail_conf(len(entities), gate, is_stats=True)
        out.append(_mk(
            "高关注" if len(gaps) >= 3 else "中关注", conf, cs, "横向对标短板差距",
            f"相比对标竞品存在 {len(gaps)} 项量化短板，核心差距：{'；'.join(gaps[:3])}",
            f"对标样本池：{primary} vs {'、'.join(peers) or '同业基准'}（严格同口径对比，缺失标'-'不补0）",
            "结合差距较大的指标，核对客户采购要求，明确需要补充的资质、案例或交付材料",
        ))

    # 4. Quantitative strengths vs peers
    strengths = list(f.get("strength_highlights") or [])
    if strengths:
        conf, cs = _detail_conf(len(entities), gate, is_stats=True)
        out.append(_mk(
            "核心发现", conf, cs, "横向对标相对优势",
            f"在样本池中具备 {len(strengths)} 项显著领先指标：{'；'.join(strengths[:3])}",
            f"来自 9 维公开统计与结构性质量比率横向对标矩阵（{len(entities)} 家主体）",
            "将领先维度转化为高管汇报与标书差异化卖点，强化头部客户品牌认知与专业信任",
        ))

    # 5. Hidden links (if deep probe enabled and found)
    hlinks = list(f.get("hidden_links") or [])
    if hlinks:
        conf, cs = _detail_conf(len(entities), gate, is_l4=True)
        out.append(_mk(
            "高关注", conf, cs, "竞品隐性股权与高管关联",
            f"穿透检出表面竞品隐性股权/高管关联 {len(hlinks)} 组：{hlinks[0].get('pair')}（{hlinks[0].get('link_type')}）",
            f"已交叉核查多层股权图谱与主要人员 {f.get('probed_entities', 0)} 家主体",
            "重点核查疑似关联主体在招投标及渠道定价中的协同关系并做好合规应对",
        ))

    # 6. Structural quality ratios, 45-class TM, Qualification & Hiring Momentum
    cadence = list(f.get("expansion_cadence") or [])
    if cadence:
        conf, cs = _detail_conf(len(cadence), gate, is_stats=True)
        summary_cad = "；".join(
            f"{str(c.get('entity') or '')[:10]}(发明占比{c.get('inv_quality_ratio', '-')}/商标{c.get('tm_class_display', '-')}/在招{c.get('rec_current_jobs', '-')}岗/均薪{c.get('rec_avg_salary', '-')})"
            for c in cadence[:3]
        )
        out.append(_mk(
            "核心发现", conf, cs, "研发含金量、品牌防护与人才动能对照",
            f"结构质量与人才扩张对照：{summary_cad}",
            "综合发明专利占比、45类商标防护覆盖、权威资质认定与在招岗位/薪酬动能交叉比对",
            "结合 PPTX 汇报与交互看板持续跟踪竞品研发含金量、资质取证及核心岗位扩招拐点",
        ))
    return out


def synthesize_comp_conclusions(report: Dict[str, Any]) -> Dict[str, Any]:
    """Synthesize top ranked, numbered, confidence-tagged, actionable conclusions from multi-dim forensics."""
    if not isinstance(report, dict) or _is_blocked_or_empty(report):
        return report
    findings = _extract_findings(report)
    if not findings:
        return report
    return _apply_conclusions(
        report,
        "comp_forensics",
        findings,
        consolidated_limit_note="所有口径局限与样本边界已统一收口至本附录，结论严格基于已返回客观数据与标注置信度。",
    )
