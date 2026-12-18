#!/usr/bin/env python3
"""Offline interactive Competitive Radar & Matrix Sandbox HTML generator."""
from __future__ import annotations

import html
import json
import pathlib
from typing import Any, Dict, List, Mapping

from competitor_benchmark import build_competitor_benchmark_model, enrich_benchmark_structural_ratios
from comp_forensics import build_comp_forensics
from static_charts import embed_static_charts


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else "-"), quote=True)


def _short_label(name: Any, limit: int = 9) -> str:
    s = str(name or "-").strip()
    for suf in ("股份有限公司", "有限责任公司", "有限公司"):
        if s.endswith(suf) and len(s) > len(suf) + 2:
            s = s[: -len(suf)]
            break
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _chart_block(title: str, chart_type: str, spec: Dict[str, Any]) -> str:
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    return (
        '<div class="chart-card">'
        f'<div class="panel-title">{_esc(title)}</div>'
        f'<div class="chart-canvas" data-chart="{_esc(chart_type)}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def _chart_specs(model: Mapping[str, Any]) -> List[tuple[str, str, Dict[str, Any]]]:
    specs: List[tuple[str, str, Dict[str, Any]]] = []
    mode = model.get("mode", "single_baseline")
    entities = list(model.get("entities") or [])
    radar = model.get("radar") or {}

    if mode == "multi_benchmark" and radar.get("indicators") and radar.get("series"):
        specs.append((
            "7 维能力样本池相对刻度雷达（非行业排名）",
            "radar",
            {
                "type": "radar",
                "indicators": radar["indicators"],
                "series": [{"name": s["name"], "value": s["value"]} for s in radar["series"]],
            },
        ))
        if any(e.get("patent_total") is not None for e in entities):
            specs.append((
                "核验专利总量横向对比（件）",
                "bar",
                {
                    "type": "bar",
                    "orient": "v",
                    "names": [_short_label(e["name"], 10) for e in entities],
                    "values": [float(e.get("patent_total") or 0) for e in entities],
                },
            ))
        inv_pairs = [
            (_short_label(e["name"], 9), float(e["inv_patent_ratio_num"]))
            for e in entities
            if isinstance(e.get("inv_patent_ratio_num"), (int, float))
        ]
        if inv_pairs:
            specs.append((
                "结构性质量比率：发明专利占比对比（约%）",
                "bar",
                {
                    "type": "bar",
                    "orient": "h",
                    "names": [p[0] for p in inv_pairs][::-1],
                    "values": [p[1] for p in inv_pairs][::-1],
                },
            ))
        else:
            tm_pairs = [
                (_short_label(e["name"], 9), float(e["tm_valid_ratio_num"]))
                for e in entities
                if isinstance(e.get("tm_valid_ratio_num"), (int, float))
            ]
            if tm_pairs:
                specs.append((
                    "结构性质量比率：有效商标率对比（约%）",
                    "bar",
                    {
                        "type": "bar",
                        "orient": "h",
                        "names": [p[0] for p in tm_pairs][::-1],
                        "values": [p[1] for p in tm_pairs][::-1],
                    },
                ))
        if any(e.get("winbid_total") is not None for e in entities):
            specs.append((
                "市场累计中标统计横向对比（次）",
                "bar",
                {
                    "type": "bar",
                    "orient": "v",
                    "names": [_short_label(e["name"], 10) for e in entities],
                    "values": [float(e.get("winbid_total") or 0) for e in entities],
                },
            ))
        elif any(e.get("bidding_total") is not None for e in entities):
            specs.append((
                "市场招投标活跃度横向对比（条）",
                "bar",
                {
                    "type": "bar",
                    "orient": "v",
                    "names": [_short_label(e["name"], 10) for e in entities],
                    "values": [float(e.get("bidding_total") or 0) for e in entities],
                },
            ))
        rec_pairs = [
            (_short_label(e["name"], 9), float(e["rec_current_jobs"]))
            for e in entities
            if isinstance(e.get("rec_current_jobs"), (int, float))
        ]
        if len(rec_pairs) >= 2:
            specs.append((
                "人才招聘情况：在招岗位规模对比（个）",
                "bar",
                {
                    "type": "bar",
                    "orient": "h",
                    "names": [p[0] for p in rec_pairs][::-1],
                    "values": [p[1] for p in rec_pairs][::-1],
                },
            ))
    elif entities:
        e0 = entities[0]
        names = ["专利总数", "有效商标", "资质证书", "招投标总量", "已判定情感舆情数"]
        raw_vals = [
            e0.get("patent_total"), e0.get("tm_valid"), e0.get("cert_total"),
            e0.get("bidding_total"), e0.get("news_total"),
        ]
        pairs = [(n, float(v)) for n, v in zip(names, raw_vals) if isinstance(v, (int, float))]
        if pairs:
            specs.append((
                f"{e0['name']} · 外部域公开事实数量统计（无排名对比）",
                "bar",
                {
                    "type": "bar",
                    "orient": "h",
                    "names": [p[0] for p in pairs][::-1],
                    "values": [p[1] for p in pairs][::-1],
                },
            ))
        ratio_pairs = [
            (lbl, float(e0[k]))
            for lbl, k in (
                ("发明专利占比(约%)", "inv_patent_ratio_num"),
                ("有效商标率(约%)", "tm_valid_ratio_num"),
                ("近一年获证活跃度(约%)", "cert_active_ratio_num"),
            )
            if isinstance(e0.get(k), (int, float))
        ]
        if ratio_pairs:
            specs.append((
                f"{e0['name']} · 结构性质量比率（约%）",
                "bar",
                {
                    "type": "bar",
                    "orient": "h",
                    "names": [p[0] for p in ratio_pairs][::-1],
                    "values": [p[1] for p in ratio_pairs][::-1],
                },
            ))
        pos, neu, neg = e0.get("news_positive"), e0.get("news_neutral"), e0.get("news_negative")
        s_items = [
            {"name": k, "value": int(v)}
            for k, v in (("正面", pos), ("中立", neu), ("负面(单列核验)", neg))
            if isinstance(v, int) and v >= 0
        ]
        if s_items and any(x["value"] > 0 for x in s_items):
            specs.append((
                "舆情情感分布统计（负面不抵消）",
                "pie",
                {"type": "pie", "donut": True, "data": s_items},
            ))
    return specs


def render_sandbox_html(payload: Mapping[str, Any]) -> str:
    """Render standalone offline Competitive Radar & Matrix Sandbox HTML."""
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    en = ds.get("enabled_modules") or {}
    dry_run = bool(ds.get("dry_run"))
    model = core.get("competitor_benchmark") or build_competitor_benchmark_model(payload, dry_run=dry_run)
    model = enrich_benchmark_structural_ratios(dict(model))
    forensics = core.get("comp_forensics")
    deep_on = bool(
        forensics.get("deep_probe_enabled")
        if isinstance(forensics, Mapping) and "deep_probe_enabled" in forensics
        else en.get("deep_probe_enabled", True)
    )
    if not isinstance(forensics, Mapping):
        forensics = build_comp_forensics(model, dry_run=dry_run, deep_probe_enabled=deep_on)
    elif not any(g.get("metric") == "发明专利占比" for g in (forensics.get("gap_matrix") or [])):
        forensics = build_comp_forensics(
            model,
            probe_result={
                "probed_entities": forensics.get("probed_entities", 0),
                "hidden_links": forensics.get("hidden_links", []),
                "bidding_clashes": forensics.get("bidding_clashes", []),
                "bidding_overlap": forensics.get("bidding_overlap", {}),
                "errors": forensics.get("probe_errors", []),
            },
            dry_run=dry_run,
            deep_probe_enabled=deep_on,
        )
    hygiene_text = str((ds.get("data_hygiene") or {}).get("summary_text") or "")
    mode = model.get("mode", "single_baseline")
    entities: List[Dict[str, Any]] = list(model.get("entities") or [])
    entity_names: List[str] = list(model.get("entity_names") or [])
    matrix_rows: List[Dict[str, Any]] = list(model.get("matrix_rows") or [])
    battlecards: List[Dict[str, Any]] = list(model.get("battlecards") or [])
    auto_peers: List[Dict[str, Any]] = list(model.get("auto_peers_discovered") or [])
    primary_name = str(model.get("primary_name") or "目标企业")

    categories_opt = []
    for r in matrix_rows:
        if r["category"] not in categories_opt:
            categories_opt.append(r["category"])

    chart_blocks = [_chart_block(t, k, s) for t, k, s in _chart_specs(model)]
    if len(chart_blocks) < 2:
        qr = (payload.get("data_source") or {}).get("quality_report") or {}
        cov = int(qr.get("coverage_pct") or 0)
        pop, tot = qr.get("populated_sections", 0), qr.get("total_sections", 0)
        chart_blocks.append(
            _chart_block(
                "本次报告的章节覆盖",
                "gauge",
                {"type": "gauge", "value": cov, "max": 100, "level": f"覆盖 {cov}%（{pop}/{tot} 节）"},
            )
        )
    charts_html = f'<section class="charts-grid" id="comp-charts" aria-label="比较图表">{"".join(chart_blocks)}</section>'

    if battlecards:
        bc_html = "".join(
            '<article class="bc-card">'
            f'<div class="bc-head"><strong>{_esc(b["enterprise"])}</strong>'
            f'<small>章节覆盖 {b["coverage_pct"]}%</small></div>'
            f'<div class="bc-row"><b>这家企业数值较高的指标：</b>{_esc(b["higher_count_facts"])}</div>'
            f'<div class="bc-row"><b>研究企业数值较高的指标：</b>{_esc(b["primary_higher_facts"])}</div>'
            f'<div class="bc-row"><b>司法记录与数据缺口：</b>{_esc(b["risk_and_gaps"])}</div>'
            f'<div class="bc-row"><b>采购、招聘与资质：</b>{_esc(b["field_focus"])}</div>'
            '</article>'
            for b in battlecards
        )
    else:
        bc_html = '<div class="empty-tip">补充对比企业名单后可查看各企业的指标差异。</div>'

    entity_checkboxes = "".join(
        f'<label class="fcheck"><input type="checkbox" class="ent-toggle" value="{_esc(en)}" checked> {_esc(en)}</label>'
        for en in entity_names
    )

    th_entities = "".join(f"<th data-entity='{_esc(en)}'>{_esc(en)}</th>" for en in entity_names)
    init_rows = "".join(
        "<tr>"
        f"<td><span class='badge'>{_esc(r['category'])}</span></td>"
        f"<td><strong>{_esc(r['metric'])}</strong></td>"
        f"<td>{_esc(r['unit'])}</td>"
        + "".join(f"<td>{_esc(r['displays'].get(en, '-'))}</td>" for en in entity_names)
        + "</tr>"
        for r in matrix_rows
    )

    model_json = json.dumps(
        {"entities": entity_names, "rows": matrix_rows},
        ensure_ascii=False,
    ).replace("<", "\\u003c").replace("</script", "<\\/script")

    hygiene_bar = f'<div class="hygiene-bar"><strong>数据问题及处理：</strong>{_esc(hygiene_text)}</div>' if hygiene_text else ""

    auto_peer_html = ""
    if auto_peers:
        ap_trs = "".join(
            f'<tr><td><strong>{_esc(p.get("enterprise"))}</strong></td>'
            f'<td><span class="badge">{_esc(p.get("project_name"))}</span></td>'
            f'<td>{_esc(p.get("financing_series"))}</td>'
            f'<td>{_esc(p.get("intro"))}</td></tr>'
            for p in auto_peers
        )
        auto_peer_html = (
            '<section class="table-card">'
            f'<div class="panel-title">同赛道竞品自动发现清单（已纳入 {len(auto_peers)} 家相似项目主体）</div>'
            '<table><thead><tr><th>纳入比较的企业</th><th>相似项目简称</th><th>融资轮次</th><th>业务简介</th></tr></thead>'
            f'<tbody>{ap_trs}</tbody></table></section>'
        )

    # Terminal Bidding Client Overlap & Exclusive Strongholds section
    ov = forensics.get("bidding_overlap") if isinstance(forensics.get("bidding_overlap"), Mapping) else {}
    overlaps = list(ov.get("overlapping_buyers") or forensics.get("bidding_clashes") or [])
    strongholds = list(ov.get("exclusive_strongholds") or [])
    funnel = list(ov.get("bid_funnel") or [])
    ag_filt = int(ov.get("agencies_filtered_total") or 0)
    ent_by_name = {e["name"]: e for e in entities}

    buyer_overlap_html = ""
    if mode == "multi_benchmark" and (overlaps or strongholds or funnel):
        funnel_html = ""
        if funnel:
            f_trs = "".join(
                "<tr>"
                f"<td><strong>{_esc(f.get('entity'))}</strong></td>"
                f"<td>{_esc((ent_by_name.get(f.get('entity')) or {}).get('winbid_total') if (ent_by_name.get(f.get('entity')) or {}).get('winbid_total') is not None else '-')}</td>"
                f"<td>{_esc((ent_by_name.get(f.get('entity')) or {}).get('bidding_total') if (ent_by_name.get(f.get('entity')) or {}).get('bidding_total') is not None else '-')}</td>"
                f"<td>{_esc(f.get('sample_count'))}</td>"
                f"<td>{_esc(f.get('vendor_wins'))} / {_esc(f.get('vendor_candidates'))} / {_esc(f.get('buyer_tenders'))}</td>"
                f"<td>{_esc(f.get('sample_win_rate_display'))}</td>"
                f"<td>{_esc(f.get('unique_terminal_buyers'))}</td>"
                f"<td>{_esc(f.get('agencies_filtered'))}</td>"
                "</tr>"
                for f in funnel
            )
            funnel_html = (
                '<div style="font-size:12px;font-weight:700;margin:6px 0;">一、各企业的招投标记录和样本范围</div>'
                '<table><thead><tr><th>对比主体</th><th>累计中标(全量)</th><th>标讯总量</th><th>本次采样条数</th>'
                '<th>中标/候选/甲方招标</th><th>样本中标占比</th><th>终端采购方数</th><th>排除的代理记录</th></tr></thead>'
                f'<tbody>{f_trs}</tbody></table>'
            )

        if overlaps:
            ov_trs = "".join(
                f'<tr><td><strong>{_esc(c.get("buyer"))}</strong></td>'
                f'<td>{_esc(c.get("region") or "-")}</td>'
                f'<td><span class="badge warn">{_esc(c.get("participants"))}</span></td>'
                f'<td>{_esc(c.get("total_bids"))}</td>'
                f'<td>{_esc(c.get("latest_date") or "-")}</td>'
                f'<td>{_esc(c.get("subjects") or c.get("sample_projects") or "-")}</td></tr>'
                for c in overlaps[:20]
            )
            ov_table_html = (
                f'<div style="font-size:12px;font-weight:700;margin:14px 0 6px;">二、样本中共同出现的终端采购方（共 {len(overlaps)} 家，列出前 {min(20, len(overlaps))} 家，已排除代理记录 {ag_filt} 条）</div>'
                '<table><thead><tr><th>重合终端采购单位</th><th>地区</th><th>各方中标/参标对照</th><th>合计频次</th><th>最近日期</th><th>代表中标标的</th></tr></thead>'
                f'<tbody>{ov_trs}</tbody></table>'
            )
        else:
            ov_table_html = (
                f'<div class="notice" style="margin-top:12px;"><strong>共同采购方核查结果：</strong>'
                f'{_esc(ov.get("sample_overlap_label") or "终端采购方交集待核")}。</div>'
            )

        sh_html = ""
        if strongholds:
            sh_trs = "".join(
                f'<tr><td><span class="badge">{_esc(_short_label(s.get("entity"), 10))}</span></td>'
                f'<td><strong>{_esc(s.get("buyer"))}</strong></td>'
                f'<td>{_esc(s.get("region") or "-")}</td>'
                f'<td>{_esc(s.get("bid_count"))}（中标 {_esc(s.get("win_count"))}）</td>'
                f'<td>{_esc(s.get("latest_date") or "-")}</td>'
                f'<td>{_esc(s.get("subjects") or "-")}</td></tr>'
                for s in strongholds[:15]
            )
            sh_html = (
                f'<div style="font-size:12px;font-weight:700;margin:14px 0 6px;">三、各企业在样本中单独出现的终端采购方（共 {len(strongholds)} 家，列出前 {min(15, len(strongholds))} 家）</div>'
                '<table><thead><tr><th>所属主体</th><th>单独命中的采购单位</th><th>地区</th><th>频次(中标数)</th><th>最近日期</th><th>代表标的</th></tr></thead>'
                f'<tbody>{sh_trs}</tbody></table>'
            )

        buyer_overlap_html = (
            '<section class="table-card" id="comp-buyer-overlap">'
            f'<div class="panel-title">样本中共同或单独出现的终端采购方（{_esc(ov.get("sample_overlap_label") or "终端采购方交集待核")}）</div>'
            f'{funnel_html}{ov_table_html}{sh_html}'
            '</section>'
        )

    gap_trs = "".join(
        f'<tr><td><span class="badge">{_esc("发明专利授权" if g["dimension"] == "专利硬核质量" else g["dimension"])}</span></td>'
        f'<td><strong>{_esc(g["metric"])}</strong></td>'
        f'<td>{_esc(g["primary_val"])}</td><td>{_esc(g["peer_avg"])}</td>'
        f'<td>{_esc(g["peer_extreme"])}</td><td>{_esc(g["position"])}</td></tr>'
        for g in (forensics.get("gap_matrix") or [])
    )
    cad_trs = "".join(
        f'<tr><td><strong>{_esc(c.get("entity"))}</strong></td>'
        f'<td><span class="badge">{_esc(c.get("role"))}</span></td>'
        f'<td>{_esc(c.get("inv_quality_ratio"))} / {_esc(c.get("inv_all_ratio", "-"))}</td>'
        f'<td>{_esc(c.get("tm_class_display", "-"))}</td>'
        f'<td>{_esc(c.get("ent_qual_total", "-"))}（国家级 {_esc(c.get("nat_qual_count", "-"))}）</td>'
        f'<td>{_esc(c.get("ranking_count", "-"))}</td>'
        f'<td>{_esc(c.get("rec_current_jobs", "-"))} 岗 ｜ {_esc(c.get("rec_avg_salary", "-"))}</td>'
        f'<td>{_esc(c.get("qual_highlights", "-"))}</td></tr>'
        for c in (forensics.get("expansion_cadence") or [])
    )
    cad_section = (
        '<div style="font-size:12px;font-weight:700;margin:14px 0 6px;">发明专利、商标类别、资质与招聘</div>'
        '<table><thead><tr><th>企业名称</th><th>角色</th><th>发明授权/总占比</th><th>45类商标覆盖</th><th>权威资质认定</th><th>上榜数</th><th>在招岗位与均薪</th><th>代表权威资质</th></tr></thead>'
        f'<tbody>{cad_trs}</tbody></table>'
    ) if cad_trs else ""
    l3_html = (
        '<section class="table-card">'
        '<div class="panel-title">研究企业与对比样本的指标差异</div>'
        '<table><thead><tr><th>分析维度</th><th>指标</th><th>研究企业</th><th>对比样本均值</th><th>样本极值</th><th>数值位置</th></tr></thead>'
        f'<tbody>{gap_trs}</tbody></table>{cad_section}</section>'
    ) if gap_trs else ""

    # Hidden Equity & Executive Links — STRICTLY omitted when deep_on=False
    l4_html = ""
    if deep_on:
        hlinks = list(forensics.get("hidden_links") or [])
        probed_n = int(forensics.get("probed_entities") or 0)
        hl_trs = "".join(
            f'<tr><td><strong>{_esc(x["pair"])}</strong></td>'
            f'<td><span class="badge warn">{_esc(x["link_type"])}</span></td>'
            f'<td>{_esc(x["severity"])}</td><td>{_esc(x["evidence"])}</td></tr>'
            for x in hlinks
        ) or f'<tr><td colspan="4" style="color:var(--muted);">{"已核验 " + str(probed_n) + " 家企业的股权和主要人员，现有公开记录中未发现关联。" if probed_n >= 2 else "此项需比较至少两家企业的股权与主要人员。"}</td></tr>'
        l4_html = (
            '<section class="table-card">'
            f'<div class="panel-title">对比企业的股权与人员关联（发现 {len(hlinks)} 组）</div>'
            f'<table><thead><tr><th>涉及企业</th><th>关联类型</th><th>核查分类</th><th>核验证据</th></tr></thead><tbody>{hl_trs}</tbody></table>'
            '</section>'
        )

    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""
    peers = [name for name in entity_names if name != primary_name]
    presentation = "pair" if len(peers) == 1 else "peers" if peers else "single"
    page_title = {"pair": "两家企业对照", "peers": "同业样本比较", "single": "企业公开指标"}[presentation]
    opening = {
        "pair": "并列查看两家的专利、公开中标和招聘情况，再浏览完整指标。",
        "peers": f"以研究企业为主线，比较本次选入的 {len(peers)} 家企业。",
        "single": "本次仅查询一家企业，以下整理了当前可核对的公开指标。",
    }[presentation]
    featured_metrics = (
        ("发明授权数", "发明授权"),
        ("累计中标统计(全量)", "累计中标"),
        ("在招岗位数", "在招岗位"),
    )
    featured_rows = []
    headline_names = [primary_name, *peers[:4]]
    if peers:
        for key, label in featured_metrics:
            row = next((r for r in matrix_rows if r["metric"] == key), None)
            if not row:
                continue
            displays = [row["displays"].get(name, "-") for name in headline_names]
            if not any(value not in (None, "", "-") for value in displays):
                continue
            cells = "".join(f"<td>{_esc(value)}</td>" for value in displays)
            featured_rows.append(f'<tr><th scope="row">{label}（{_esc(row["unit"])}）</th>{cells}</tr>')
    featured_summary = ""
    if featured_rows:
        headers = "".join(f'<th scope="col">{_esc(name)}</th>' for name in headline_names)
        scope = " · 此处列出部分企业" if len(peers) > 4 else ""
        featured_summary = (
            '<div class="featured-comparison"><table><caption>主要公开指标'
            f'{scope}</caption><thead><tr><th scope="col">指标</th>{headers}</tr></thead>'
            f'<tbody>{"".join(featured_rows)}</tbody></table></div>'
        )
    elif peers:
        featured_summary = '<p class="comparison-roster">对比企业：' + "、".join(_esc(name) for name in headline_names[1:]) + "</p>"
    report_date = str(ds.get("generated_at") or "").split("T", 1)[0]
    report_meta = " · ".join(part for part in (f"数据整理于 {report_date}" if report_date else "", "示例数据" if dry_run else "") if part)
    html_doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(primary_name)} · {page_title}</title>
