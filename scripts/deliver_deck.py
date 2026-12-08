#!/usr/bin/env python3
"""10-slide 16:9 PowerPoint competitive briefing deck generator with 2x Retina charts for competitive-analysis-skill."""
from __future__ import annotations

import html as _html
import io
import pathlib
import re
import struct
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from competitor_benchmark import build_competitor_benchmark_model, enrich_benchmark_structural_ratios
from comp_forensics import build_comp_forensics
from deliver_sandbox import render_sandbox_html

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

_CHART_SVG_RE = re.compile(
    r'<div class="panel-title">(?P<title>.*?)</div>\s*'
    r'<div class="chart-frame"[^>]*>\s*'
    r'<div class="chart-static">(?P<svg><svg\b.*?</svg>)</div>',
    re.S,
)
_FALLBACK_SVG_RE = re.compile(r'<div class="chart-static">(?P<svg><svg\b.*?</svg>)</div>', re.S)


def _clip(val: Any, limit: int = 80) -> str:
    s = str(val if val is not None else "-").strip()
    if len(s) > limit:
        return s[: limit - 1].rstrip() + "…"
    return s


def _extract_static_svgs(html_text: str) -> List[Tuple[str, str, str, int]]:
    """Extract (key, title, svg_str, css_width_px) from pre-rendered HTML static charts."""
    results: List[Tuple[str, str, str, int]] = []
    seen_svgs: set[int] = set()
    for idx, m in enumerate(_CHART_SVG_RE.finditer(html_text or "")):
        title = _html.unescape(re.sub(r"<[^>]+>", "", m.group("title")).strip())
        svg = m.group("svg")
        width_px = 520 if 'width="360"' in svg[:220] else 984
        results.append((f"chart_{idx}", title, svg, width_px))
        seen_svgs.add(hash(svg[:200]))
    if not results:
        for idx, m in enumerate(_FALLBACK_SVG_RE.finditer(html_text or "")):
            svg = m.group("svg")
            if hash(svg[:200]) in seen_svgs:
                continue
            width_px = 520 if 'width="360"' in svg[:220] else 984
            results.append((f"chart_{idx}", f"核心数据图表 {idx + 1}", svg, width_px))
    return results


def _rasterize_svgs_to_png_bytes(items: Sequence[Tuple[str, str, int]]) -> Dict[str, bytes]:
    """Batch-render (key, svg_str, css_width_px) into 2x retina PNG bytes in ONE Playwright page."""
    if not items:
        return {}
    blocks: List[str] = []
    for idx, (key, svg, width_px) in enumerate(items):
        wrap_style = (
            f"display:inline-block;background:#ffffff;padding:8px 10px;width:{int(width_px)}px;box-sizing:border-box;"
        )
        blocks.append(
            f'<div class="svg-wrap" id="svg_{idx}" data-key="{_html.escape(key, quote=True)}" style="{wrap_style}">'
            f'{svg}</div>'
        )
    doc_html = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        "body{margin:0;padding:12px;background:#ffffff;"
        "font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif;}"
        ".svg-wrap{margin-bottom:16px;}"
        ".svg-wrap svg{display:block;width:100%;height:auto;}"
        "</style></head><body>" + "".join(blocks) + "</body></html>"
    )
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        raise RuntimeError(f"PPTX 图表栅格化需要 Playwright + Chromium：{exc}") from exc

    png_map: Dict[str, bytes] = {}
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = p.chromium.launch(headless=True)
        try:
            ctx = browser.new_context(viewport={"width": 1120, "height": 1800}, device_scale_factor=2)
            page = ctx.new_page()
            page.set_content(doc_html, wait_until="load")
            for idx, (key, _, _) in enumerate(items):
                png_bytes = page.locator(f"#svg_{idx}").screenshot(type="png")
                if not png_bytes:
                    raise RuntimeError(f"图表 {key} 栅格化返回空图片")
                png_map[key] = png_bytes
        finally:
            browser.close()
    return png_map


def _png_size(png_bytes: bytes) -> Tuple[int, int]:
    """Read (width, height) from PNG IHDR chunk without extra imaging dependencies."""
    if len(png_bytes) >= 24 and png_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", png_bytes[16:24])
        if w > 0 and h > 0:
            return w, h
    return 984, 300


