#!/usr/bin/env python3
"""Editable competitive briefings with projection charts from the benchmark matrix."""
from __future__ import annotations

import html as _html
import io
import pathlib
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Dict, List, Mapping, Sequence, Tuple
from unicodedata import east_asian_width

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from competitor_benchmark import build_competitor_benchmark_model, enrich_benchmark_structural_ratios
from comp_forensics import build_comp_forensics
from chart_evidence import launch_chart_browser
from data_insights_engine import INSIGHTS_INSUFFICIENT_NOTICE, _compose_one_sentence, build_data_insights
from report_layout_flow import has_ordered_insight_copy
from deck_art import cover_svg


def _rasterize_svgs_to_png_bytes(items: Sequence[Tuple[str, str, int]]) -> Dict[str, bytes]:
    """Batch-render (key, svg_str, css_width_px) into 2x retina PNG bytes in ONE Playwright page."""
    if not items:
        return {}
    blocks: List[str] = []
    for idx, (key, svg, width_px) in enumerate(items):
        wrap_style = (
            f"display:block;background:#ffffff;width:{int(width_px)}px;box-sizing:border-box;"
        )
        blocks.append(
            f'<div class="svg-wrap" id="svg_{idx}" data-key="{_html.escape(key, quote=True)}" style="{wrap_style}">'
            f'{svg}</div>'
        )
    doc_html = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        "body{margin:0;padding:12px;background:#ffffff;"
        "font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB','Microsoft YaHei','Noto Sans CJK SC','Noto Sans SC','Source Han Sans SC','WenQuanYi Micro Hei',sans-serif;}"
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
        browser = launch_chart_browser(p)
        try:
            ctx = browser.new_context(viewport={"width": 1640, "height": 1800}, device_scale_factor=2)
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


SLIDE_WIDTH = 13.333
SLIDE_HEIGHT = 7.5
LEFT = 0.74
RIGHT = 12.59
WHITE = RGBColor.from_string("FFFFFF")


@dataclass(frozen=True)
class Theme:
    paper: RGBColor
    ink: RGBColor
    muted: RGBColor
    rule: RGBColor
    accent: RGBColor
    wash: RGBColor


DUEL = Theme(*map(RGBColor.from_string, ("FFFEFB", "321E24", "705D5B", "DFD2C7", "AF3526", "F5EDE6")))
COHORT = Theme(*map(RGBColor.from_string, ("FFFFFF", "082F34", "486268", "CFDEDD", "007967", "EDF5F3")))


def _highlight(theme):
    return RGBColor.from_string("FFAE8A" if theme is DUEL else "A2F0C7")


def _display(value: Any) -> str:
    return "-" if value in (None, "") else str(value)


def _font_size(copy: str, width: float, height: float, size: int) -> int:
    # Leave headroom for East Asian font substitution and paragraph leading in Office.
    weights = [
        sum(1 if east_asian_width(ch) in "WFA" else 0.58 for ch in line)
        for line in copy.replace("\v", "\n").splitlines()
    ]
    for pt in range(size, 9, -1):
        line_capacity = width * 72 / (pt * 1.04)
        lines = sum(1 + int(weight / line_capacity) for weight in weights) or 1
        if lines * pt * 1.24 <= height * 72:
            return pt
    return 10


def _put(slide, copy, x, y, w, h, theme, size=18, *, bold=False, color=None, align=PP_ALIGN.LEFT):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = Pt(0)
    _format_text(tf, _display(copy), w, h, theme, size, bold=bold, color=color, align=align)
    return box


def _format_text(tf, text, w, h, theme, size, *, bold=False, color=None, align=PP_ALIGN.LEFT):
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.word_wrap = True
    paragraph = tf.paragraphs[0]
    paragraph.alignment = align
    paragraph.space_before = paragraph.space_after = Pt(0)
    # A paragraph translates vertical tabs into native breaks, unlike a literal run.
    paragraph.text = text
    font_size = Pt(_font_size(text, w, h, size))
    for run in paragraph.runs:
        run.font.name = "Microsoft YaHei"
        run.font.size = font_size
        run.font.bold = bold
        run.font.color.rgb = color if color is not None else theme.ink
        family = OxmlElement("a:ea")
        family.set("typeface", "Microsoft YaHei")
        props = run._r.get_or_add_rPr()
        props.set("lang", "zh-CN")
        props.append(family)


def _rect(slide, x, y, w, h, color):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    style = shape._element.find(qn("p:style"))
    if style is not None:
        shape._element.remove(style)
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    shape.shadow.inherit = False


def _rule(slide, y, theme, *, left=LEFT, right=RIGHT):
    _rect(slide, left, y, right - left, 0.018, theme.rule)


def _new_slide(prs, theme):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = theme.paper
    return slide