<style>
:root {{
  --bg:#f4f7fb; --card:#ffffff; --ink:#0f172a; --muted:#64748b;
  --navy:#0b2545; --accent:#1d4ed8; --border:#dbe5f0; --badge:#e8f1fc; --badge-fg:#0b3b75;
}}
body.theme-dark {{
  --bg:#09111f; --card:#101c30; --ink:#e2e8f0; --muted:#94a3b8;
  --navy:#1d4ed8; --accent:#38bdf8; --border:#1e304d; --badge:#172b4d; --badge-fg:#93c5fd;
}}
*{{box-sizing:border-box;}}
body{{margin:0;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;background:var(--bg);color:var(--ink);line-height:1.5;}}
.topbar{{max-width:1360px;margin:auto;padding:28px 24px 20px;border-bottom:1px solid var(--border);}}
body[data-presentation="pair"]{{--bg:#f1f6f3;--navy:#1c4a40;--accent:#17634f;--border:#c9ded3;}}
body[data-presentation="peers"]{{--bg:#f3f4f7;--navy:#262e51;--accent:#445490;--border:#d7dce7;}}
body.theme-dark[data-presentation]{{--bg:#101921;--navy:#c0d4e8;--accent:#8acdd8;--border:#374b5b;}}
body[data-presentation="pair"] .topbar{{display:grid;grid-template-columns:minmax(230px,1fr) minmax(0,1.6fr);gap:18px 30px;align-items:start;}}
body[data-presentation="peers"] .topbar{{border-top:5px solid var(--accent);}}
.topbar h1{{margin:3px 0 10px;font-size:clamp(25px,3.8vw,41px);line-height:1.22;letter-spacing:-.025em;overflow-wrap:anywhere;}}
.topbar .report-kind{{font-size:13px;font-weight:700;letter-spacing:.1em;color:var(--accent);margin:0;}}
.sub,.comparison-roster{{font-size:14px;color:var(--muted);margin:0;}}
.topbar .sample{{margin:.55em 0 0;font-size:13px;color:var(--muted);}}
.featured-comparison{{overflow-x:auto;min-width:0;}}
body[data-presentation="peers"] .featured-comparison{{margin-top:17px;}}
.featured-comparison caption{{text-align:left;color:var(--accent);font-weight:700;font-size:13px;padding-bottom:7px;}}
.featured-comparison table{{table-layout:fixed;background:var(--card);font-variant-numeric:tabular-nums;}}
.featured-comparison :is(th,td){{white-space:normal;overflow-wrap:anywhere;vertical-align:top;}}
.featured-comparison td{{font-size:clamp(14px,2.3vw,23px);color:var(--navy);font-weight:700;}}
.report-links,.actions{{display:flex;gap:7px 15px;flex-wrap:wrap;align-items:center;}}
body:not([data-presentation="pair"]) .topbar :is(.actions,.report-links){{margin-top:13px;}}
.report-links a{{font-size:13px;font-weight:650;color:var(--accent);text-underline-offset:3px;}}
.btn{{border:1px solid var(--border);background:var(--card);color:var(--ink);padding:6px 12px;border-radius:3px;cursor:pointer;font-size:12px;}}
.btn:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible{{outline:2px solid var(--accent);outline-offset:3px;}}
.wrap{{max-width:1360px;margin:0 auto;padding:22px 24px 40px;display:flex;flex-direction:column;gap:20px;}}
section[id]{{scroll-margin-top:75px;}}
body[data-presentation] #v2-data-insights{{width:100%;margin:0;max-width:none;padding:15px;
  background:var(--card);border:0;border-top:2px solid var(--accent);border-radius:0;box-shadow:none;}}
body[data-presentation] #v2-data-insights .v2-ins-title{{color:var(--navy);}}
body[data-presentation] #v2-data-insights .v2-ins-item{{border-radius:0;}}
body[data-presentation] .v2-quicknav{{box-shadow:none;background:var(--card);}}
body[data-presentation] .v2-qlink{{color:var(--ink);border-color:var(--border);border-radius:3px;}}
@media(max-width:700px){{body[data-presentation] .v2-quicknav{{position:static;}}}}
.notice,.hygiene-bar{{border-left:2px solid var(--accent);padding:3px 12px;color:var(--muted);font-size:13px;}}
.charts-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,425px),1fr));gap:16px;}}
.chart-card,.bc-section,.table-card{{min-width:0;background:var(--card);border-top:1px solid var(--border);padding:14px;}}
.panel-title{{color:var(--navy);font-size:16px;font-weight:700;margin:0 0 10px;}}
.filter-bar{{border-bottom:1px solid var(--border);padding:3px 0 12px;margin-bottom:10px;display:flex;flex-wrap:wrap;gap:12px;align-items:end;}}
.fgroup{{display:flex;flex-direction:column;gap:4px;min-width:min(100%,145px);}}
.entity-filter{{flex:1 1 270px;}}
.fgroup label,.entity-filter>span{{font-size:12px;color:var(--muted);font-weight:600;}}
.fgroup select,.fgroup input[type="text"]{{padding:7px 10px;border:1px solid var(--border);border-radius:3px;background:var(--bg);color:var(--ink);font-size:13px;}}
.fgroup .fcheck{{display:inline-flex;align-items:baseline;gap:5px;font-size:12px;margin-right:10px;color:var(--ink);}}
.bc-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:16px;margin-top:8px;}}
.bc-card{{border-top:1px solid var(--border);padding:12px 0;}}
.bc-head{{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin-bottom:6px;}}
.bc-head small{{color:var(--muted);white-space:nowrap;}}
.bc-row{{font-size:13px;margin-top:7px;overflow-wrap:anywhere;}}
.table-card{{overflow-x:auto;}}
table{{width:100%;border-collapse:collapse;font-size:13px;}}
th,td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
th{{background:var(--bg);color:var(--navy);text-align:left;}}
#comp-matrix thead th{{min-width:90px;}}
#comp-matrix thead th:nth-child(3){{min-width:65px;}}
.badge{{font-size:12px;font-weight:650;color:var(--ink);}}
.empty-tip,.table-note{{font-size:13px;color:var(--muted);margin:4px 0 10px;}}
@media(max-width:750px){{
  body[data-presentation="pair"] .topbar{{grid-template-columns:minmax(0,1fr);gap:13px;}}
  .topbar{{padding:22px 15px 16px;}}.wrap{{padding:16px 12px 28px;gap:16px;}}
  .featured-comparison :is(th,td){{padding:6px;}}section[id]{{scroll-margin-top:12px;}}
}}
@media(max-width:520px){{body[data-presentation="peers"] .featured-comparison table{{min-width:400px;}}}}
@media print{{
  .filter-bar,.actions,.report-links{{display:none !important;}}
  .topbar,.wrap{{max-width:none;padding:0;}}.topbar{{break-inside:avoid;margin-bottom:7mm;}}
  .table-card,.featured-comparison{{overflow:visible;}}
}}
</style>
</head>
<body data-presentation="{presentation}">
<header class="topbar">
  <div>
    <p class="report-kind">{page_title}</p>
    <h1>{_esc(primary_name)}</h1>
    <p class="sub">{opening}</p>
    {f'<p class="sample">{_esc(report_meta)}</p>' if report_meta else ''}
  </div>
  {featured_summary}
  <nav class="report-links" aria-label="报告章节">
    <a href="#comp-matrix">指标明细</a><a href="#comp-charts">比较图表</a>
    {'<a href="#comp-buyer-overlap">终端采购方</a>' if buyer_overlap_html else ''}
    {'<a href="#comp-differences">企业差异</a>' if battlecards else ''}
  </nav>
  <div class="actions">
    <button class="btn" id="btnTheme" type="button">切换深浅主题</button>
    <button class="btn" id="btnCsv" type="button">导出指标 CSV</button>
    <button class="btn" onclick="window.print()" type="button">打印或另存 PDF</button>
  </div>
