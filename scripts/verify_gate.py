#!/usr/bin/env python3
"""V3 Step 3 — Deliverable Quality Gate for `competitive-analysis-skill`.

Enforces the exact V3 uniform deliverable contract:
  - Required deliverables (1 each): HTML看板 (`.html`) + PPTX汇报 (`.pptx`) + `data.json`
  - Retired formats DO NOT EXIST: fails if ANY `*.xlsx`, `*.md`, `*.pdf`, `*.docx`, `report.html`, `report.md`
    exists or is registered in `data.json["deliverables"]`.
  - HTML看板: `#v2-data-insights` (evidence→conclusion, colored highlights, or insufficient-evidence notice), no redundant `exec-strip`,
    directly expanded `#v2-appendix` (`.v2-appendix-box`, NO `<details>`, ONLY `口径与边界` + `指标口径与专业术语注释`,
    ZERO `数据问题发现以及处理方式`), offline SVGs, valid JS (`node --check`), zero retired-format refs, zero leaks.
  - PPTX汇报: `slides >= 6`, `pptx_charts >= 2` (excluding cover), one-sentence `数据洞察`, ZERO stale references to retired Excel
    workbooks or `.md`/`.pdf`/`.docx`, zero leaks.
"""
from __future__ import annotations

import argparse
from html import unescape
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from typing import Any, Dict, List

from report_layout_flow import has_ordered_insight_copy

_VISIBLE_MCP_RE = re.compile(r"(?:\bMCP\b|[a-z]+(?:-[a-z]+)*-mcp-server)", re.I)

_VISIBLE_SKILL_META_RE = re.compile(
    r"(?:智能模式识别|当前自动启用|自动路由依据|识别依据：自动识别"
    r"|\b[a-z]+(?:-[a-z]+)+-skill\b|本\s*Skill|专项\s*Skill"
    r"|--max-pages|--deep-probe|--sweep-top|--competitors|--discover-peers|--auto-peers|china-geo\.json|无外链\s*CDN|回归审查工具"
    r"|出版级|旗舰级|驾驶舱|跨源核验|跨源穿透|抓手|心智|打法|按需模块直隐"
    r"|(?<![A-Za-z0-9-])L[1-4](?![A-Za-z0-9-]))",
    re.I,
)

_VISIBLE_TIER_LEAK_RE = re.compile(
    r"(?:(?:穿透|核验|核查|投资|股东|关联|风控|传导|取证)\s*[（(]L[1-4][)）]"
    r"|(?<![A-Za-z0-9/-])L[34](?![店层楼号铺室区座馆期门])(?=[\u4e00-\u9fff]{2}))"
)

_EMPTY_TBODY_RE = re.compile(r"<tbody\b[^>]*>\s*</tbody>", re.I | re.S)
_EMPTY_ATTN_HTML_RE = re.compile(r'<div\s+class="bv-attn-grid"[^>]*>\s*</div>', re.I | re.S)
_RETIRED_REF_RE = re.compile(
    r"(?:竞品多维横向对标矩阵\.xlsx|\b\.xlsx\b|\bExcel\b|IM\s*速报|攻防速报|文字速报|Markdown\s*速报|独立\s*PDF|\b\.md\b|\b\.pdf\b|\b\.docx\b)",
    re.I,
)

_RETIRED_SUFFIXES = (".xlsx", ".md", ".pdf", ".docx")
FORBIDDEN_LEGACY_FILES = ("report.html", "report.md")

FORBIDDEN_PHRASES = (
    "MCP 回数质检与清洗",
    "回数质检与清洗",
    "MCP回数质检与清洗",
    "不能据此推断总体",
    "明细含未完整采集的来源",
    "数据草稿（待AI语义审校）",
    "严禁将样本金额",
    "V2 旗舰",
    "旗舰出版级",
    "出版级",
    "作战驾驶舱",
    "按需模块直隐",
    "未选即直隐",
    "零空壳",
    "严禁甩锅",
    "草稿黄条",
    "宿主 AI",
    "跨源核验",
    "跨源穿透",
    "上游开放标记",
    "-公开数据源",
    "AI 潜在机会",
    "AI 机会排雷",
    "多因子智能研判",
    "客户心智占位",
    "商业落地抓手",
)