def _page(prs, theme, section, title, note=""):
    slide = _new_slide(prs, theme)
    _put(slide, section, LEFT, 0.36, 9.0, 0.28, theme, 13, bold=True, color=theme.accent)
    _put(slide, f"{len(prs.slides):02}", 11.75, 0.31, 0.84, 0.36, theme, 14,
         align=PP_ALIGN.RIGHT, color=theme.muted)
    _put(slide, title, LEFT, 0.78, 11.85, 0.69, theme, 31, bold=True)
    if note:
        _put(slide, note, LEFT, 1.47, 11.85, 0.45, theme, 14, color=theme.muted)
    return slide


def _short_names(names):
    shortened = [re.sub(r"(股份有限公司|有限责任公司|有限公司)$", "", name) or name for name in names]
    return dict(zip(names, [short if shortened.count(short) == 1 else full for full, short in zip(names, shortened)]))


def _cover(prs, theme, names, scope, source, art):
    slide = _new_slide(prs, theme)
    duo = theme is DUEL
    slide.background.fill.fore_color.rgb = RGBColor.from_string("FAF6ED" if duo else "082F34")
    if art:
        image = slide.shapes.add_picture(io.BytesIO(art), 0, 0, prs.slide_width, prs.slide_height)
        image.name = "双企业对照封面" if duo else "同行研究封面"
    ink, accent = (theme.ink, theme.accent) if duo else (WHITE, _highlight(theme))
    mode = "双企业同口径比较" if duo else "同行样本比较" if len(names) > 1 else "企业资料概况"
    label = "竞争分析简报" if len(names) > 1 else "企业资料简报"
    primary = names[0] if names else scope
    short = _short_names(names)
    _put(slide, label, LEFT, 0.70, 5.8, 0.36, theme, 16, bold=True, color=accent)
    _put(slide, short.get(primary, primary), LEFT, 1.81, 6.49, 1.04, theme, 43, bold=True, color=ink)
    _put(slide, mode, LEFT, 2.91, 6.49, 0.93, theme, 46, bold=True, color=accent)
    _put(slide, primary, LEFT, 4.46, 6.45, 0.57, theme, 18, color=ink)
    if len(names) > 1:
        peers = "、".join(short[name] for name in names[1:4])
        if len(names) > 4:
            peers += f"等 {len(names) - 1} 家企业"
        _put(slide, f"比较对象    {peers}", LEFT, 5.07, 6.38, 0.65, theme, 16, color=ink)
    stamp = str(source.get("generated_at") or "")[:10]
    footer = "    /    ".join(part for part in ("样例演练" if source.get("dry_run") else "", stamp) if part)
    if footer:
        _put(slide, footer, LEFT, 6.51, 6.2, 0.32, theme, 14, color=ink)


_METRIC_COPY = {
    "注册资本(万元)": "注册资本",
    "实缴资本(万元)": "实缴资本",
    "上榜/荣誉榜单数": "入选榜单数",
    "发明总占比(授权+申请)": "发明授权与申请合计占比",
    "45类商标覆盖数": "商标类别覆盖",
    "近一年获证活跃度": "近一年获证占比",
    "累计中标统计(全量)": "累计中标次数",
    "当前/近12月风险项数": "存续及近12个月风险类别数",
    "历史已结风险项数": "历史已结风险类别数",
    "负面舆情条数(单列)": "负面舆情条数",
}
_DOMAIN_COPY = {
    "工商基础": "工商登记", "经营成长": "经营资料", "人才招聘": "招聘记录", "专利创新": "专利结构",
    "商标品牌": "商标登记", "资质壁垒": "资质认定", "市场标讯": "招投标记录", "司法风险": "司法与行政记录",
    "舆情声誉": "公开舆情",
}


def _metric_name(row):
    metric = row["metric"]
    return _METRIC_COPY.get(metric, metric)


def _metric_unit(row):
    unit = row.get("unit", "")
    if row.get("is_ratio"):
        return ""
    if unit.startswith("类("):
        return "" if row.get("num_key") == "tm_class_count" else "类"
    return unit if unit in {"万元", "次", "项", "个", "城", "件", "条", "类"} else ""


def _value(row, name):
    value = _display(row["displays"].get(name))
    unit = _metric_unit(row)
    if unit == "万元" and re.search(r"(?:[万亿]元?|元)(?:\s*(?:人民币|美元|港币|港元|欧元))?$", value.strip()):
        return value
    return f"{value} {unit}" if value != "-" and unit and not value.endswith(unit) else value


def _grid(slide, theme, headers, rows, widths, *, y=2.06, rh=0.56, size=15, emphasize=1):
    # Alternate row shading keeps long names traceable without a grid of rules.
    for idx, values in enumerate([headers, *rows]):
        if idx == 0 or idx % 2 == 0:
            _rect(slide, LEFT, y, sum(widths), rh, theme.ink if idx == 0 else theme.wash)
        x = LEFT
        for col, (value, width) in enumerate(zip(values, widths)):
            ink = WHITE if idx == 0 else theme.accent if col == emphasize else theme.ink
            if value == "":
                x += width
                continue
            _put(slide, value, x + 0.12, y + 0.04, width - 0.24, rh - 0.08, theme,
                 size - 1 if idx == 0 else size, bold=idx == 0 or col == emphasize, color=ink,
                 align=PP_ALIGN.LEFT if col == 0 else PP_ALIGN.CENTER)
            x += width
        y += rh