def _add_chart_card(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    title: str,
    png_bytes: bytes,
) -> None:
    """Draw a clean card frame and embed a 2x Retina chart PNG preserving aspect ratio with zero overlap."""
    card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    card.fill.solid()
    card.fill.fore_color.rgb = CARD_BG
    card.line.color.rgb = BORDER_CLR
    card.line.width = Pt(1)

    title_tb = slide.shapes.add_textbox(Inches(left + 0.16), Inches(top + 0.08), Inches(width - 0.32), Inches(0.32))
    ttf = title_tb.text_frame
    ttf.word_wrap = True
    ttf.margin_left = Inches(0)
    ttf.margin_top = Inches(0)
    ttf.margin_right = Inches(0)
    ttf.margin_bottom = Inches(0)
    tp = ttf.paragraphs[0]
    tp.text = _clip(title, 46)
    tp.font.name = "Microsoft YaHei"
    tp.font.size = Pt(11.5)
    tp.font.bold = True
    tp.font.color.rgb = NAVY

    inner_l = left + 0.14
    inner_t = top + 0.42
    inner_w = max(0.5, width - 0.28)
    inner_h = max(0.5, height - 0.52)

    px_w, px_h = _png_size(png_bytes)
    scale = min(inner_w / px_w, inner_h / px_h)
    draw_w = px_w * scale
    draw_h = px_h * scale
    draw_l = inner_l + (inner_w - draw_w) / 2.0
    draw_t = inner_t + (inner_h - draw_h) / 2.0

    slide.shapes.add_picture(
        io.BytesIO(png_bytes),
        Inches(draw_l),
        Inches(draw_t),
        width=Inches(draw_w),
        height=Inches(draw_h),
    )


def _add_header(slide, title: str, subtitle: str, slide_num: int, total_slides: int = 10) -> None:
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
    sp.text = _clip(subtitle, 96)
    sp.font.name = "Microsoft YaHei"
    sp.font.size = Pt(11)
    sp.font.color.rgb = RGBColor(0xCB, 0xD5, 0xE1)

    num_tb = slide.shapes.add_textbox(Inches(12.2), Inches(7.12), Inches(0.7), Inches(0.28))
    ntf = num_tb.text_frame
    np = ntf.paragraphs[0]
    np.alignment = PP_ALIGN.RIGHT
    np.text = f"{slide_num} / {total_slides}"
    np.font.size = Pt(9)
    np.font.color.rgb = MUTED


def _add_card(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    title: str,
    lines: List[str],
    *,
    fill_color: RGBColor = CARD_BG,
    max_lines: int = 6,
    font_pt: float = 10.5,
) -> None:
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    shape.line.color.rgb = BORDER_CLR
    shape.line.width = Pt(1)

    tf = shape.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.16)
    tf.margin_right = Inches(0.16)
    tf.margin_top = Inches(0.10)
    tf.margin_bottom = Inches(0.08)

    p0 = tf.paragraphs[0]
    p0.text = _clip(title, 38)
    p0.font.name = "Microsoft YaHei"
    p0.font.size = Pt(12.5)
    p0.font.bold = True
    p0.font.color.rgb = NAVY

    for item in lines[:max_lines]:
        p = tf.add_paragraph()
        p.text = "• " + _clip(item, 95)
        p.font.name = "Microsoft YaHei"
        p.font.size = Pt(font_pt)
        p.font.color.rgb = SLATE
        p.space_before = Pt(3.5)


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


def _pick_chart(
    charts: List[Tuple[str, str, bytes]],
    used: set[str],
    keywords: Sequence[str],
) -> Optional[Tuple[str, str, bytes]]:
    for key, title, data in charts:
        if key in used:
            continue
        if any(kw in title for kw in keywords):
            used.add(key)
            return key, title, data
    for key, title, data in charts:
        if key not in used:
            used.add(key)
            return key, title, data
    return None


