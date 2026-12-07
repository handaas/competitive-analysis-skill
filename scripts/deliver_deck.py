#!/usr/bin/env python3
"""9-slide 16:9 PowerPoint competitive briefing deck generator for competitive-analysis-skill."""
from __future__ import annotations

import pathlib
from typing import Any, Dict, List, Mapping

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from competitor_benchmark import build_competitor_benchmark_model
from comp_forensics import build_comp_forensics

NAVY = RGBColor(0x0B, 0x25, 0x45)
ROYAL = RGBColor(0x1D, 0x4E, 0xD8)
SKY = RGBColor(0x02, 0x84, 0xC7)
SLATE = RGBColor(0x1E, 0x29, 0x3B)
MUTED = RGBColor(0x64, 0x74, 0x8B)
BG_LIGHT = RGBColor(0xF8, 0xFA, 0xFC)
CARD_BG = RGBColor(0xFF, 0xFF, 0xFF)
BORDER_CLR = RGBColor(0xCB, 0xD5, 0xE1)
ZEBRA = RGBColor(0xF1, 0xF5, 0xF9)
AMBER_BG = RGBColor(0xFF, 0xFB, 0xEB)
RED_TXT = RGBColor(0xDC, 0x26, 0x26)
GREEN_TXT = RGBColor(0x05, 0x96, 0x69)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)


def _clip(val: Any, limit: int = 80) -> str:
    s = str(val if val is not None else "-").strip()
    if len(s) > limit:
        return s[: limit - 1].rstrip() + "…"
    return s


def _add_header(slide, title: str, subtitle: str, slide_num: int) -> None:
    bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
    bg.fill.solid()
    bg.fill.fore_color.rgb = BG_LIGHT
    bg.line.fill.background()

    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.95))
    bar.fill.solid()
    bar.fill.fore_color.rgb = NAVY
    bar.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(0.55), Inches(0.14), Inches(11.4), Inches(0.42))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = _clip(title, 48)
    p.font.name = "Microsoft YaHei"
    p.font.size = Pt(20)
    p.font.bold = True
    p.font.color.rgb = WHITE

    sub_tb = slide.shapes.add_textbox(Inches(0.55), Inches(0.56), Inches(11.4), Inches(0.28))
    stf = sub_tb.text_frame
    stf.word_wrap = True
    sp = stf.paragraphs[0]
    sp.text = _clip(subtitle, 90)
    sp.font.name = "Microsoft YaHei"
    sp.font.size = Pt(11)
    sp.font.color.rgb = RGBColor(0xCB, 0xD5, 0xE1)

    num_tb = slide.shapes.add_textbox(Inches(12.2), Inches(7.12), Inches(0.7), Inches(0.28))
    ntf = num_tb.text_frame
    np = ntf.paragraphs[0]
    np.alignment = PP_ALIGN.RIGHT
    np.text = f"{slide_num} / 9"
    np.font.size = Pt(9)
    np.font.color.rgb = MUTED


def _add_card(slide, left: float, top: float, width: float, height: float, title: str, lines: List[str], *, fill_color: RGBColor = CARD_BG) -> None:
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    shape.line.color.rgb = BORDER_CLR
    shape.line.width = Pt(1)

    tf = shape.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.16)
    tf.margin_right = Inches(0.16)
    tf.margin_top = Inches(0.12)
    tf.margin_bottom = Inches(0.1)

    p0 = tf.paragraphs[0]
    p0.text = _clip(title, 36)
    p0.font.name = "Microsoft YaHei"
    p0.font.size = Pt(13)
    p0.font.bold = True
    p0.font.color.rgb = NAVY

    for item in lines[:6]:
        p = tf.add_paragraph()
        p.text = "• " + _clip(item, 95)
        p.font.name = "Microsoft YaHei"
        p.font.size = Pt(10.5)
        p.font.color.rgb = SLATE
        p.space_before = Pt(4)