_LEAD_KEYS = (
    "patent_total", "invention_lic", "inv_patent_ratio_num", "winbid_total", "cert_total", "tm_valid",
)


def _numeric_value(row, name):
    key = "raw_values" if row.get("is_ratio") else "values"
    value = row.get(key, {}).get(name)
    return value if type(value) in (int, float) and float("-inf") < value < float("inf") else None


def _pair_gap(row, names):
    a, b = (_numeric_value(row, name) for name in names)
    if a is None or b is None:
        return "-"
    a, b = (Decimal(str(value)) for value in (a, b))
    if row.get("is_ratio"):
        return f"约 {abs(a - b):.1f} 个百分点"
    unit = f" {_metric_unit(row)}" if _metric_unit(row) else ""
    delta = format(abs(a - b), "f").removesuffix(".0")
    return f"{delta}{unit}"


def _comparison_title(metrics, names, default):
    for key in ("winbid_total", "patent_total", "invention_lic"):
        row = metrics.get(key)
        if not row:
            continue
        target, *others = [_numeric_value(row, name) for name in names]
        if target is None or not others or None in others:
            continue
        if target > max(others) or target < min(others):
            direction = "高于" if target > max(others) else "低于"
            peer = "比较企业" if len(names) == 2 else f"其余 {len(others)} 家企业"
            label = "累计中标" if key == "winbid_total" else _metric_name(row)
            return f"{label} {_value(row, names[0])}，{direction}{peer}"
    return default


def _range_plot(page, theme, row, names, x, y, width):
    # All points on a row share the same zero and maximum, including the target.
    target, *peers = [_numeric_value(row, name) for name in names]
    disclosed = [value for value in peers if value is not None]
    if target is None or not disclosed:
        return
    peak = max(target, *disclosed) or 1
    start = x + width * min(disclosed) / peak
    end = x + width * max(disclosed) / peak
    _rect(page, x, y - 0.009, width, 0.018, theme.rule)
    _rect(page, start - 0.025, y - 0.055, end - start + 0.05, 0.11, theme.muted)
    _rect(page, x + width * target / peak - 0.037, y - 0.148, 0.074, 0.296, theme.accent)


def _summary_page(prs, theme, names, short_names, rows):
    metrics = {row["num_key"]: row for row in rows}
    rows = [metrics[key] for key in _LEAD_KEYS
            if key in metrics and any(metrics[key]["displays"].get(name) not in (None, "-") for name in names)]
    if not rows:
        return
    if len(names) == 2:
        page = _page(prs, theme, "关键指标并列比较    /    " + short_names[names[0]],
                     _comparison_title(metrics, names, "两家企业的披露值与差额"),
                     "差值为两家企业数值之差的绝对值。比例差值由原始计数推算。")
        results = [(_metric_name(row), *(_value(row, name) for name in names), _pair_gap(row, names)) for row in rows]
        _grid(page, theme, ("指标", *(short_names[name] for name in names), "差值"), results,
              (3.22, 2.89, 2.89, 2.85), rh=0.68, size=18)
    elif len(names) > 2:
        page = _page(prs, theme, "同行披露区间    /    " + short_names[names[0]],
                     _comparison_title(metrics, names, "目标企业与同行的披露区间"),
                     "每行从零起算。绿色竖线表示研究企业的数值，灰色线段表示同行的最低值至最高值。")
        results = []
        for row in rows:
            peer_values = [(v, name) for name in names[1:] if (v := _numeric_value(row, name)) is not None]
            values = [_value(row, name) for _, name in sorted(peer_values)]
            interval = "-" if not values else values[0] if values[0] == values[-1] else f"{values[0]} 至 {values[-1]}"
            results.append((_metric_name(row), _value(row, names[0]), "", interval, f"{len(values)} / {len(names)-1} 家"))
        _grid(page, theme, ("指标", short_names[names[0]], "相对位置", "同行披露区间", "同行覆盖"), results,
              (2.08, 2.58, 2.32, 3.38, 1.49), rh=0.68, size=17)
        for i, row in enumerate(rows):
            _range_plot(page, theme, row, names, LEFT + 4.81, 2.06 + (i + 1.5) * 0.68, 2.02)


