#!/usr/bin/env python3
"""V3 Step 2 — Compile data.json (+ optional ai_insights.json) into final V3 deliverables.

Final V3 deliverables for ALL scenarios of `competitive-analysis-skill` (UNIFORM):
  1. Single Flagship Interactive HTML Sandbox Board (`.html`, directly expanded `#v2-appendix` with
     `口径与边界` + `指标口径与专业术语注释` only, `#v2-data-insights`, offline SVG + `@media print`)
  2. Executive 16:9 PowerPoint Deck (`.pptx`, with one-sentence highlighted `数据洞察` + 2x Retina charts)
  3. Clean structured `data.json`

Retired formats (`.xlsx`, `.md`, `.pdf`, `.docx`, legacy `report.html`/`report.md`)
are NEVER emitted and any stale retired files in `output_dir` are purged on compile.
CLI `--pdf` is accepted as a harmless no-op for caller compatibility.
Automatically executes `verify_gate.py` at completion.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import runpy
import sys
from typing import Any, Dict, List, Mapping, Optional

from common import json_dumps, print_json
from v2_visual_kit import (
    enhance_flagship_html,
    sanitize_scope_copy,
)
from verify_gate import verify_directory


repair_fusion_caliber = runpy.run_path(str(pathlib.Path(__file__).with_name("fusion_evidence.py")))["repair_fusion_caliber"]

_RETIRED_SUFFIXES = (".xlsx", ".md", ".pdf", ".docx")
_ALL_DELIV_EXTS = ("*.html", "*.htm", "*.pptx", "*.xlsx", "*.md", "*.pdf", "*.docx")


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "企业分析")[:40]


def _purge_stale_outputs(out_dir: pathlib.Path, keep_paths: set[pathlib.Path]) -> None:
    resolved_keep = {p.resolve() for p in keep_paths}
    for legacy_name in ("report.html", "report.md"):
        leg = out_dir / legacy_name
        if leg.is_file():
            leg.unlink()
    for pat in _ALL_DELIV_EXTS:
        for fp in out_dir.glob(pat):
            if fp.is_file() and fp.resolve() not in resolved_keep:
                fp.unlink()


def _merge_ai_insights(payload: Dict[str, Any], insights: Mapping[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(payload)
    if isinstance(insights, Mapping) and isinstance(insights.get("data_insights"), list) and insights.get("data_insights"):
        out["data_insights"] = list(insights["data_insights"])
        out["data_insights_source"] = "ai_override"
    ds = out.setdefault("data_source", {})
    exec_hl = insights.get("executive_highlights")
    if isinstance(exec_hl, list) and exec_hl:
        out["executive_highlights"] = [dict(c) for c in exec_hl if isinstance(c, Mapping) and c.get("body")][:4]
    if isinstance(insights.get("executive_summary"), list) and insights["executive_summary"]:
        out["executive_summary"] = [str(x) for x in insights["executive_summary"] if str(x).strip()]
    if isinstance(insights.get("insights"), list) and insights["insights"]:
        out["insights"] = [dict(x) for x in insights["insights"] if isinstance(x, Mapping)]
    if insights.get("summary"):
        out["summary"] = str(insights["summary"])
    ds["ai_insights_applied"] = True
    ds["ai_insights_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return out


_REPORT_COPY_FIELDS = {
    "abstract", "banner", "caliber", "data_insights", "executive_highlights",
    "executive_summary", "insights", "metrics", "risk_dual_track", "sections",
    "summary", "synthesized_conclusions", "title", "verdict",
}
_REPORT_COPY_MODELS = ('competitor_benchmark', 'comp_forensics')
_PREVIOUS_REPORT_WORDING = {
    "政策与行业背书": "政策与行业资质",
    "针对短板维度制定差异化补齐或绕道竞争策略，并在销售攻防 Battlecard 中预设话术防线": "结合差距较大的指标，核对客户采购要求，明确需要补充的资质、案例或交付材料",
    "单企业基线模式不生成竞品 Battlecard；补充对标竞品名单后即可展开逐家攻防卡片。": "补充对比企业名单后可查看各企业的指标差异。",
    "竞品攻防 Battlecard 或相对差异结论": "企业之间的比较结论",
    "竞品事实型攻防 Battlecard": "竞争对手的优势与差距",
    "竞品深度攻防 Battlecard": "竞争对手的优势与差距",
    "暂无对标竞品 Battlecard": "暂无对比企业资料",
    "逐家竞品定量差异与攻防切入要点": "各竞争对手的指标差异与核查事项",
    "竞品攻防Battlecard": "竞争对手分析",
    "九大业务域横向对标与攻防分析": "九类公开资料比较分析",
    "双轨风控、舆情与数据缺口": "司法风险、负面舆情与资料缺项",
    "失信、限高或经营异常红线": "失信、限制高消费或经营异常记录",
    "竞品多维对标与攻防分析": "竞争对手比较分析",
    "已自动剥离招标代理机构": "已排除的招标代理机构记录",
    "横向矩阵识别主企领先项": "主企业指标较高的有",
    "较主企数值较高维度事实": "高于主企业的指标",
    "竞品多维业态攻防汇报": "竞争对手比较分析报告",
    "主企数值较高维度事实": "主企业高于对方的指标",
    "未返回司法双轨数据": "暂无近期及历史司法记录",
    "实质红线关注信号": "需关注的重大风险事项",
    "竞品雷达对比沙盘": "竞争对手指标对比",
    "终端甲方交锋分析": "共同采购单位分析",
    "双轨风控与舆情": "司法风险与舆情",
    "双轨风控研判": "风险评估",
    "双轨综合研判": "风险评估",
    "双轨风控口径": "司法风险的统计范围",
    "双轨风险分层": "近期风险与历史记录",
    "风险双轨纪律": "风险统计范围",
    "实质红线风险": "重大风险",
    "双轨风控：": "风险评估：",
    "相对短板项": "指标较低的有",
    "核心差距：": "其中差距较大的指标包括",
    "招聘动能": "招聘情况",
    "双轨风控": "司法风险",
    "风险双轨": "司法风险",
    "双轨分层": "风险分期",
    "双轨研判": "分期评估",
    "双轨风险": "司法风险",
}


def _refresh_report_copy(text: str) -> str:
    for before, after in _PREVIOUS_REPORT_WORDING.items():
        text = text.replace(before, after)
    return text


def _scrub_user_copy(obj: Any, *, key: str = "", report_copy: bool = False) -> Any:
    if key in (
        "mcp_server", "mcp_servers", "server", "server_name", "server_dir",
        "tool", "tools", "analysis_mode", "keywordType", "schema_version",
        "report_type", "domain", "kind", "path", "url", "scenario_mode",
        "priority", "priority_tier", "severity",
    ):
        return obj
    if key == "products" and isinstance(obj, list):
        return [_scrub_user_copy(x, report_copy=report_copy) for x in obj]
    if isinstance(obj, str):
        text = _refresh_report_copy(obj) if report_copy else obj
        return sanitize_scope_copy(text)
    if isinstance(obj, list):
        return [_scrub_user_copy(x, report_copy=report_copy) for x in obj]
    if isinstance(obj, dict):
        return {
            k: _scrub_user_copy(
                v,
                key=str(k),
                report_copy=(
                    (not key and k in _REPORT_COPY_FIELDS)
                    or (key == "core_analysis" and k in _REPORT_COPY_MODELS + ("sections",))
                    or report_copy
                ),
            )
            for k, v in obj.items()
        }
    return obj


def _clean_v2_bundle(payload: Mapping[str, Any]) -> Dict[str, Any]:
    out = _scrub_user_copy(copy.deepcopy(dict(payload)))
    out["schema_version"] = "v3"
    ds = out.setdefault("data_source", {})
    ds.pop("semantic_review", None)
    core = out.get("core_analysis") or {}
    bm = core.get("competitor_benchmark") if isinstance(core, Mapping) else None
    mode = str((bm or {}).get("mode") or ds.get("scenario_mode") or "multi_benchmark")
    ds["scenario_mode"] = mode
    if isinstance(bm, dict):
        from competitor_benchmark import enrich_benchmark_structural_ratios
        core["competitor_benchmark"] = enrich_benchmark_structural_ratios(bm)
    for metric in out.get("metrics") or []:
        if isinstance(metric, dict) and metric.get("label") == "舆情统计总量":
            metric["hint"] = "含正面、中立、负面和情感未知记录。横向比较只合计已判定情感的三类记录。"
    for k in ("abstract", "summary"):
        if out.get(k):
            out[k] = sanitize_scope_copy(out[k])
    if isinstance(out.get("executive_summary"), list):
        out["executive_summary"] = [sanitize_scope_copy(x) for x in out["executive_summary"]]
    if isinstance(out.get("caliber"), dict) and out["caliber"].get("limit"):
        out["caliber"]["limit"] = sanitize_scope_copy(out["caliber"]["limit"])
    return out


def compile_deliverables(
    payload: Mapping[str, Any],
    output_dir: pathlib.Path,
    *,
    ai_insights: Optional[Mapping[str, Any]] = None,
    emit_pdf: bool = False,
) -> Dict[str, Any]:
    _ = emit_pdf  # V3 compatibility no-op: standalone .pdf is retired
    _ndg_dir = str(pathlib.Path(__file__).resolve().parent)
    if _ndg_dir not in sys.path:
        sys.path.insert(0, _ndg_dir)
    from no_data_guard import abort_if_no_data as _abort_if_no_data
    _abort_if_no_data(payload, domain_slug="competitive-analysis-skill", domain_label="竞品多维横向对标")

    out_dir = pathlib.Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    _purge_stale_outputs(out_dir, set())

    bundle = _clean_v2_bundle(payload)
    repair_fusion_caliber(bundle)
    if isinstance(ai_insights, Mapping) and ai_insights:
        bundle = _merge_ai_insights(bundle, _scrub_user_copy(ai_insights))

    from report_evidence import enrich_report
    enrich_report(bundle, "competitive-analysis")

    if bundle.get("data_insights_source") != "ai_override":
        from data_insights_engine import build_data_insights as _build_di
        bundle["data_insights"] = _build_di(bundle)

    import compose_fusion_report as _domain_entry
    raw_delivs = list(_domain_entry.generate_deliverables(bundle, out_dir) or [])

    deliverables: List[Dict[str, str]] = []
    keep_paths: set[pathlib.Path] = set()
    for item in raw_delivs:
        p = pathlib.Path(str(item.get("path") or ""))
        sfx = p.suffix.lower()
        if sfx in _RETIRED_SUFFIXES or sfx not in (".html", ".pptx"):
            continue
        if p.is_file() and sfx == ".html":
            raw_html = p.read_text(encoding="utf-8")
            p.write_text(enhance_flagship_html(raw_html, bundle), encoding="utf-8")
        if p.is_file():
            deliverables.append(dict(item))
            keep_paths.add(p)

    # Final purge guarantee: zero retired (.xlsx/.md/.pdf/.docx) or stale files remain
    _purge_stale_outputs(out_dir, keep_paths)

    data_path = out_dir / "data.json"
    deliverables.append({"kind": "data_json", "title": "结构化分析数据包", "path": str(data_path)})
    bundle["deliverables"] = deliverables
    data_path.write_text(json_dumps(bundle, pretty=True), encoding="utf-8")

    gate = verify_directory(out_dir)
    return {
        "ok": gate["ok"],
        "output_dir": str(out_dir),
        "scenario_mode": (bundle.get("data_source") or {}).get("scenario_mode", "multi_benchmark"),
        "ai_insights_applied": bool((bundle.get("data_source") or {}).get("ai_insights_applied")),
        "deliverables": deliverables,
        "verify_gate": gate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="V3 Step 2: Compile data.json (+ optional ai_insights.json) into HTML + PPTX + data.json deliverables."
    )
    parser.add_argument("--input", required=True, help="Input data.json path")
    parser.add_argument("--insights", help="Optional ai_insights.json from host AI agent")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--pdf", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    payload = json.loads(pathlib.Path(args.input).expanduser().resolve().read_text(encoding="utf-8"))
    ai_ins = json.loads(pathlib.Path(args.insights).expanduser().resolve().read_text(encoding="utf-8")) if args.insights else None
    res = compile_deliverables(payload, pathlib.Path(args.output_dir), ai_insights=ai_ins, emit_pdf=args.pdf)
    print_json(res)
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