def _add_table(slide, left: float, top: float, width: float, headers: List[str], rows: List[List[str]], row_h: float = 0.38) -> None:
    n_rows = len(rows) + 1
    n_cols = len(headers)
    shape = slide.shapes.add_table(n_rows, n_cols, Inches(left), Inches(top), Inches(width), Inches(row_h * n_rows))
    table = shape.table
    col_w = width / max(1, n_cols)
    for idx in range(n_cols):
        table.columns[idx].width = Inches(col_w)

    for c_i, h in enumerate(headers):
        cell = table.cell(0, c_i)
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
        tf = cell.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = _clip(h, 24)
        p.font.name = "Microsoft YaHei"
        p.font.size = Pt(9.5)
        p.font.bold = True
        p.font.color.rgb = WHITE
        p.alignment = PP_ALIGN.CENTER

    for r_i, r_vals in enumerate(rows, start=1):
        bg = ZEBRA if r_i % 2 == 0 else CARD_BG
        for c_i in range(n_cols):
            val = r_vals[c_i] if c_i < len(r_vals) else "-"
            cell = table.cell(r_i, c_i)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.text = _clip(val, 28)
            p.font.name = "Microsoft YaHei"
            p.font.size = Pt(9)
            p.font.color.rgb = SLATE
            p.alignment = PP_ALIGN.LEFT if c_i == 0 else PP_ALIGN.RIGHT