def _insight_page(prs, theme, payload):
    items = payload.get("data_insights") or build_data_insights(payload)
    ordered = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        evidence, conclusion = (str(item.get(key) or "") for key in ("evidence", "conclusion"))
        if not evidence or not conclusion:
            continue
        # The deck uses the most direct, already-confirmed facts rather than duplicating the full report.
        sentence = _compose_one_sentence(evidence, conclusion, 0)
        if has_ordered_insight_copy(sentence, {"data_insights": [item]}):
            ordered.append((str(item.get("topic") or ""), sentence))
    page = _new_slide(prs, theme)
    page.background.fill.fore_color.rgb = theme.ink
    accent = _highlight(theme)
    _put(page, "数据洞察", LEFT, 0.47, 9.6, 0.36, theme, 15, bold=True, color=accent)
    _put(page, f"{len(prs.slides):02}", 11.75, 0.47, 0.84, 0.36, theme, 14, align=PP_ALIGN.RIGHT, color=WHITE)
    if not ordered:
        _put(page, INSIGHTS_INSUFFICIENT_NOTICE, LEFT, 2.24, 11.7, 1.85, theme, 23, color=WHITE)
        return
    preferred = [sentence for topic, sentence in ordered if topic in {"交叉核验", "补充核查"}]
    excerpts = preferred[:2] or [min(ordered, key=lambda item: len(item[1]))[1]]
    _put(page, "哪些差异还需要核实", LEFT, 1.08, 11.72, 0.78, theme, 34, bold=True, color=WHITE)
    for idx, sentence in enumerate(excerpts):
        y = 2.18 + idx * 2.26 if len(excerpts) == 2 else 2.75
        label = "专利权属" if "专利" in sentence else "采购项目" if "采购" in sentence else "比较依据"
        _put(page, f"{idx + 1:02}", LEFT, y + 0.10, 1.81, 0.85, theme, 42, bold=True, color=accent)
        _put(page, label, LEFT, y + 1.02, 2.08, 0.44, theme, 17, color=WHITE)
        sentence = re.sub(r"。(?=\S)", "。\v", sentence, count=1)
        _put(page, sentence, 3.00, y, 9.58, 1.92, theme, 20, color=WHITE)


def _figure_plan(theme, rows, names):
    """Scale each metric independently from zero. Keep the numbers in editable text."""
    metrics = {row["num_key"]: row for row in rows
               if any(_numeric_value(row, name) is not None for name in names)}
    groups = [
        ("专利结构", ("patent_total", "inv_patent_ratio_num")),
        ("招投标记录", ("winbid_total",)) if "winbid_total" in metrics else ("标讯记录", ("bidding_total",)),
        ("招聘情况", ("rec_current_jobs", "rec_avg_salary")),
    ]
    # Use other disclosed metrics when a sparse sample cannot fill two plots.
    for alternative in (
        ("商标登记", ("tm_valid", "tm_valid_ratio_num")),
        ("资质认定", ("cert_total", "cert_active_ratio_num")),
        ("公开舆情", ("news_total", "news_negative")),
    ):
        if sum(key in metrics for _, keys in groups for key in keys) >= 2:
            break
        groups.append(alternative)
    graphics = [("cover", cover_svg(theme is DUEL), 1600)]
    pages = []
    for section, keys in groups:
        group = [metrics[k] for k in keys if k in metrics]
        if not group:
            continue
        for start in range(1, max(len(names), 2), 4):
            chosen = names[:1] + names[start:start + 4]
            if not chosen:
                continue
            plots = []
            for row in group:
                key = f"{row['num_key']}-{start}"
                values = [_numeric_value(row, name) for name in chosen]
                if all(x is None for x in values):
                    continue
                high = max((x for x in values if x is not None), default=0) or 1
                marks = []
                for idx, val in enumerate(values):
                    if val is None:
                        continue
                    y = idx * 100 + 69
                    color = theme.accent if idx == 0 else ("CF9987" if theme is DUEL else "82AAA9")
                    marks.append(f'<rect x="0" y="{y}" width="660" height="14" fill="#{theme.wash}"/>')
                    if val > 0:
                        marks.append(f'<rect x="0" y="{y}" width="{660 * val / high}" height="14" fill="#{color}"/>')
                height = 100 * len(values)
                svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="660" height="{height}" '
                       f'viewBox="0 0 660 {height}"><rect width="660" height="{height}" fill="#{theme.paper}"/>'
                       + "".join(marks) + "</svg>")
                graphics.append((key, svg, 660))
                plots.append((key, row))
            if plots:
                pages.append((section, chosen, plots))
    return pages, graphics