def build_benchmark_deck(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    html_text: Optional[str] = None,
) -> pathlib.Path:
    """Build 10-slide 16:9 Executive Competitive Benchmark Deck (.pptx) with embedded 2x Retina charts."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    core = payload.get("core_analysis") or {}
    data_source = payload.get("data_source") or {}
    en = data_source.get("enabled_modules") or {}
    dry_run = bool(data_source.get("dry_run"))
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

    # Extract pre-rendered static SVGs from HTML dashboard and batch-rasterize in ONE Playwright call (2x Retina)
    src_html = html_text if (isinstance(html_text, str) and "<svg" in html_text) else render_sandbox_html(payload)
    svg_entries = _extract_static_svgs(src_html)
    png_map = _rasterize_svgs_to_png_bytes([(k, svg, w) for k, _, svg, w in svg_entries])
    charts: List[Tuple[str, str, bytes]] = [
        (k, title, png_map[k]) for k, title, _, _ in svg_entries if k in png_map
    ]
    used_charts: set[str] = set()

    hygiene_text = str((data_source.get("data_hygiene") or {}).get("summary_text") or "")
    entities: List[Dict[str, Any]] = list(model.get("entities") or [])
    entity_names: List[str] = list(model.get("entity_names") or [])
    matrix_rows: List[Dict[str, Any]] = list(model.get("matrix_rows") or [])
    battlecards: List[Dict[str, Any]] = list(model.get("battlecards") or [])
    mode = model.get("mode", "single_baseline")
    primary_name = str(model.get("primary_name") or "目标企业")
    status_tag = "样例演练" if data_source.get("dry_run") else "真实采集"
    total_slides = 10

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
    _add_header(s2, "管理层摘要与对标口径", "严守客观口径：总量与结构性质量比率并重，缺失标注 '-'，单企基准不做排名定级", 2, total_slides)
    _add_card(
        s2, 0.55, 1.18, 12.23, 1.38, "核心口径与首步核查声明",
        [
            str(model.get("methodology_note") or "-"),
            hygiene_text or f"纳入分析主体共 {len(entities)} 家：{', '.join(entity_names)}",
        ],
        fill_color=AMBER_BG,
        max_lines=3,
        font_pt=10.0,
    )
    card_w = 12.23 / max(1, min(4, len(entities))) - 0.12
    for idx, ent in enumerate(entities[:4]):
        _add_card(
            s2, 0.55 + idx * (card_w + 0.15), 2.75, card_w, 4.18,
            ent["name"],
            [
                f"角色：{'研究主企' if ent['role'] == 'primary' else '对标竞品'}（{ent['source_tag']}）",
                f"工商确认：{'已确认' if ent['resolved'] else '待核验'} | 覆盖 {ent['coverage_pct']}%",
                f"专利：{ent.get('patent_total') if ent.get('patent_total') is not None else '-'} 件 | 发明占比 {ent.get('inv_patent_ratio_display', '-')}",
                f"商标：有效 {ent.get('tm_valid') if ent.get('tm_valid') is not None else '-'} 件 | 有效率 {ent.get('tm_valid_ratio_display', '-')}",
                f"资质：{ent.get('cert_total') if ent.get('cert_total') is not None else '-'} 项 | 近一年获证率 {ent.get('cert_active_ratio_display', '-')}",
                f"标讯：{ent.get('bidding_total') if ent.get('bidding_total') is not None else '-'} 条 | 负面舆情 {ent.get('news_negative') if ent.get('news_negative') is not None else '-'} 条",
            ],
            max_lines=6,
            font_pt=10.0,
        )

    # Slide 3: 7-Dim Matrix Table (Raw Totals + Structural Quality Ratios)
    s3 = prs.slides.add_slide(blank)
    _add_header(s3, "7 维核心指标与结构性质量比率总表", "兼顾绝对规模与结构比率（发明专利占比 / 有效商标率 / 近一年获证活跃度），客观衡量专精与大型主体", 3, total_slides)
    key_metrics = [
        r for r in matrix_rows
        if r["metric"] in {
            "注册资本(万元)", "人员规模", "公开融资次数",
            "专利总数", "发明授权数", "发明专利占比",
            "商标总数", "有效商标数", "有效商标率",
            "资质证书总数", "近一年获证活跃度",
            "招投标记录总量", "负面舆情条数(单列)",
        }
    ][:13]
    t3_headers = ["分类", "指标", "单位/口径"] + [e[:12] for e in entity_names[:4]]
    t3_rows = [
        [r["category"], r["metric"], r["unit"]] + [str(r["displays"].get(en, "-")) for en in entity_names[:4]]
        for r in key_metrics
    ]
    _add_table(s3, 0.55, 1.15, 12.23, t3_headers, t3_rows, row_h=0.38)

    # Slide 4: Multi-Dimension Radar / Primary Factual Profile (2x Retina Chart #1)
    s4 = prs.slides.add_slide(blank)
    _add_header(
        s4,
        "多维能力刻度雷达与结构性比率总览" if mode == "multi_benchmark" else "单企业外部域公开事实概览",
        "雷达仅反映样本池内部归一化相对刻度，不构成全行业排名；下方同步列出结构性质量比率",
        4,
        total_slides,
    )
    ch1 = _pick_chart(charts, used_charts, ("雷达", "公开事实数量", "覆盖度"))
    if ch1:
        _add_chart_card(s4, 0.55, 1.15, 12.23, 3.85, ch1[1], ch1[2])
    else:
        _add_card(s4, 0.55, 1.15, 12.23, 3.85, "多维能力概览", ["当前未返回足够可绘制图表数据。"])

    ratio_lines = [
        f"{e['name'][:14]}：发明占比 {e.get('inv_patent_ratio_display', '-')} ｜ 有效商标率 {e.get('tm_valid_ratio_display', '-')} ｜ 近一年获证率 {e.get('cert_active_ratio_display', '-')}"
        for e in entities[:4]
    ]
    _add_card(
        s4, 0.55, 5.15, 7.15, 1.80, "结构性质量比率横向对照（标“约”为推算值）",
        ratio_lines or ["暂无结构性质量比率数据。"],
        max_lines=4,
        font_pt=9.5,
    )
    _add_card(
        s4, 7.90, 5.15, 4.88, 1.80, "口径防误读提示",
        [
            "发明申请与发明授权分列统计，不混为一谈。",
            "结构性比率从原始计数推算，便于专精企业与大型集团公平对标。",
            "缺失指标保留“-”，绝不补零拉低均值。",
        ],
        fill_color=AMBER_BG,
        max_lines=3,
        font_pt=9.5,
    )

    # Slide 5: Patent Scale & Structural Quality Visuals (2x Retina Charts #2 & #3)
    s5 = prs.slides.add_slide(blank)
    _add_header(s5, "知识产权规模与结构含金量可视化", "总量对比识别体量差距，结构比率对比识别技术含金量与资产有效率", 5, total_slides)
    ch2 = _pick_chart(charts, used_charts, ("专利总量", "结构性质量比率", "舆情情感"))
    ch3 = _pick_chart(charts, used_charts, ("发明专利占比", "有效商标率", "舆情情感", "覆盖度"))

    pat_notes = [
        f"{e['name'][:12]}：专利 {e.get('patent_total') if e.get('patent_total') is not None else '-'} 件 / 发明授权 {e.get('invention_lic') if e.get('invention_lic') is not None else '-'} 件"
        for e in entities[:4]
    ]
    qual_notes = [
        f"{e['name'][:12]}：发明占比 {e.get('inv_patent_ratio_display', '-')} / 有效商标率 {e.get('tm_valid_ratio_display', '-')} / 近一年获证率 {e.get('cert_active_ratio_display', '-')}"
        for e in entities[:4]
    ]
    if ch2:
        _add_chart_card(s5, 0.55, 1.15, 8.20, 2.82, ch2[1], ch2[2])
    else:
        _add_card(s5, 0.55, 1.15, 8.20, 2.82, "专利与知产规模基线", pat_notes)
    _add_card(s5, 8.95, 1.15, 3.83, 2.82, "知产体量核心事实", pat_notes or ["暂无专利计数。"], max_lines=5, font_pt=9.5)

    if ch3:
        _add_chart_card(s5, 0.55, 4.12, 8.20, 2.82, ch3[1], ch3[2])
    else:
        _add_card(s5, 0.55, 4.12, 8.20, 2.82, "结构性质量比率基线", qual_notes)
    _add_card(s5, 8.95, 4.12, 3.83, 2.82, "结构性质量比率解读", qual_notes or ["暂无比率数据。"], max_lines=5, font_pt=9.5)

    # Slide 6: Operation Scale & Bidding Activity (Table + 2x Retina Chart #4)
    s6 = prs.slides.add_slide(blank)
    _add_header(s6, "经营体量、融资历程与市场标讯活跃度", "公开招投标总量反映市场收录活跃度，不等同企业营收或中标份额", 6, total_slides)
    t6_headers = ["主体名称", "注册资本", "人员规模", "年营业额", "融资次数", "招投标总量"]
    t6_rows = [
        [
            e["name"], e["reg_capital_display"], e["staff_display"], e["turnover_display"],
            str(e["financing_count"]) if e["financing_count"] is not None else "-",
            str(e["bidding_total"]) if e["bidding_total"] is not None else "-",
        ]
        for e in entities[:5]
    ]
    t6_row_h = 0.36
    _add_table(s6, 0.55, 1.15, 12.23, t6_headers, t6_rows, row_h=t6_row_h)
    y_bot = min(3.75, 1.15 + (len(t6_rows) + 1) * t6_row_h + 0.22)
    h_bot = max(2.90, 6.95 - y_bot)

    ch4 = _pick_chart(charts, used_charts, ("招投标", "标讯", "舆情", "覆盖度"))
    if ch4:
        _add_chart_card(s6, 0.55, y_bot, 8.20, h_bot, ch4[1], ch4[2])
        _add_card(
            s6, 8.95, y_bot, 3.83, h_bot, "标讯与经营交叉提示",
            [
                "公开营业额/人员区间与标讯活跃度来自不同统计口径，不可直接相除估算人均产值。",
                "高标讯活跃度应结合中标区域与标的物明细核查实际交付半径。",
                "如标讯数量与近一年获证活跃度同向走高，通常对应政企/行业客户拓展加速。",
            ],
            fill_color=AMBER_BG,
            max_lines=4,
            font_pt=9.5,
        )
    else:
        _add_card(
            s6, 0.55, y_bot, 12.23, min(2.0, h_bot), "标讯与经营交叉提示",
            [
                "公开营业额/人员区间与招投标活跃度可能来自不同统计年度与工商/公示来源，不可直接相除得出人均产值。",
                "高标讯活跃度应结合中标区域与标的物明细核查实际交付半径。",
            ],
            fill_color=AMBER_BG,
        )

    # Slide 7: News Sentiment & Risk Matrix (No netting!)
    s7 = prs.slides.add_slide(blank)
    _add_header(s7, "舆情声誉与风险红黄灯矩阵", "严格遵从负面单列核验原则：绝不使用正面声量抵消负面舆情记录", 7, total_slides)
    t7_headers = ["主体名称", "舆情统计总量", "正面舆情", "中立舆情", "负面舆情(重点核验)", "覆盖与合规提示"]
    t7_rows = [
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
    _add_table(s7, 0.55, 1.25, 12.23, t7_headers, t7_rows, row_h=0.52)

    # Slide 8: Competitor Battlecards
    s8 = prs.slides.add_slide(blank)
    _add_header(s8, "竞品深度攻防 Battlecard", "逐家提炼定量差异事实、结构比率信号与一线核查重点", 8, total_slides)
    if battlecards:
        bw = 12.23 / max(1, min(3, len(battlecards))) - 0.14
        for idx, b in enumerate(battlecards[:3]):
            _add_card(
                s8, 0.55 + idx * (bw + 0.18), 1.25, bw, 5.7, b["enterprise"],
                [
                    f"来源与覆盖：{b['source_tag']} / 维度覆盖 {b['coverage_pct']}%",
                    f"竞品数值较高项：{b['higher_count_facts']}",
                    f"主企数值较高项：{b['primary_higher_facts']}",
                    f"风险与缺口：{b['risk_and_gaps']}",
                    f"核查重点：{b['field_focus']}",
                ],
                max_lines=6,
                font_pt=10.0,
            )
    else:
        _add_card(
            s8, 0.55, 1.35, 12.23, 5.2, "单企业基线事实观察（未纳入同行对标池）",
            [
                "当前报告仅针对目标单企开展 7 域事实梳理，不生成竞品攻防 Battlecard 或相对差异结论。",
                "如需开展 1 vs N 横向对标，可补充 1–4 家对标竞品名单后重新生成完整攻防矩阵。",
            ],
        )

    # Slide 9: Action Roadmap + Multi-Dim Gap Highlights (+ Opt-In Hidden Links & Bidding Clashes)
    s9 = prs.slides.add_slide(blank)
    if deep_on:
        hlinks = list(forensics.get("hidden_links") or [])
        clashes = list(forensics.get("bidding_clashes") or [])
        probed_n = int(forensics.get("probed_entities") or 0)
        _add_header(s9, "差异化定位与隐蔽关联/招采交锋核验", "结合多维差距亮点与工商股权/招投标深度排查线索", 9, total_slides)
        gap_lines = (
            [f"相对优势：{x}" for x in (forensics.get("strength_highlights") or [])[:3]]
            + [f"客观差距：{x}" for x in (forensics.get("gap_highlights") or [])[:3]]
        ) or [
            "核查对标池中维度覆盖率低于 80% 主体的关键字段缺口。",
            "对舆情负面大于 0 的主体，进一步调取公开舆情明细区分诉讼/合规与传播噪音。",
            "核对招投标明细中的主要客户与单笔金额区间，区分代理或联合体中标。",
        ]
        _add_card(s9, 0.55, 1.3, 5.9, 5.5, "多维差距亮点与尽调重点", gap_lines)
        probe_lines: List[str] = []
        if hlinks:
            probe_lines.extend([f"【表面竞品关联】{x['pair']}：{x['link_type']}（{x['evidence']}）" for x in hlinks[:3]])
        else:
            probe_lines.append(f"股权/高管关联排查：已穿透 {probed_n} 家主体，暂未检出表面竞品实为关联方线索。" if probed_n >= 2 else "单企基线模式无跨主体配对关联核验。")
        if clashes:
            probe_lines.extend([f"【同买家交锋】{c['buyer']}：{c['participants']}" for c in clashes[:3]])
        else:
            probe_lines.append("招采正面交锋排查：当前样本暂未检出同买家直接交锋记录。" if probed_n >= 2 else "补充对标竞品后可自动穿透共同采购买家。")
        _add_card(s9, 6.8, 1.3, 5.98, 5.5, "表面竞品关联方与同买家交锋排查", probe_lines, fill_color=AMBER_BG if (hlinks or clashes) else CARD_BG)
    else:
        _add_header(s9, "差异化竞争定位与下一步尽调路线", "围绕多维差距、结构比率与高频标讯区域开展精准业务核验", 9, total_slides)
        gap_lines = (
            [f"相对优势：{x}" for x in (forensics.get("strength_highlights") or [])[:3]]
            + [f"客观差距：{x}" for x in (forensics.get("gap_highlights") or [])[:3]]
        ) or [
            "核查对标池中维度覆盖率低于 80% 主体的关键字段缺口。",
            "对舆情负面大于 0 的主体，进一步调取公开舆情明细区分诉讼/合规与传播噪音。",
            "核对招投标明细中的主要客户与单笔金额区间，区分代理或联合体中标。",
        ]
        _add_card(s9, 0.55, 1.3, 5.9, 5.5, "阶段一：多维差距与口径校准", gap_lines)
        _add_card(
            s9, 6.8, 1.3, 5.98, 5.5, "阶段二：商业协同与客群跟进",
            [
                "使用同目录《竞品多维横向对标矩阵.xlsx》在商务/产品评审会直接复核定量与结构比率差异。",
                "打开《竞品雷达对比沙盘.html》交互勾选核心竞品进行管理层实时推演。",
                "若发现新竞品主体，随时追加至对标名单并重渲染终稿。",
            ],
        )

    # Slide 10: Scope & Compliance
    s10 = prs.slides.add_slide(blank)
    _add_header(s10, "数据来源、审计口径与免责边界", "确保交付内容满足证据可回溯与不跨边界外推要求", 10, total_slides)
    _add_card(
        s10, 0.55, 1.3, 12.23, 5.4, "合规与客观性声明",
        [
            "1. 数据来源：公开企业大数据服务（工商 / 经营 / 专利 / 商标 / 标讯 / 舆情 / 资质）。",
            "2. 缺失与零值：'-' 表示接口未返回或未披露；'0' 表示接口明确返回为零，绝不混用。",
            "3. 结构比率口径：发明专利占比、有效商标率、近一年获证活跃度均基于原始计数推算并标注“约”，不得再二次舍入计算。",
            "4. 单企基线防线：仅有单个分析主体时，本套件严禁生成排名、领先性、份额或竞争力定级结论。",
            "5. 负面舆情原则：负面舆情记录单列警示，不使用正面新闻数量抵消负面风险。",
        ],
        fill_color=AMBER_BG,
    )

    prs.save(output_path)
    return output_path