def build_benchmark_deck(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    """Build 9-slide 16:9 Executive Competitive Benchmark Deck (.pptx)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    core = payload.get("core_analysis") or {}
    data_source = payload.get("data_source") or {}
    en = data_source.get("enabled_modules") or {}
    dry_run = bool(data_source.get("dry_run"))
    model = core.get("competitor_benchmark") or build_competitor_benchmark_model(payload, dry_run=dry_run)
    forensics = core.get("comp_forensics")
    deep_on = bool(
        forensics.get("deep_probe_enabled")
        if isinstance(forensics, Mapping) and "deep_probe_enabled" in forensics
        else en.get("deep_probe_enabled", True)
    )
    if not isinstance(forensics, Mapping):
        forensics = build_comp_forensics(model, dry_run=dry_run, deep_probe_enabled=deep_on)
    hygiene_text = str((data_source.get("data_hygiene") or {}).get("summary_text") or "")
    entities: List[Dict[str, Any]] = list(model.get("entities") or [])
    entity_names: List[str] = list(model.get("entity_names") or [])
    matrix_rows: List[Dict[str, Any]] = list(model.get("matrix_rows") or [])
    battlecards: List[Dict[str, Any]] = list(model.get("battlecards") or [])
    mode = model.get("mode", "single_baseline")
    primary_name = str(model.get("primary_name") or "目标企业")
    status_tag = "样例演练" if data_source.get("dry_run") else "真实采集"

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # Slide 1: Cover
    s1 = prs.slides.add_slide(blank)
    cov_bg = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
    cov_bg.fill.solid()
    cov_bg.fill.fore_color.rgb = NAVY
    cov_bg.line.fill.background()
    accent = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(1.7), Inches(0.14), Inches(3.3))
    accent.fill.solid()
    accent.fill.fore_color.rgb = SKY
    accent.line.fill.background()

    title_tb = s1.shapes.add_textbox(Inches(1.2), Inches(1.8), Inches(11.0), Inches(1.5))
    ttf = title_tb.text_frame
    ttf.word_wrap = True
    tp = ttf.paragraphs[0]
    tp.text = f"{_clip(primary_name, 30)}\n{'竞品多维业态攻防汇报' if mode == 'multi_benchmark' else '单企业竞争基准事实画像'}"
    tp.font.name = "Microsoft YaHei"
    tp.font.size = Pt(34)
    tp.font.bold = True
    tp.font.color.rgb = WHITE

    sub_tb = s1.shapes.add_textbox(Inches(1.2), Inches(3.85), Inches(10.8), Inches(1.3))
    stf = sub_tb.text_frame
    stf.word_wrap = True
    sp1 = stf.paragraphs[0]
    scope_desc = f"对比主体：{' vs '.join(entity_names[:5])}" if mode == "multi_benchmark" else "单企业 7 域客观基准（工商 / 经营 / 专利 / 商标 / 资质 / 标讯 / 舆情）"
    sp1.text = _clip(scope_desc, 90)
    sp1.font.name = "Microsoft YaHei"
    sp1.font.size = Pt(15)
    sp1.font.color.rgb = RGBColor(0x93, 0xC5, 0xFD)

    sp2 = stf.add_paragraph()
    sp2.text = f"生成时间：{str(data_source.get('generated_at', '-'))[:19]}  |  状态：{status_tag}  |  数据来源：7 大业务域公开数据"
    sp2.font.name = "Microsoft YaHei"
    sp2.font.size = Pt(11)
    sp2.font.color.rgb = RGBColor(0xCB, 0xD5, 0xE1)
    sp2.space_before = Pt(12)

    # Slide 2: Executive Overview & Scope
    s2 = prs.slides.add_slide(blank)
    _add_header(s2, "管理层摘要与对标口径", "严守客观口径：缺失标注 '-'，单企基准不做排名或领先定级", 2)
    _add_card(
        s2, 0.55, 1.2, 12.23, 1.35, "核心口径与首步质检声明",
        [
            str(model.get("methodology_note") or "-"),
            hygiene_text or f"纳入分析主体共 {len(entities)} 家：{', '.join(entity_names)}",
        ],
        fill_color=AMBER_BG,
    )
    card_w = 12.23 / max(1, min(4, len(entities))) - 0.12
    for idx, ent in enumerate(entities[:4]):
        _add_card(
            s2, 0.55 + idx * (card_w + 0.15), 2.8, card_w, 4.1,
            ent["name"],
            [
                f"角色：{'研究主企' if ent['role']=='primary' else '对标竞品'}（{ent['source_tag']}）",
                f"工商确认：{'已确认' if ent['resolved'] else '待核验'} | 覆盖 {ent['coverage_pct']}%",
                f"专利：{ent.get('patent_total') if ent.get('patent_total') is not None else '-'} 件（发明授权 {ent.get('invention_lic') if ent.get('invention_lic') is not None else '-'}）",
                f"有效商标：{ent.get('tm_valid') if ent.get('tm_valid') is not None else '-'} 件 | 资质 {ent.get('cert_total') if ent.get('cert_total') is not None else '-'} 项",
                f"招投标：{ent.get('bidding_total') if ent.get('bidding_total') is not None else '-'} 条 | 负面舆情 {ent.get('news_negative') if ent.get('news_negative') is not None else '-'} 条",
            ],
        )

    # Slide 3: 7-Dim Matrix Table (Core KPIs)
    s3 = prs.slides.add_slide(blank)
    _add_header(s3, "7 维核心指标横向对标总表", "展示工商/经营/创新/品牌/资质/标讯/舆情核心可比字段", 3)
    key_metrics = [
        r for r in matrix_rows
        if r["metric"] in {
            "注册资本(万元)", "人员规模", "公开融资次数", "专利总数", "发明授权数",
            "商标总数", "有效商标数", "资质证书总数", "招投标记录总量", "舆情统计总量", "负面舆情条数(单列)",
        }
    ][:11]
    t3_headers = ["分类", "指标", "单位"] + [e[:12] for e in entity_names[:4]]
    t3_rows = [
        [r["category"], r["metric"], r["unit"]] + [str(r["displays"].get(en, "-")) for en in entity_names[:4]]
        for r in key_metrics
    ]
    _add_table(s3, 0.55, 1.2, 12.23, t3_headers, t3_rows, row_h=0.45)

    # Slide 4: IP & Qualification Moat (Chart in multi_benchmark, factual cards in single)
    s4 = prs.slides.add_slide(blank)
    _add_header(s4, "知识产权与资质壁垒对标", "分列专利总数、发明授权、有效商标与资质证书事实", 4)
    if mode == "multi_benchmark":
        cdata = CategoryChartData()
        cdata.categories = [e[:12] for e in entity_names[:4]]
        cdata.add_series("专利总数", [float(e.get("patent_total") or 0) for e in entities[:4]])
        cdata.add_series("发明授权", [float(e.get("invention_lic") or 0) for e in entities[:4]])
        cdata.add_series("有效商标", [float(e.get("tm_valid") or 0) for e in entities[:4]])
        cdata.add_series("资质证书", [float(e.get("cert_total") or 0) for e in entities[:4]])
        chart_frame = s4.shapes.add_chart(
            XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.55), Inches(1.25), Inches(7.4), Inches(5.6), cdata
        )
        chart = chart_frame.chart
        # Fix python-pptx signed random axis IDs to positive UInt32 values for OOXML compliance.
        ns_c = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
        cat_id, val_id = 100001, 100002
        cat_el = chart.category_axis._element
        val_el = chart.value_axis._element
        if cat_el.find(ns_c + "axId") is not None:
            cat_el.find(ns_c + "axId").set("val", str(cat_id))
        if cat_el.find(ns_c + "crossAx") is not None:
            cat_el.find(ns_c + "crossAx").set("val", str(val_id))
        if val_el.find(ns_c + "axId") is not None:
            val_el.find(ns_c + "axId").set("val", str(val_id))
        if val_el.find(ns_c + "crossAx") is not None:
            val_el.find(ns_c + "crossAx").set("val", str(cat_id))
        plot_ax_ids = chart.plots[0]._element.findall(ns_c + "axId")
        if len(plot_ax_ids) >= 2:
            plot_ax_ids[0].set("val", str(cat_id))
            plot_ax_ids[1].set("val", str(val_id))
        chart.has_legend = True
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        _add_card(
            s4, 8.2, 1.25, 4.55, 5.6, "知产与资质合规解读",
            [
                "发明申请与发明授权分列统计，不混淆为全部有效发明专利。",
                "资质证书总量不直接等价于施工/承接最高资质等级。",
                "若个别竞品某项未披露，图表中以 0 占位对齐展示，真实缺失状态见总表 '-'。",
            ],
        )
    else:
        _add_card(
            s4, 0.55, 1.3, 12.23, 5.4, f"{primary_name} · 知产与资质基线事实",
            [
                f"专利总数：{entities[0].get('patent_total') if entities[0].get('patent_total') is not None else '-'} 件（发明授权 {entities[0].get('invention_lic') if entities[0].get('invention_lic') is not None else '-'} 件）",
                f"商标总数：{entities[0].get('tm_total') if entities[0].get('tm_total') is not None else '-'} 件（有效 {entities[0].get('tm_valid') if entities[0].get('tm_valid') is not None else '-'} 件）",
                f"资质证书：{entities[0].get('cert_total') if entities[0].get('cert_total') is not None else '-'} 项（近一年 {entities[0].get('cert_year') if entities[0].get('cert_year') is not None else '-'} 项）",
                "单企模式未提供可比同行分母，不做知产或资质领先判断。",
            ],
        )

    # Slide 5: Operation Scale & Bidding Activity
    s5 = prs.slides.add_slide(blank)
    _add_header(s5, "经营体量、融资历程与市场标讯活跃度", "公开招投标总量反映市场收录活跃度，不等同企业营收或中标份额", 5)
    t5_headers = ["主体名称", "注册资本", "人员规模", "年营业额", "融资次数", "招投标总量"]
    t5_rows = [
        [
            e["name"], e["reg_capital_display"], e["staff_display"], e["turnover_display"],
            str(e["financing_count"]) if e["financing_count"] is not None else "-",
            str(e["bidding_total"]) if e["bidding_total"] is not None else "-",
        ]
        for e in entities[:6]
    ]
    _add_table(s5, 0.55, 1.25, 12.23, t5_headers, t5_rows, row_h=0.52)
    _add_card(
        s5, 0.55, 5.2, 12.23, 1.75, "标讯与经营交叉提示",
        [
            "公开营业额/人员区间与招投标活跃度可能来自不同统计年度与工商/公示来源，不可直接相除得出人均产值。",
            "高标讯活跃度应结合中标区域与标的物明细核查实际交付半径。",
        ],
        fill_color=AMBER_BG,
    )

    # Slide 6: News Sentiment & Risk Matrix (No netting!)
    s6 = prs.slides.add_slide(blank)
    _add_header(s6, "舆情声誉与风险红黄灯矩阵", "严格遵从负面单列核验原则：绝不使用正面声量抵消负面舆情记录", 6)
    t6_headers = ["主体名称", "舆情统计总量", "正面舆情", "中立舆情", "负面舆情(重点核验)", "覆盖与合规提示"]
    t6_rows = [
        [
            e["name"],
            str(e["news_total"]) if e["news_total"] is not None else "-",
            str(e["news_positive"]) if e["news_positive"] is not None else "-",
            str(e["news_neutral"]) if e["news_neutral"] is not None else "-",
            str(e["news_negative"]) if e["news_negative"] is not None else "-",
            "需抽样核查负面正文" if isinstance(e["news_negative"], int) and e["news_negative"] > 0 else ("明确返回 0 条负面" if e["news_negative"] == 0 else "舆情维度未返回"),
        ]
        for e in entities[:6]
    ]
    _add_table(s6, 0.55, 1.25, 12.23, t6_headers, t6_rows, row_h=0.52)

    # Slide 7: Competitor Battlecards
    s7 = prs.slides.add_slide(blank)
    _add_header(s7, "竞品深度攻防 Battlecard", "逐家提炼定量差异事实、风险信号与一线拜访抓手", 7)
    if battlecards:
        bw = 12.23 / max(1, min(3, len(battlecards))) - 0.14
        for idx, b in enumerate(battlecards[:3]):
            _add_card(
                s7, 0.55 + idx * (bw + 0.18), 1.25, bw, 5.7, b["enterprise"],
                [
                    f"来源与覆盖：{b['source_tag']} / 维度覆盖 {b['coverage_pct']}%",
                    f"竞品数值较高项：{b['higher_count_facts']}",
                    f"主企数值较高项：{b['primary_higher_facts']}",
                    f"风险与缺口：{b['risk_and_gaps']}",
                    f"核查抓手：{b['field_focus']}",
                ],
            )
    else:
        _add_card(
            s7, 0.55, 1.35, 12.23, 5.2, "单企业基线事实观察（未纳入同行对标池）",
            [
                "当前报告仅针对目标单企开展 7 域事实梳理，不生成竞品攻防 Battlecard 或相对差异结论。",
                "如需 1 vs N 横向对标，可在命令行补充 `--competitors \"竞品A,竞品B\"` 或 `--discover-peers`。",
            ],
        )

    # Slide 8: Action Roadmap + L3 Highlights (+ Opt-In L4 Hidden Links & Bidding Clashes)
    s8 = prs.slides.add_slide(blank)
    if deep_on:
        hlinks = list(forensics.get("hidden_links") or [])
        clashes = list(forensics.get("bidding_clashes") or [])
        probed_n = int(forensics.get("probed_entities") or 0)
        _add_header(s8, "差异化定位与隐蔽关联/招采交锋核验", "结合 L3 多维差距亮点与 L4 工商/招投标深度排查线索", 8)
        l3_lines = (
            [f"相对优势：{x}" for x in (forensics.get("strength_highlights") or [])[:2]]
            + [f"客观差距：{x}" for x in (forensics.get("gap_highlights") or [])[:2]]
        ) or [
            "核查对标池中维度覆盖率低于 80% 主体的关键字段缺口。",
            "对舆情负面大于 0 的主体，进一步调取公开舆情明细区分诉讼/合规与传播噪音。",
            "核对招投标明细中的主要客户与单笔金额区间，区分代理或联合体中标。",
        ]
        _add_card(s8, 0.55, 1.3, 5.9, 5.5, "L3 多维差距亮点与尽调重点", l3_lines)
        l4_lines: List[str] = []
        if hlinks:
            l4_lines.extend([f"【表面竞品关联】{x['pair']}：{x['link_type']}（{x['evidence']}）" for x in hlinks[:3]])
        else:
            l4_lines.append(f"股权/高管关联排查：已穿透 {probed_n} 家主体，暂未检出表面竞品实为关联方线索。" if probed_n >= 2 else "单企基线模式无跨主体配对关联核验。")
        if clashes:
            l4_lines.extend([f"【同买家交锋】{c['buyer']}：{c['participants']}" for c in clashes[:3]])
        else:
            l4_lines.append("招采正面交锋排查：当前样本暂未检出同买家直接交锋记录。" if probed_n >= 2 else "补充对标竞品后可自动穿透共同采购买家。")
        _add_card(s8, 6.8, 1.3, 5.98, 5.5, "L4 表面竞品关联方与同买家交锋排查", l4_lines, fill_color=AMBER_BG if (hlinks or clashes) else CARD_BG)
    else:
        _add_header(s8, "差异化竞争定位与下一步尽调路线", "围绕 L3 多维差距与高频标讯区域开展精准业务核验", 8)
        l3_lines = (
            [f"相对优势：{x}" for x in (forensics.get("strength_highlights") or [])[:3]]
            + [f"客观差距：{x}" for x in (forensics.get("gap_highlights") or [])[:3]]
        ) or [
            "核查对标池中维度覆盖率低于 80% 主体的关键字段缺口。",
            "对舆情负面大于 0 的主体，进一步调取公开舆情明细区分诉讼/合规与传播噪音。",
            "核对招投标明细中的主要客户与单笔金额区间，区分代理或联合体中标。",
        ]
        _add_card(s8, 0.55, 1.3, 5.9, 5.5, "阶段一：L3 多维差距与口径校准", l3_lines)
        _add_card(
            s8, 6.8, 1.3, 5.98, 5.5, "阶段二：商业协同与客群跟进",
            [
                "使用同目录《竞品多维横向对标矩阵.xlsx》在商务/产品评审会直接复核定量差异。",
                "打开《竞品雷达对比沙盘.html》交互勾选核心竞品进行管理层实时推演。",
                "若发现新竞品名称，随时通过 `--competitors` 追加扩充并重渲染终稿。",
            ],
        )

    # Slide 9: Scope & Compliance
    s9 = prs.slides.add_slide(blank)
    _add_header(s9, "数据来源、审计口径与免责边界", "确保交付内容满足证据可回溯与不跨边界外推要求", 9)
    _add_card(
        s9, 0.55, 1.3, 12.23, 5.4, "合规与客观性声明",
        [
            "1. 数据来源：公开企业大数据服务（工商 / 经营 / 专利 / 商标 / 标讯 / 舆情 / 资质）。",
            "2. 缺失与零值：'-' 表示接口未返回或未披露；'0' 表示接口明确返回为零，绝不混用。",
            "3. 单企基线防线：仅有单个分析主体时，本套件严禁生成排名、领先性、份额或竞争力定级结论。",
            "4. 负面舆情原则：负面舆情记录单列警示，不使用正面新闻数量抵消负面风险。",
        ],
        fill_color=AMBER_BG,
    )

    prs.save(output_path)
    return output_path