def _chart_pages(prs, theme, pages, png_map, short_names):
    notes = {
        "专利结构": "发明授权占比按发明授权数除以专利总数推算。两图分别从零起算。",
        "招投标记录": "按公开统计汇总各年度中标次数。采购方明细另按取得的标讯样本统计。",
        "标讯记录": "按公开披露的招投标记录计数，同一项目可能发布多条公告。",
        "商标登记": "有效商标率按有效商标数除以商标总数推算。",
        "资质认定": "近一年获证占比按近一年取得的证书数除以证书总数推算。",
        "公开舆情": "只计入已判定情感的公开报道。",
        "招聘情况": "在招岗位为查询日仍开放的职位。平均薪资按招聘信息统计，单位为元／月。",
    }
    for section, names, plots in pages:
        primary = names[0]
        first = plots[0][1]
        title = "与".join(_metric_name(row) for _, row in plots)
        if section == "专利结构" and len(plots) == 2:
            share = _value(plots[1][1], primary)
            if share != "-" and _value(first, primary) != "-":
                title = f"专利共 {_value(first, primary)}，其中发明授权占比{share}"
        elif section == "招聘情况" and len(plots) == 2:
            salary = _value(plots[1][1], primary)
            if salary != "-" and _value(first, primary) != "-":
                title = f"在招岗位 {_value(first, primary)}，平均薪资 {salary}"
        single = len(plots) == 1
        if single:
            title = _metric_name(first)
            if len(names) > 1:
                title = f"各企业的{title}"
        note = notes[section]
        if single and section == "专利结构":
            note = "按公开专利统计汇总。" if first["num_key"] == "patent_total" else "发明授权占比按发明授权数除以专利总数推算。"
        page = _page(prs, theme, section + "    /    " + short_names[primary], title, note)
        if single:
            label, figure, caption = short_names[primary], _value(first, primary), _metric_name(first)
            if section == "招投标记录" and len(names) > 1:
                eligible = [n for n in names[1:] if _numeric_value(first, n) is not None]
                target = _numeric_value(first, primary)
                if eligible and target is not None:
                    peer = min(eligible, key=lambda n: abs(target - _numeric_value(first, n)))
                    label = "与" + short_names[peer] + "相比"
                    figure = _pair_gap(first, (primary, peer))
                    caption = "中标次数相同" if target == _numeric_value(first, peer) else (
                        "研究企业多中标" if target > _numeric_value(first, peer) else "研究企业少中标")
            _put(page, label, LEFT, 2.86, 4.45, 0.74, theme, 19, bold=True)
            _put(page, caption, LEFT, 3.75, 4.38, 0.48, theme, 18, color=theme.muted)
            _put(page, figure, LEFT, 4.32, 4.38, 1.12, theme, 54,
                 bold=True, color=theme.accent)
        for i, (key, row) in enumerate(plots):
            x, width = (5.51, 7.08) if single else (LEFT + 6.24 * i, 5.61)
            if not single:
                heading = "发明授权占比" if row["num_key"] == "inv_patent_ratio_num" else _metric_name(row)
                _put(page, heading, x, 2.32, width, 0.46, theme, 20, bold=True)
            top, bottom = (2.31, 6.76) if single else (2.98, 6.84)
            step = min((bottom - top) / len(names), 1.59)
            if key in png_map:
                pic = page.shapes.add_picture(io.BytesIO(png_map[key]), Inches(x), Inches(top),
                                              Inches(width), Inches(step * len(names)))
                pic.name = _metric_name(row)
            for j, name in enumerate(names):
                y = top + step * j
                h = step * 0.60
                color = theme.accent if j == 0 else theme.ink
                _put(page, short_names[name], x, y, width * 0.57, h, theme, 17, bold=j == 0, color=color)
                _put(page, _value(row, name), x + width * 0.58, y, width * 0.42, h, theme, 20,
                     align=PP_ALIGN.RIGHT, color=color, bold=True)