def _find_matches(rx: re.Pattern[str], text: str) -> List[str]:
    if not text:
        return []
    hits: List[str] = []
    for m in rx.finditer(text):
        s = max(0, m.start() - 10)
        e = min(len(text), m.end() + 12)
        frag = " ".join(text[s:e].split())
        if frag not in hits:
            hits.append(frag)
        if len(hits) >= 4:
            break
    return hits


def _find_visible_mcp_leaks(text: str) -> List[str]:
    if not text or "mcp" not in text.lower():
        return []
    return _find_matches(_VISIBLE_MCP_RE, text)


def _find_visible_skill_meta_leaks(text: str) -> List[str]:
    return _find_matches(_VISIBLE_SKILL_META_RE, text)


def _find_visible_tier_leaks(text: str) -> List[str]:
    return _find_matches(_VISIBLE_TIER_LEAK_RE, text)


def _strip_html_for_text(html_txt: str) -> str:
    cleaned = re.sub(r"<script\b[^>]*>.*?</script>", " ", html_txt, flags=re.S | re.I)
    cleaned = re.sub(r"<style\b[^>]*>.*?</style>", " ", cleaned, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", cleaned)


def _check_html_js_syntax(html_txt: str, errors: List[str], checks: Dict[str, Any]) -> None:
    node_bin = shutil.which("node")
    if not node_bin:
        checks["html_js_checked"] = False
        return
    scripts = re.findall(r"<script\b[^>]*>([\s\S]*?)</script>", html_txt, flags=re.I)
    checked = 0
    for idx, sc in enumerate(scripts):
        if not sc.strip():
            continue
        checked += 1
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write(sc)
            tpath = pathlib.Path(tf.name)
        try:
            proc = subprocess.run([node_bin, "--check", str(tpath)], capture_output=True, text=True, timeout=15)
            if proc.returncode != 0:
                errors.append(f"HTML 看板第 {idx + 1} 段内嵌脚本存在 JS 语法错误：{(proc.stderr or '').strip()[:160]}")
        finally:
            tpath.unlink(missing_ok=True)
    checks["html_js_checked"] = True
    checks["html_script_blocks"] = checked


def _check_cross_file_consistency(
    data: Dict[str, Any],
    *,
    html_text: str,
    pptx_text: str,
    errors: List[str],
    checks: Dict[str, Any],
) -> None:
    ds = data.get("data_source") or {}
    is_dry = bool(ds.get("dry_run"))
    if not is_dry:
        if html_text and "样例演练" in html_text:
            errors.append("HTML 看板残留演练占位文本（样例演练），与实采 data.json 不一致")
        if pptx_text and "样例演练" in pptx_text:
            errors.append("PPTX 汇报残留演练占位文本（样例演练），与实采 data.json 不一致")

    metrics = [m for m in (data.get("metrics") or []) if isinstance(m, dict)]
    checked = 0
    mismatches: List[str] = []
    if html_text and metrics:
        html_compact = html_text.replace(",", "")
        for m in metrics:
            lbl = str(m.get("label") or "").strip()
            val = str(m.get("value") or "").strip()
            if not lbl or not val or val in ("-", "0", "0 条", "0 家"):
                continue
            checked += 1
            val_compact = val.replace(",", "")
            if val not in html_text and val_compact not in html_compact:
                m_num = re.search(r"\d+(?:\.\d+)?", val_compact)
                if not (m_num and m_num.group(0) in html_compact):
                    mismatches.append(f"{lbl}={val}")
            if checked >= 3:
                break
    checks["cross_file_metrics_checked"] = checked
    if mismatches and checked > 0 and len(mismatches) == checked:
        errors.append(f"HTML 看板与 data.json 核心指标不一致（疑似未重新生成）：{'、'.join(mismatches)}")


def _verify_data_insights_html(raw_html: str, errors: List[str], checks: Dict[str, Any], data: dict) -> None:
    vis = re.sub(r"<(?:style|script)\b[^>]*>[\s\S]*?</(?:style|script)>", "", raw_html, flags=re.I)
    p_di = vis.find('id="v2-data-insights"')
    has_old_exec = bool(re.search(r'<(?:section|div)\b[^>]*class="[^"]*\bexec-strip\b[^"]*"', vis, flags=re.I))
    items = re.findall(
        r'<div\s+class="v2-ins-item\s+tone-[^"]*"[^>]*>[\s\S]*?(?=<div\s+class="v2-ins-item\s+tone-|</div>\s*</section>)',
        vis,
        flags=re.I,
    )
    checks["data_insights_html_count"] = len(items)
    checks["redundant_exec_strip_removed"] = not has_old_exec
    if p_di < 0:
        errors.append("HTML 看板缺少「数据洞察」板块（#v2-data-insights）")
    if has_old_exec:
        errors.append("HTML 看板仍保留重复的旧 exec-strip 核心研判摘要条（应由「数据洞察」直接替代）")
    if not items:
        from data_insights_engine import INSIGHTS_INSUFFICIENT_NOTICE
        if INSIGHTS_INSUFFICIENT_NOTICE not in vis:
            errors.append("HTML 看板「数据洞察」缺少条目或证据不足说明")
    bad_logic = 0
    from data_insights_engine import highlight_insight_sentence_html

    low_hl = 0
    for it_html in items:
        m_s = re.search(r'<p\s+class="v2-ins-sent"[^>]*>([\s\S]*?)</p>', it_html, flags=re.I)
        if not m_s:
            bad_logic += 1
            continue
        inner = m_s.group(1)
        plain = re.sub(r"<[^>]+>", "", inner).strip()
        highlighted = highlight_insight_sentence_html(unescape(plain))
        minimum_highlights = min(2, highlighted.count('class="hl-'))
        if inner.count('class="hl-') < minimum_highlights:
            low_hl += 1
        if not has_ordered_insight_copy(plain, data):
            bad_logic += 1
    if bad_logic:
        errors.append(f"HTML 看板「数据洞察」有 {bad_logic} 条未按事实、判断的顺序展示数据包中的内容")
    if low_hl:
        errors.append(f"HTML 看板「数据洞察」有 {low_hl} 条核心关键词色彩高亮不足")


def verify_directory(out_dir: pathlib.Path, *, require_ai_insights: bool = False) -> Dict[str, Any]:
    out_dir = out_dir.expanduser().resolve()
    errors: List[str] = []
    warnings: List[str] = []
    checks: Dict[str, Any] = {}

    for leg in FORBIDDEN_LEGACY_FILES:
        if (out_dir / leg).is_file():
            errors.append(f"存在已废除的历史模板文件：{leg}")

    retired_files = sorted(
        p.name for p in out_dir.iterdir()
        if p.is_file() and p.suffix.lower() in _RETIRED_SUFFIXES
    ) if out_dir.is_dir() else []
    checks["retired_files_found"] = retired_files
    checks["retired_files_purged"] = len(retired_files) == 0
    if retired_files:
        errors.append(f"存在 V3 已退役交付格式文件（本技能仅允许 HTML + PPTX + data.json）：{'、'.join(retired_files)}")

    data_json = out_dir / "data.json"
    html_files = sorted(p for p in out_dir.glob("*.html") if p.is_file() and p.name != "report.html")
    pptx_files = sorted(p for p in out_dir.glob("*.pptx") if p.is_file() and not p.name.startswith("~$"))

    files_found = {
        "data_json": str(data_json) if data_json.is_file() else None,
        "flagship_html": str(html_files[0]) if html_files else None,
        "pptx": str(pptx_files[0]) if pptx_files else None,
    }
    for req_k in ("data_json", "flagship_html", "pptx"):
        if not files_found[req_k]:
            errors.append(f"缺少 V3 必需交付物：{req_k}")
    for label, lst in (("HTML", html_files), ("PPTX", pptx_files)):
        if len(lst) > 1:
            errors.append(f"输出目录存在多个 {label} 文件（应仅保留 1 份）：{[p.name for p in lst]}")

    data: Dict[str, Any] = {}
    has_dual_risk = False
    if data_json.is_file():
        data = json.loads(data_json.read_text(encoding="utf-8"))
        ds = data.get("data_source") or {}
        checks["schema_version"] = data.get("schema_version") or "v3"
        checks["ai_insights_applied"] = bool(ds.get("ai_insights_applied"))
        rd = data.get("risk_dual_track") or {}
        has_dual_risk = bool(
            isinstance(rd, dict) and (rd.get("current_items") or rd.get("historical_items") or rd.get("by_entity") or rd.get("verdict"))
        )
        checks["dual_track_risk_present"] = has_dual_risk
        if require_ai_insights and not checks["ai_insights_applied"]:
            errors.append("未检测到深度研判注入（ai_insights_applied=false）")
        bad_delivs = [
            str(item.get("path") or item.get("kind"))
            for item in (data.get("deliverables") or [])
            if isinstance(item, dict)
            and pathlib.Path(str(item.get("path") or "")).suffix.lower() in _RETIRED_SUFFIXES
        ]
        if bad_delivs:
            errors.append(f"data.json 的 deliverables 字段仍登记已下线格式：{'、'.join(bad_delivs)}")

    vis_html = ""
    if html_files:
        txt = html_files[0].read_text(encoding="utf-8")
        checks["html_svg_count"] = txt.count("<svg")
        checks["html_highlight_count"] = txt.count('class="hl-')
        empty_tbodies = _EMPTY_TBODY_RE.findall(txt)
        checks["html_empty_tbody_count"] = len(empty_tbodies)
        if empty_tbodies:
            errors.append(f"HTML 看板存在 {len(empty_tbodies)} 处空表格壳（<tbody></tbody>）")
        empty_attn_hits = len(_EMPTY_ATTN_HTML_RE.findall(txt))
        if "bv-cal-attn" in txt and "bv-attn-item" not in txt:
            empty_attn_hits += 1
        checks["html_empty_attention_count"] = empty_attn_hits
        if empty_attn_hits > 0:
            errors.append(f"HTML 看板存在 {empty_attn_hits} 处空的「需要注意的点」板块")
        if checks["html_svg_count"] < 1:
            errors.append("HTML 看板未检测到离线内嵌静态 SVG 图表")
        if checks["html_highlight_count"] < 5:
            errors.append(f"HTML 看板结论性关键词语义高亮不足（{checks['html_highlight_count']}）")
        if '<details class="v2-appendix-details"' in txt:
            errors.append("HTML 看板底部附录仍使用折叠 <details>，应改为直接展开 #v2-appendix")
        if "数据问题发现以及处理方式" in txt:
            errors.append("HTML 看板残留已移出附录的「数据问题发现以及处理方式」")
        for marker, label in (
            ("v2-data-insights", "数据洞察板块"),
            ("bv-bento-caliber", "正式三段 Bento 口径组件"),
            ("v2-appendix-box", "默认直接展开的底部附录备注"),
            ('id="v2-appendix"', "底部附录锚点 #v2-appendix"),
            ("bv-gloss-item", "专业术语注释"),
            ("@media print", "原生 A4 打印排版样式"),
        ):
            if marker not in txt:
                errors.append(f"HTML 看板缺少 {label}（{marker}）")
        for req in ("口径与边界", "数据范围", "参考依据", "需要注意的点"):
            if req not in txt:
                errors.append(f"HTML 看板缺少正式口径项：{req}")
        if has_dual_risk and "风险时效分层" not in txt:
            errors.append("HTML 看板缺少双轨风险时效分层对照板块（风险时效分层）")
        for bad in FORBIDDEN_PHRASES:
            if bad in txt:
                errors.append(f"HTML 看板残留禁用旧文案：{bad}")
        vis_html = _strip_html_for_text(txt)
        retired_html_refs = _find_matches(_RETIRED_REF_RE, vis_html)
        if retired_html_refs:
            errors.append(f"HTML 看板可见正文残留已退役交付物引用：{'；'.join(retired_html_refs)}")
        mcp_leaks = _find_visible_mcp_leaks(vis_html)
        if mcp_leaks:
            errors.append(f"HTML 看板可见正文残留底层术语 MCP：{'；'.join(mcp_leaks)}")
        meta_leaks = _find_visible_skill_meta_leaks(vis_html)
        if meta_leaks:
            errors.append(f"HTML 看板可见正文残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
        tier_leaks = _find_visible_tier_leaks(vis_html)
        if tier_leaks:
            errors.append(f"HTML 看板可见正文残留内部层级标签：{'；'.join(tier_leaks)}")
        _verify_data_insights_html(txt, errors, checks, data=data)
        _check_html_js_syntax(txt, errors, checks)

    p_joined = ""
    if pptx_files:
        try:
            from pptx import Presentation
            from pptx.enum.shapes import MSO_SHAPE_TYPE
            prs = Presentation(str(pptx_files[0]))
            checks["pptx_slides"] = len(prs.slides)
            if checks["pptx_slides"] < 6:
                errors.append(f"PPTX 演示文稿页数不足（当前 {checks['pptx_slides']} 页，要求 ≥ 6 页）")
            with zipfile.ZipFile(pptx_files[0], "r") as zf:
                media_imgs = [
                    n for n in zf.namelist()
                    if "/media/" in n and n.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".emf", ".wmf"))
                ]
            checks["pptx_images"] = len(media_imgs)
            # Cover artwork is decorative. Count placed charts even if the file
            # deduplicates identical bars for two different metrics.
            checks["pptx_charts"] = sum(
                shape.shape_type == MSO_SHAPE_TYPE.PICTURE
                for i, slide in enumerate(prs.slides) if i > 0 for shape in slide.shapes
            )
            if checks["pptx_charts"] < 2:
                errors.append(f"PPTX 演示文稿正文图表图片不足（当前 {checks['pptx_charts']} 张，要求 ≥ 2 张）")
            p_parts: List[str] = []
            for sl in prs.slides:
                for sh in sl.shapes:
                    if sh.has_text_frame and sh.text_frame.text:
                        p_parts.append(sh.text_frame.text)
                    if sh.has_table:
                        for row in sh.table.rows:
                            for c in row.cells:
                                if c.text:
                                    p_parts.append(c.text)
            p_joined = "\n".join(p_parts)
            from data_insights_engine import INSIGHTS_INSUFFICIENT_NOTICE

            has_pptx_di = "数据洞察" in p_joined and (
                has_ordered_insight_copy(p_joined, data)
                or INSIGHTS_INSUFFICIENT_NOTICE in p_joined
            )
            checks["data_insights_pptx_ok"] = has_pptx_di
            if not has_pptx_di:
                errors.append("PPTX 演示文稿缺少「数据洞察」先事实后判断的页面")
            if "数据问题发现以及处理方式" in p_joined:
                errors.append("PPTX 演示文稿残留「数据问题发现以及处理方式」")
            retired_pptx_refs = _find_matches(_RETIRED_REF_RE, p_joined)
            if retired_pptx_refs:
                errors.append(f"PPTX 演示文稿残留已退役交付物引用：{'；'.join(retired_pptx_refs)}")
            mcp_leaks = _find_visible_mcp_leaks(p_joined)
            if mcp_leaks:
                errors.append(f"PPTX 演示文稿残留底层术语 MCP：{'；'.join(mcp_leaks)}")
            meta_leaks = _find_visible_skill_meta_leaks(p_joined)
            if meta_leaks:
                errors.append(f"PPTX 演示文稿残留内部/宣传术语：{'；'.join(meta_leaks)}")
            tier_leaks = _find_visible_tier_leaks(p_joined)
            if tier_leaks:
                errors.append(f"PPTX 演示文稿残留内部层级标签：{'；'.join(tier_leaks)}")
            for bad in FORBIDDEN_PHRASES:
                if bad in p_joined:
                    errors.append(f"PPTX 演示文稿残留禁用文案：{bad}")
        except Exception as exc:
            errors.append(f"PPTX 校验失败：{exc}")

    if data and (vis_html or p_joined):
        _check_cross_file_consistency(
            data,
            html_text=vis_html,
            pptx_text=p_joined,
            errors=errors,
            checks=checks,
        )

    # Universal V3 30-point Word (.docx) + HTML JS hard-gate (cover, font, insights, appendices, zero leaks)
    _vg_scripts_dir = str(pathlib.Path(__file__).resolve().parent)
    if _vg_scripts_dir not in sys.path:
        sys.path.insert(0, _vg_scripts_dir)
    from report_layout_flow import enforce_v3_directory_quality
    enforce_v3_directory_quality(out_dir, checks, errors, files_map=files_found)

    return {
        "ok": len(errors) == 0,
        "dir": str(out_dir),
        "files": files_found,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle_dir", nargs="?", help="V3 deliverable output directory (positional)")
    parser.add_argument("--dir", dest="opt_dir", help="V3 deliverable output directory (flag alias)")
    parser.add_argument("--require-ai-insights", action="store_true")
    args = parser.parse_args()
    target = args.opt_dir or args.bundle_dir
    if not target:
        parser.error("请提供交付物目录路径（位置参数 <bundle_dir> 或 --dir <bundle_dir>）")
    res = verify_directory(pathlib.Path(target), require_ai_insights=args.require_ai_insights)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