</header>
<main class="wrap">
  <div class="notice"><strong>比较范围：</strong>{_esc(model.get('methodology_note'))}</div>
  {hygiene_bar}
  {auto_peer_html}
  {charts_html}
  {buyer_overlap_html}
  {l3_html}
  {l4_html}
  <section class="table-card" id="comp-matrix">
    <h2 class="panel-title">公开指标明细（<span id="tblCount">{len(matrix_rows)}</span> 项）</h2>
    <p class="table-note">空缺用 “-” 标示，数值 0 表示来源记录为零。</p>
    <div class="filter-bar">
      <div class="fgroup"><label for="fCat">指标分类</label><select id="fCat"><option value="">全部分类</option>{"".join(f"<option value='{_esc(c)}'>{_esc(c)}</option>" for c in categories_opt)}</select></div>
      <div class="fgroup entity-filter"><span>显示企业</span><div>{entity_checkboxes}</div></div>
      <div class="fgroup"><label for="fKw">指标关键词</label><input id="fKw" type="text" placeholder="如专利、商标、招聘"></div>
    </div>
    <table>
      <thead><tr id="tblHead"><th>分类</th><th>指标</th><th>单位</th>{th_entities}</tr></thead>
      <tbody id="tblBody">{init_rows}</tbody>
    </table>
  </section>
  <section class="bc-section" id="comp-differences">
    <h2 class="panel-title">各企业与研究企业的差异</h2>
    <div class="bc-grid">{bc_html}</div>
  </section>