def _market_pages(prs, theme, forensics, short_names):
    overlap = forensics.get("bidding_overlap") or {}
    missing = overlap.get("missing_terminal_buyer_samples") or []
    buyers = overlap.get("overlapping_buyers") or forensics.get("bidding_clashes") or []
    funnels = overlap.get("bid_funnel") or []
    distinct = overlap.get("exclusive_strongholds") or []
    if not (missing or buyers or funnels or distinct):
        return
    if missing:
        note = "部分企业缺少可识别的终端采购方，当前样本无法完整比较采购方交集。"
    elif buyers:
        n = overlap.get("overlapping_count") or len(buyers)
        note = f"已识别 {n} 家重合采购方。重合仅反映采购方相同，具体项目需核对标段。"
    elif len(funnels) > 1 and all((row.get("unique_terminal_buyers") or 0) > 0 for row in funnels) and not forensics.get("probe_errors"):
        note = "在已识别的终端采购方样本中未见重合记录。"
    else:
        note = "当前样本不足以比较采购方交集。"
    for start in range(0, max(1, len(funnels)), 6):
        page = _page(prs, theme, "采购方样本", "哪些采购方可以比较", note)
        if funnels:
            funnel_rows = [(
                short_names.get(row.get("entity"), row.get("entity")), row.get("sample_count"),
                row.get("unique_terminal_buyers"), row.get("agencies_filtered"),
            ) for row in funnels[start:start + 6]]
            _grid(page, theme, ("企业", "标讯样本（条）", "终端采购方（家）", "排除代理记录（条次）"),
                  funnel_rows, (4.38, 2.13, 2.35, 2.99), y=2.35, rh=min(0.84, 3.78 / (len(funnel_rows) + 1)), size=17)
        if missing:
            labels = "、".join(short_names.get(name, name) for name in missing)
            _put(page, f"缺少采购方样本的企业 · {labels}", LEFT, 6.29, 11.85, 0.46, theme, 15,
                 color=theme.accent)
    if buyers:
        page = _page(prs, theme, "采购方样本", "重合采购方举例",
                     "按已识别样本列出代表记录。最近日期和记录数按本次样本统计。")
        rows = [(row.get("buyer"), row.get("region"), row.get("competitor_count"), row.get("total_bids"),
                 row.get("latest_date")) for row in buyers[:7]]
        _grid(page, theme, ("终端采购方", "地区", "涉及企业（家）", "标讯（条）", "最近日期"),
              rows, (5.30, 1.35, 1.62, 1.42, 2.16), rh=0.57, size=15, emphasize=0)
    if distinct:
        page = _page(prs, theme, "采购方样本", "仅与一家企业有记录的采购方",
                     "下列采购方在本次标讯样本中只对应一家企业，其他合作关系需查阅更多公告。")
        rows = [(row.get("buyer"), short_names.get(row.get("entity"), row.get("entity")), row.get("bid_count"),
                 row.get("win_count"), row.get("latest_date")) for row in distinct[:7]]
        _grid(page, theme, ("终端采购方", "对应企业", "标讯（条）", "中标（次）", "最近日期"),
              rows, (4.32, 2.75, 1.44, 1.44, 1.90), rh=0.57, size=15, emphasize=0)


def _risk_pages(prs, theme, forensics, short_names):
    records = [
        row for row in (forensics.get("risk_dual_matrix") or [])
        if row.get("current_items") or row.get("historical_items")
    ]
    for start in range(0, len(records), 3):
        page = _page(prs, theme, "司法与行政记录", "近期记录与历史记录",
                     "每家列示近期和历史记录各最多两类。裁判、公告及执行记录应按原文核对案件角色。")
        for idx, row in enumerate(records[start:start + 3]):
            y = 2.10 + idx * 1.53
            name = row.get("entity")
            _put(page, short_names.get(name, name), LEFT, y, 2.85, 0.65, theme, 18, bold=True)
            for key, heading, x in (("current_items", "近期及存续", 3.79), ("historical_items", "历史记录", 8.34)):
                _put(page, heading, x, y, 2.78, 0.29, theme, 12, bold=True, color=theme.accent)
                labels = [str(item["label"]) for item in (row.get(key) or [])[:2] if item.get("label")]
                # A dedicated date column keeps both engines from wrapping ISO dates at a hyphen.
                entries: list[tuple[str, str]] = []
                for label in labels or ["-"]:
                    match = re.fullmatch(r"(.+?)（(?:历史)?最新\s+(\d{4}-\d{2}-\d{2})(?:[；;]\s*([^）]+))?）", label)
                    if match:
                        record, date, detail = match.groups()
                        entries.append((f"{record}（{detail}）" if detail else record, date))
                    else:
                        entries.append((label, ""))
                if any(date for _, date in entries):
                    _put(page, "最近日期", x + 2.86, y, 1.38, 0.29, theme, 12, bold=True,
                         color=theme.accent, align=PP_ALIGN.RIGHT)
                for i, (label, date) in enumerate(entries):
                    top = y + 0.34 + i * 0.50
                    _put(page, label, x, top, 2.78 if date else 4.24, 0.46, theme, 14)
                    if date:
                        _put(page, date, x + 2.86, top, 1.38, 0.46, theme, 13,
                             color=theme.muted, align=PP_ALIGN.RIGHT)
            _rule(page, y + 1.42, theme)


_OFFICIAL_SCOPE = {
    "专利总数": "公开专利统计合计",
    "商标总数": "公开商标统计合计",
    "有效商标数": "按商标的有效状态统计",
    "45类商标覆盖数": "已覆盖的国际商标分类数／全部 45 类",
    "资质证书数": "已披露的资质证书数量",
    "近一年获证数": "按获证日期统计近一年数量",
    "招投标记录总量": "公开招投标活动记录，含采购和中标角色",
    "累计中标统计": "各年度中标统计合计",
    "在招岗位数": "按查询时仍开放的岗位统计",
    "舆情统计总量": "含正面、中立、负面和情感未知记录。同业比较使用已判定情感的记录。",
    "负面舆情统计": "按已判定为负面的记录单独统计",
}


