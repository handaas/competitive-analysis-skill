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
        if any(e.get("bidding_total") is not None for e in entities):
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
    elif entities:
        e0 = entities[0]
        names = ["专利总数", "有效商标", "资质证书", "招投标总量", "舆情总量"]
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
                "竞品横向证据覆盖度（不替代主观定级）",
                "gauge",
                {"type": "gauge", "value": cov, "max": 100, "level": f"覆盖 {cov}%（{pop}/{tot} 节）"},
            )
        )
    charts_html = f'<section class="charts-grid">{"".join(chart_blocks)}</section>'

    if battlecards:
        bc_html = "".join(
            '<div class="bc-card">'
            f'<div class="bc-head"><strong>{_esc(b["enterprise"])}</strong>'
            f'<span class="badge">{_esc(b["source_tag"])} · 覆盖 {b["coverage_pct"]}%</span></div>'
            f'<div class="bc-row"><b>较主企较高指标：</b>{_esc(b["higher_count_facts"])}</div>'
            f'<div class="bc-row"><b>主企较高指标：</b>{_esc(b["primary_higher_facts"])}</div>'
            f'<div class="bc-row"><b>风险与缺口：</b>{_esc(b["risk_and_gaps"])}</div>'
            f'<div class="bc-row"><b>核查重点：</b>{_esc(b["field_focus"])}</div>'
            '</div>'
            for b in battlecards
        )
    else:
        bc_html = '<div class="empty-tip">单企业基线模式不生成竞品 Battlecard；补充对标竞品名单后即可展开逐家攻防卡片。</div>'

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

    hygiene_bar = f'<div class="hygiene-bar"><strong>首步数据核查：</strong>{_esc(hygiene_text)}</div>' if hygiene_text else ""

    gap_trs = "".join(
        f'<tr><td><span class="badge">{_esc(g["dimension"])}</span></td>'
        f'<td><strong>{_esc(g["metric"])}</strong></td>'
        f'<td>{_esc(g["primary_val"])}</td><td>{_esc(g["peer_avg"])}</td>'
        f'<td>{_esc(g["peer_extreme"])}</td><td>{_esc(g["position"])}</td></tr>'
        for g in (forensics.get("gap_matrix") or [])
    )
    cad_trs = "".join(
        f'<tr><td><strong>{_esc(c.get("entity"))}</strong></td>'
        f'<td><span class="badge">{_esc(c.get("role"))}</span></td>'
        f'<td>{_esc(c.get("inv_quality_ratio"))}</td>'
        f'<td>{_esc(c.get("tm_valid_ratio"))}</td>'
        f'<td>{_esc(c.get("cert_active_ratio"))}</td>'
        f'<td>{_esc(c.get("cert_recent_year"))}</td>'
        f'<td>{_esc(c.get("bidding_total"))}</td></tr>'
        for c in (forensics.get("expansion_cadence") or [])
    )
    cad_section = (
        '<div style="font-size:12px;font-weight:700;margin:14px 0 6px;">结构性质量比率与扩张动能对照（标“约”为基于原始数量推算，避免唯体量偏差）</div>'
        '<table><thead><tr><th>企业名称</th><th>角色</th><th>发明专利占比</th><th>有效商标率</th><th>近一年获证活跃度</th><th>近一年获证数</th><th>招投标总量</th></tr></thead>'
        f'<tbody>{cad_trs}</tbody></table>'
    ) if cad_trs else ""
    l3_html = (
        '<section class="table-card">'
        '<div class="panel-title">客观多维差距矩阵与结构性质量观察（缺失原样标“-”不补0）</div>'
        '<table><thead><tr><th>分析维度</th><th>指标</th><th>研究主企</th><th>对标均值</th><th>样本极值</th><th>客观定位</th></tr></thead>'
        f'<tbody>{gap_trs}</tbody></table>{cad_section}</section>'
    ) if gap_trs else ""

    # Deep Cross-Domain Hidden Links & Bidding Clashes — STRICTLY omitted when deep_on=False
    l4_html = ""
    if deep_on:
        hlinks = list(forensics.get("hidden_links") or [])
        clashes = list(forensics.get("bidding_clashes") or [])
        probed_n = int(forensics.get("probed_entities") or 0)
        hl_trs = "".join(
            f'<tr><td><strong>{_esc(x["pair"])}</strong></td>'
            f'<td><span class="badge warn">{_esc(x["link_type"])}</span></td>'
            f'<td>{_esc(x["severity"])}</td><td>{_esc(x["evidence"])}</td></tr>'
            for x in hlinks
        ) or f'<tr><td colspan="4" style="color:var(--muted);">{"已穿透 " + str(probed_n) + " 家对比主体，暂未检出表面竞品隐蔽股权/高管关联线索。" if probed_n >= 2 else "需至少 2 家对比主体方可执行跨主体关联穿透。"}</td></tr>'
        cl_trs = "".join(
            f'<tr><td><strong>{_esc(c["buyer"])}</strong></td>'
            f'<td>{c["competitor_count"]}</td><td>{_esc(c["participants"])}</td>'
            f'<td>{_esc(c["sample_projects"])}</td></tr>'
            for c in clashes
        ) or f'<tr><td colspan="4" style="color:var(--muted);">{"已核验 " + str(probed_n) + " 家主体招投标记录，当前页暂未检出同买家正面交锋。" if probed_n >= 2 else "需至少 2 家对比主体方可执行同买家交锋比对。"}</td></tr>'
        l4_html = (
            '<section class="table-card">'
            f'<div class="panel-title">工商股权与招投标深度穿透（隐蔽关联方 {len(hlinks)} 组 ｜ 同买家招采交锋 {len(clashes)} 处）</div>'
            '<div style="font-size:12px;font-weight:700;margin:6px 0;">一、表面竞品实为关联方核验（多层股权 + 高管交叉）</div>'
            f'<table><thead><tr><th>主体配对</th><th>关联类型</th><th>警戒等级</th><th>核验证据</th></tr></thead><tbody>{hl_trs}</tbody></table>'
            '<div style="font-size:12px;font-weight:700;margin:12px 0 6px;">二、招投标同买家正面交锋明细</div>'
            f'<table><thead><tr><th>共同采购买家</th><th>交锋主体数</th><th>参标/中标分布</th><th>代表项目样本</th></tr></thead><tbody>{cl_trs}</tbody></table>'
            '</section>'
        )

    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""
    status_label = "样例演练" if (payload.get("data_source") or {}).get("dry_run") else "真实采集"
    mode_label = f"1 vs {len(entity_names) - 1} 横向对标" if mode == "multi_benchmark" else "单企业基线事实"

    html_doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(primary_name)} · 竞品雷达对比沙盘</title>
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
.topbar{{background:linear-gradient(120deg,#0b2545,#1e4e8c);color:#fff;padding:18px 26px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;}}
.topbar h1{{margin:0;font-size:20px;}}
.sub{{font-size:12px;opacity:.88;margin-top:4px;}}
.actions{{display:flex;gap:8px;flex-wrap:wrap;}}
.btn{{border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.12);color:#fff;padding:7px 12px;border-radius:6px;cursor:pointer;font-size:12px;}}
.btn:hover{{background:rgba(255,255,255,.22);}}
.wrap{{max-width:1360px;margin:0 auto;padding:18px 20px 40px;display:flex;flex-direction:column;gap:16px;}}
.notice{{background:var(--card);border-left:4px solid var(--accent);border-radius:8px;padding:10px 14px;font-size:12px;color:var(--muted);border-top:1px solid var(--border);border-right:1px solid var(--border);border-bottom:1px solid var(--border);}}
.charts-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(460px,1fr));gap:14px;}}
.chart-card,.bc-section,.table-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;}}
.panel-title{{font-size:14px;font-weight:700;margin-bottom:8px;}}
.filter-bar{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:12px 14px;display:flex;flex-wrap:wrap;gap:12px;align-items:end;}}
.fgroup{{display:flex;flex-direction:column;gap:4px;min-width:160px;}}
.fgroup label{{font-size:11px;color:var(--muted);font-weight:600;}}
.fgroup select,.fgroup input{{padding:7px 10px;border:1px solid var(--border);border-radius:6px;background:var(--bg);color:var(--ink);font-size:12px;}}
.fcheck{{display:inline-flex;align-items:center;gap:5px;font-size:12px;margin-right:10px;}}
.bc-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:10px;margin-top:8px;}}
.bc-card{{border:1px solid var(--border);border-radius:8px;padding:12px;background:var(--bg);}}
.bc-head{{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;}}
.bc-row{{font-size:12px;margin-top:4px;color:var(--ink);}}
.table-card{{overflow-x:auto;}}
table{{width:100%;border-collapse:collapse;font-size:12px;}}
th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;white-space:nowrap;}}
td{{padding:8px 10px;border-bottom:1px solid var(--border);}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;}}
.badge.warn{{background:#fef3c7;color:#92400e;}}
.hygiene-bar{{background:#ecfdf5;color:#065f46;border-left:4px solid #10b981;border-radius:8px;padding:9px 14px;font-size:12px;}}
body.theme-dark .hygiene-bar{{background:#0d2f24;color:#6ee7b7;}}
.empty-tip{{font-size:12px;color:var(--muted);}}
@media print{{.filter-bar,.actions{{display:none !important;}}}}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <h1>{_esc(primary_name)} · 竞品雷达对比沙盘</h1>
    <div class="sub">运行模式：{_esc(mode_label)} | 主体数：{len(entities)} 家 | 状态：{_esc(status_label)}</div>
  </div>
  <div class="actions">
    <button class="btn" id="btnTheme" type="button">切换暗夜/晴空</button>
    <button class="btn" id="btnCsv" type="button">导出对标 CSV</button>
    <button class="btn" onclick="window.print()" type="button">打印 / 存PDF</button>
  </div>
</header>
<main class="wrap">
  <div class="notice"><strong>合规与边界：</strong>{_esc(model.get('methodology_note'))}</div>
  {hygiene_bar}
  {charts_html}
  {l3_html}
  {l4_html}
  <section class="filter-bar">
    <div class="fgroup"><label>维度分类</label><select id="fCat"><option value="">全部分类</option>{"".join(f"<option value='{_esc(c)}'>{_esc(c)}</option>" for c in categories_opt)}</select></div>
    <div class="fgroup" style="flex:1;min-width:200px;"><label>对比主体开关</label><div>{entity_checkboxes}</div></div>
    <div class="fgroup" style="min-width:200px;"><label>指标关键词</label><input id="fKw" type="text" placeholder="如 专利 / 商标 / 负面..."></div>
  </section>
  <section class="table-card">
    <div class="panel-title">7 维公开指标实时对标表（<span id="tblCount">{len(matrix_rows)}</span> 项）</div>
    <table>
      <thead><tr id="tblHead"><th>分类</th><th>核验指标</th><th>单位</th>{th_entities}</tr></thead>
      <tbody id="tblBody">{init_rows}</tbody>
    </table>
  </section>
  <section class="bc-section">
    <div class="panel-title">竞品事实型攻防 Battlecard（{len(battlecards)} 家）</div>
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
    tHead.innerHTML='<th>分类</th><th>核验指标</th><th>单位</th>'+ents.map(e=>`<th>${{esc(e)}}</th>`).join('');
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