</main>
<script>
const BENCH_DATA = {model_json};
(function(){{
  const elCat=document.getElementById('fCat'), elKw=document.getElementById('fKw'),
        tHead=document.getElementById('tblHead'), tBody=document.getElementById('tblBody');
  function esc(s){{return String(s??'').replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));}}
  function activeEntities(){{
    return Array.from(document.querySelectorAll('.ent-toggle')).filter(cb=>cb.checked).map(cb=>cb.value);
  }}
  function render(){{
    const cat=elCat.value, kw=elKw.value.trim().toLowerCase();
    const ents=activeEntities();
    const rows=BENCH_DATA.rows.filter(r=>{{
      if(cat && r.category!==cat) return false;
      if(kw && !(r.category+' '+r.metric).toLowerCase().includes(kw)) return false;
      return true;
    }});
    document.getElementById('tblCount').textContent=rows.length;
    tHead.innerHTML='<th>分类</th><th>指标</th><th>单位</th>'+ents.map(e=>`<th>${{esc(e)}}</th>`).join('');
    tBody.innerHTML=rows.map(r=>'<tr><td><span class="badge">'+esc(r.category)+'</span></td><td><strong>'+esc(r.metric)+'</strong></td><td>'+esc(r.unit)+'</td>'+ents.map(e=>'<td>'+esc(r.displays[e]??'-')+'</td>').join('')+'</tr>').join('');
  }}
  elCat.addEventListener('input',render);
  elKw.addEventListener('input',render);
  document.querySelectorAll('.ent-toggle').forEach(cb=>cb.addEventListener('change',render));
  document.getElementById('btnTheme').onclick=()=>document.body.classList.toggle('theme-dark');
  document.getElementById('btnCsv').onclick=()=>{{
    const ents=activeEntities();
    const head=['维度分类','核验指标','单位/口径'].concat(ents);
    const lines=[head.join(',')].concat(BENCH_DATA.rows.map(r=>[r.category,r.metric,r.unit].concat(ents.map(e=>r.displays[e]??'-')).map(v=>'"'+String(v??'').replace(/"/g,'""')+'"').join(',')));
    const blob=new Blob(['\\uFEFF'+lines.join('\\n')],{{type:'text/csv;charset=utf-8;'}});
    const a=document.createElement('a'); a.href=URL.createObjectURL(blob); a.download='竞品横向对标矩阵.csv'; a.click();
  }};
}})();
</script>
<script>{vendor_js}</script>
<script>
(function(){{
  if(typeof echarts==='undefined'||typeof handaasChartOption!=='function') return;
  document.querySelectorAll('.chart-frame').forEach(function(frame){{
    var el=frame.querySelector('.chart-canvas');
    if(!el) return;
    try{{
      var spec=JSON.parse(el.getAttribute('data-spec')||'{{}}');
      var opt=handaasChartOption(spec);
      if(!opt) return;
      var chart=echarts.init(el,null,{{renderer:'svg'}});
      chart.setOption(opt);
      frame.setAttribute('data-chart-state','interactive');
      var st=frame.querySelector('.chart-status');
      if(st) st.textContent='交互视图已就绪';
    }}catch(e){{}}
  }});
}})();
</script>
</body>
</html>"""
    return embed_static_charts(html_doc, vendor_path)