def _metric_heading(rows):
    subjects = {
        "专利": "专利", "商标": "商标", "资质": "资质", "获证": "资质", "中标": "招投标",
        "招投标": "招投标", "在招": "招聘", "舆情": "舆情",
    }
    domains = [domain for word, domain in subjects.items() if any(word in label for label, *_ in rows)]
    return "、".join(dict.fromkeys(domains)) or "公开指标及统计口径"


def _official_metrics_pages(prs, theme, metrics, primary):
    rows = [
        (str(item["label"]), _display(item.get("value")), _OFFICIAL_SCOPE.get(item["label"], item.get("hint") or ""))
        for item in metrics if isinstance(item, Mapping) and item.get("label")
    ]
    widths = (2.85, 3.25, 5.75)
    row_height = 0.68
    for start in range(0, len(rows), 6):
        slide = _page(prs, theme, "目标企业公开统计", _metric_heading(rows[start:start + 6]), primary)
        values = [("指标", "披露值", "统计口径"), *rows[start:start + 6]]
        table = slide.shapes.add_table(len(values), 3, Inches(LEFT), Inches(2.07), Inches(sum(widths)),
                                       Inches(row_height * len(values))).table
        table.first_row = table.horz_banding = False
        for column, width in zip(table.columns, widths):
            column.width = Inches(width)
        for idx, row in enumerate(values):
            table.rows[idx].height = Inches(row_height)
            for col, text in enumerate(row):
                cell = table.cell(idx, col)
                # PowerPoint reads alignment from tcPr and expects borders before the fill.
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                for side in ("lnL", "lnR", "lnT", "lnB"):
                    line = OxmlElement(f"a:{side}")
                    line.append(OxmlElement("a:noFill"))
                    cell._tc.get_or_add_tcPr().append(line)
                cell.fill.solid()
                cell.fill.fore_color.rgb = theme.ink if idx == 0 else theme.wash if idx % 2 == 0 else theme.paper
                cell.margin_left = cell.margin_right = Inches(0.12)
                cell.margin_top = cell.margin_bottom = Inches(0.04)
                _format_text(cell.text_frame, text, widths[col] - 0.24, row_height - 0.08, theme,
                             15, bold=idx == 0 or col == 1, color=WHITE if idx == 0 else theme.accent if col == 1 else None)



_INDEX_LABELS = {
    "资本规模(注册)": "注册资本", "专利存量规模": "专利总数", "发明授权深度": "发明授权",
    "有效商标品牌": "有效商标", "资质证书壁垒": "资质证书", "招投标活跃度": "招投标",
    "招聘人才动能": "在招岗位", "行业榜单认可": "入选榜单", "团队与经营体量": "人员规模",
}


def _appendix(prs, theme, entities, short_names, rows, radar=None):
    if not entities:
        return
    axes = [item["name"] for item in (radar or {}).get("indicators", [])]
    series = {item["name"]: item.get("raw_scores", {}) for item in (radar or {}).get("series", [])}
    for start in range(0, len(entities), 5):
        page = _page(prs, theme, "比较范围", "纳入比较的企业", "企业名称下方列出有数据的业务主题占比。")
        batch = entities[start:start + 5]
        width = 7.34 / max(1, len(axes))
        for i, key in enumerate(axes):
            _put(page, _INDEX_LABELS.get(key, key), 5.25 + i * width, 2.11, width, 0.48,
                 theme, 14, bold=True, align=PP_ALIGN.CENTER)
        for i, entity in enumerate(batch):
            y = 2.78 + i * min(1.06, 3.65 / len(batch))
            label = "研究企业" if start + i == 0 else "同行企业"
            _put(page, entity["name"], LEFT, y, 4.41 if axes else 11.8, 0.36, theme, 16, bold=True)
            pct = entity.get("coverage_pct")
            coverage = "-" if pct is None else f"{pct}%"
            _put(page, f"{label}    /    主题覆盖 {coverage}", LEFT, y + 0.38, 4.41, 0.29, theme, 12, color=theme.muted)
            for j, key in enumerate(axes):
                value = series.get(entity["name"], {}).get(key)
                x = 5.25 + j * width
                strong = value == 100
                if value is not None:
                    _rect(page, x + 0.026, y, width - 0.052, 0.64, theme.accent if strong else theme.wash)
                _put(page, _display(value), x, y, width, 0.64, theme, 17, align=PP_ALIGN.CENTER,
                     color=WHITE if strong else theme.ink, bold=strong)
        if axes:
            _put(page, "各列按样本内最高值折算为 100。最高值大于零时，低于 10 的刻度按 10 显示。横杠表示无披露值。",
                 LEFT, 6.58, 11.85, 0.49, theme, 13, color=theme.muted)
    # Similar domains share a page. Keeping the target in each column group makes large comparisons readable.
    domain_groups = (
        ("工商基础", "经营成长"), ("人才招聘",), ("专利创新",), ("商标品牌",), ("资质壁垒",),
        ("市场标讯", "司法风险", "舆情声誉"),
    )
    names = [entity["name"] for entity in entities]
    for start in range(1, max(2, len(names)), 3):
        selected = [names[0], *names[start:start + 3]]
        for domains in domain_groups:
            relevant = [row for row in rows if row["category"] in domains and row["metric"] != "风险时效分层研判"
                        and any(row["displays"].get(name) not in (None, "-") for name in selected)]
            # Avoid isolated two- or three-line continuations on an otherwise empty slide.
            span = (len(relevant) + 1) // 2 if 8 <= len(relevant) <= 14 else 7
            for offset in range(0, len(relevant), span):
                subset = relevant[offset:offset + span]
                title = "、".join(_DOMAIN_COPY[domain] for domain in dict.fromkeys(row["category"] for row in subset))
                page = _page(prs, theme, "指标附录", title, "横杠表示本次未取得对应数值。0 表示原始统计为零。")
                results = [(_metric_name(row), *(_value(row, name) for name in selected)) for row in subset]
                _grid(page, theme, ("指标", *(short_names[name] for name in selected)), results,
                      (3.60, *((11.85 - 3.60) / len(selected),) * len(selected)), rh=min(0.81, 4.90 / (len(subset) + 1)), size=16)


def _scope_pages(prs, theme, source):
    quality = source.get("quality_report") or {}
    coverage = quality.get("detail_coverage") or []
    sections, total = quality.get("populated_sections"), quality.get("total_sections")
    hygiene = source.get("data_hygiene") or {}
    note = str(quality.get("scope_note") or "").strip()
    if not note and sections is not None and total:
        note = f"已有记录的业务主题 {sections} / {total} 项。"
    for start in range(0, max(1, len(coverage)), 6):
        page = _page(prs, theme, "数据说明", "数据来源与口径", note)
        stamp = str(source.get("generated_at") or "")[:10]
        _put(page, "公开工商资料、专利及商标登记、资质认定、招投标公告、招聘、司法及舆情记录"
             + (f" · 整理日期 {stamp}" if stamp else ""),
             LEFT, 2.08, 11.83, 0.46, theme, 17, bold=True)
        if coverage:
            rows = [(row.get("scope"), row.get("fetched"), row.get("total"),
                     "本次明细已取齐" if row.get("status") == "complete" else "按已取得的明细解读")
                    for row in coverage[start:start + 6]]
            _grid(page, theme, ("明细类型", "本次取得", "统计总量", "范围说明"), rows,
                  (4.29, 1.62, 1.62, 4.32), y=2.61, rh=0.44, size=15)
        agencies = hygiene.get("agencies_filtered")
        notes = [
            "比例由原始计数推算，以「约」标示。公开累计中标次数和标讯明细样本分别列示。",
            "重合采购方统计排除识别为代理机构的记录。"
            if agencies is None else f"重合采购方统计已排除识别为代理机构的记录 {agencies} 条次。",
        ]
        _put(page, "\v".join(notes), LEFT, 6.04, 11.85, 0.65, theme, 14, color=theme.muted)


def build_benchmark_deck(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    html_text: str | None = None,
) -> pathlib.Path:
    """Build a scene-specific 16:9 report without changing the chart or data contracts."""
    source = payload.get("data_source") or {}
    core = payload.get("core_analysis") or {}
    dry_run = bool(source.get("dry_run"))
    model = core.get("competitor_benchmark") or build_competitor_benchmark_model(payload, dry_run=dry_run)
    model = enrich_benchmark_structural_ratios(dict(model))
    forensics = core.get("comp_forensics")
    if not isinstance(forensics, Mapping):
        enabled = (source.get("enabled_modules") or {}).get("deep_probe_enabled", True)
        forensics = build_comp_forensics(model, dry_run=dry_run, deep_probe_enabled=bool(enabled))

    entities = model.get("entities") or []
    names = [entity["name"] for entity in entities]
    short_names = _short_names(names)
    rows = model.get("matrix_rows") or []
    theme = DUEL if len(names) == 2 else COHORT
    # html_text remains accepted for existing callers; both formats use the benchmark model.
    pages, graphics = _figure_plan(theme, rows, names)
    png_map = _rasterize_svgs_to_png_bytes(graphics)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(SLIDE_WIDTH), Inches(SLIDE_HEIGHT)
    _cover(prs, theme, names, model.get("primary_name") or (payload.get("subject") or {}).get("enterprise"), source, png_map.get("cover"))
    _summary_page(prs, theme, names, short_names, rows)
    _chart_pages(prs, theme, pages, png_map, short_names)
    _insight_page(prs, theme, payload)
    _market_pages(prs, theme, forensics, short_names)
    _risk_pages(prs, theme, forensics, short_names)
    _official_metrics_pages(prs, theme, payload.get("metrics") or [], names[0] if names else "")
    _appendix(prs, theme, entities, short_names, rows, model.get("radar"))
    _scope_pages(prs, theme, source)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return output_path
