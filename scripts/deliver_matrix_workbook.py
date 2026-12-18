#!/usr/bin/env python3
"""5-Sheet Competitor Benchmark Matrix Excel generator for competitive-analysis-skill."""
from __future__ import annotations

import pathlib
from typing import Any, Dict, List, Mapping

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from competitor_benchmark import build_competitor_benchmark_model, enrich_benchmark_structural_ratios
from comp_forensics import build_comp_forensics

NAVY_FILL = PatternFill("solid", fgColor="0B2545")
SUB_FILL = PatternFill("solid", fgColor="1E4E8C")
ZEBRA_FILL = PatternFill("solid", fgColor="F4F8FD")
ACCENT_FILL = PatternFill("solid", fgColor="E8F1FC")
NOTE_FILL = PatternFill("solid", fgColor="FFFBEB")

TITLE_FONT = Font(name="Microsoft YaHei", size=14, bold=True, color="0B2545")
HEADER_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Microsoft YaHei", size=10, color="1E293B")
BOLD_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="0B2545")
MUTED_FONT = Font(name="Microsoft YaHei", size=9, color="64748B")

THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


def _style_header(ws, row_idx: int, headers: List[str], fill: PatternFill = NAVY_FILL) -> None:
    ws.row_dimensions[row_idx].height = 26
    for col_idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=row_idx, column=col_idx, value=text)
        cell.font = HEADER_FONT
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER


def _write_rows(ws, start_row: int, rows: List[List[Any]], *, right_cols: set[int] | None = None) -> int:
    right_cols = right_cols or set()
    cur = start_row
    for r_i, values in enumerate(rows):
        max_lines = 1
        for c_i, val in enumerate(values, start=1):
            cell = ws.cell(row=cur, column=c_i, value=val)
            cell.font = BODY_FONT
            if r_i % 2 == 1:
                cell.fill = ZEBRA_FILL
            cell.border = THIN_BORDER
            if c_i in right_cols:
                if isinstance(val, (int, float)):
                    cell.number_format = "#,##0.00" if isinstance(val, float) else "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            max_lines = max(max_lines, min(5, max(1, (len(str(val or "")) // 26) + 1)))
        ws.row_dimensions[cur].height = max(20, max_lines * 16)
        cur += 1
    return cur


def _set_col_widths(ws, widths: Dict[int, float]) -> None:
    for col_idx, width in widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width


def build_benchmark_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    """Create the 5-Sheet Competitor Benchmark Excel Workbook."""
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
                "bidding_overlap": forensics.get("bidding_overlap", {}),
                "errors": forensics.get("probe_errors", []),
            },
            dry_run=dry_run,
            deep_probe_enabled=deep_on,
        )
    hygiene_text = str((data_source.get("data_hygiene") or {}).get("summary_text") or "")
    entities: List[Dict[str, Any]] = list(model.get("entities") or [])
    entity_names: List[str] = list(model.get("entity_names") or [])
    matrix_rows: List[Dict[str, Any]] = list(model.get("matrix_rows") or [])
    radar = model.get("radar") or {}
    battlecards: List[Dict[str, Any]] = list(model.get("battlecards") or [])
    auto_peers: List[Dict[str, Any]] = list(model.get("auto_peers_discovered") or [])
    mode = model.get("mode", "single_baseline")

    wb = Workbook()

    # ------------------------------------------------------------------
    # Sheet 1: 管理层总览与口径
    # ------------------------------------------------------------------
    ws1 = wb.active
    ws1.title = "管理层总览与口径"
    ws1.views.sheetView[0].showGridLines = True
    _set_col_widths(ws1, {1: 28, 2: 14, 3: 14, 4: 18, 5: 36})

    ws1["A1"] = f"{model.get('primary_name', '目标企业')} · 竞品多维横向对标矩阵"
    ws1["A1"].font = TITLE_FONT
    ws1.merge_cells("A1:E1")
    ws1.row_dimensions[1].height = 30

    ws1["A2"] = (
        f"生成时间：{data_source.get('generated_at', '-')} | "
        f"对标模式：{'1 vs N 横向对标' if mode == 'multi_benchmark' else '单企业基准画像（无排名）'} | "
        f"状态：{'样例演练' if data_source.get('dry_run') else '真实采集'}"
    )
    ws1["A2"].font = MUTED_FONT
    ws1.merge_cells("A2:E2")

    ws1["A3"] = f"口径说明：{model.get('methodology_note', '-')}"
    ws1["A3"].font = BODY_FONT
    ws1["A3"].fill = NOTE_FILL
    ws1["A3"].alignment = Alignment(wrap_text=True, vertical="center")
    ws1.merge_cells("A3:E3")
    ws1.row_dimensions[3].height = 38

    _style_header(ws1, 5, ["纳入分析主体", "角色定位", "工商确认", "维度覆盖率", "所属行业 / 统一信用代码"])
    ent_rows = [
        [
            e["name"],
            "研究主企" if e["role"] == "primary" else "对标竞品",
            "已确认" if e["resolved"] else "未确认/线索",
            f"{e['coverage_pct']}%",
            f"{e['industry']} / {e['credit_code']}",
        ]
        for e in entities
    ]
    cur1 = _write_rows(ws1, 6, ent_rows, right_cols={4})

    ws1.cell(row=cur1 + 1, column=1, value="交付架构与多维核验导航").font = BOLD_FONT
    fk = forensics.get("summary_kpis") or {}
    nav_rows = [
        ["多维核心指标横向对标", "工商 / 经营榜单 / 人才招聘 / 专利 / 45类商标 / 资质认定 / 标讯 / 司法风险 / 舆情对比表", "", "", ""],
        ["雷达维度与差距取证", "样本池相对刻度 + 客观多维差距矩阵 + 结构比率与招聘/资质动能对照", "", "", ""],
        ["风险时效分层对照", "逐家对比当前存续/近12个月新增风险 vs 12个月前历史已结风险，杜绝旧案遮蔽新风险", "", "", ""],
        ["终端采购方样本交集", f"识别重合终端甲方 {fk.get('overlapping_buyers_count', 0)} 家（已剔除招标代理 {fk.get('agencies_filtered_total', 0)} 条次）及单独命中的采购方", "", "", ""],
        ["竞争对手分析", "逐家定量差异事实、司法风险、招聘薪酬与核查重点" + (" + 股权与高管关联核查" if deep_on else ""), "", "", ""],
        ["数据源与覆盖缺口", f"9 域数据覆盖与首步核查：{hygiene_text or '已完成主体去重与指标校验'}", "", "", ""],
    ]
    if auto_peers:
        nav_rows.append([
            "同赛道竞品自动发现",
            "自动发现并纳入：" + "、".join(f"{p.get('enterprise')}({p.get('financing_series', '-')})" for p in auto_peers),
            "", "", "",
        ])
    _write_rows(ws1, cur1 + 2, nav_rows)

    # ------------------------------------------------------------------
    # Sheet 2: 多维核心指标横向对标
    # ------------------------------------------------------------------
    ws2 = wb.create_sheet("多维核心指标横向对标")
    ws2.views.sheetView[0].showGridLines = True
    headers2 = ["维度分类", "核验指标", "单位/口径"] + entity_names
    if mode == "multi_benchmark":
        headers2.extend(["样本池均值", "样本池最大值"])
    widths2 = {1: 14, 2: 24, 3: 18}
    for i in range(4, len(headers2) + 1):
        widths2[i] = 22
    _set_col_widths(ws2, widths2)

    ws2["A1"] = "9 维公开事实指标横向对标明细（缺失值保持 '-'，绝不补 0）"
    ws2["A1"].font = TITLE_FONT
    ws2.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers2))

    _style_header(ws2, 3, headers2)
    ws2.freeze_panes = "D4"

    first_ent_col = 4
    last_ent_col = 3 + len(entity_names)
    first_col_l = get_column_letter(first_ent_col)
    last_col_l = get_column_letter(last_ent_col)

    rows2: List[List[Any]] = []
    right2 = set(range(4, len(headers2) + 1))
    for r_idx, row in enumerate(matrix_rows, start=4):
        vals = [row["category"], row["metric"], row["unit"]]
        is_ratio = bool(row.get("is_ratio"))
        for ename in entity_names:
            num_val = row["values"].get(ename)
            disp_val = row["displays"].get(ename, "-")
            if is_ratio:
                vals.append(disp_val)
            else:
                vals.append(num_val if row.get("num_key") and isinstance(num_val, (int, float)) else disp_val)
        if mode == "multi_benchmark":
            if is_ratio:
                raw_map = row.get("raw_values") or row.get("values") or {}
                raw_nums = [float(raw_map[en]) for en in entity_names if isinstance(raw_map.get(en), (int, float))]
                if raw_nums:
                    avg_r = sum(raw_nums) / len(raw_nums)
                    max_r = max(raw_nums)
                    vals.append("0%" if avg_r == 0 else f"约 {avg_r:.1f}%")
                    vals.append("0%" if max_r == 0 else f"约 {max_r:.1f}%")
                else:
                    vals.extend(["-", "-"])
            elif row.get("num_key") and any(isinstance(row["values"].get(en), (int, float)) for en in entity_names):
                vals.append(f"=AVERAGE({first_col_l}{r_idx}:{last_col_l}{r_idx})")
                vals.append(f"=MAX({first_col_l}{r_idx}:{last_col_l}{r_idx})")
            else:
                vals.extend(["-", "-"])
        rows2.append(vals)
    _write_rows(ws2, 4, rows2, right_cols=right2)

    # ------------------------------------------------------------------
    # Sheet 3: 雷达维度相对指数
    # ------------------------------------------------------------------
    ws3 = wb.create_sheet("雷达维度相对指数")
    ws3.views.sheetView[0].showGridLines = True
    _set_col_widths(ws3, {i: 20 for i in range(1, max(4, len(entity_names) + 2))})
    ws3["A1"] = "多维相对刻度对比（仅样本池内部比较，不构成行业排名）"
    ws3["A1"].font = TITLE_FONT

    indicators = radar.get("indicators") or []
    series = radar.get("series") or []
    if mode == "multi_benchmark" and indicators and series:
        ws3.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(6, len(entity_names) + 1))
        _style_header(ws3, 3, ["能力维度（相对刻度 0-100）"] + [s["name"] for s in series])
        r_rows = []
        for idx, ind in enumerate(indicators):
            label = ind["name"]
            row_vals = [label]
            for s in series:
                sc = (s.get("raw_scores") or {}).get(label)
                row_vals.append(sc if sc is not None else "-")
            r_rows.append(row_vals)
        cur3 = _write_rows(ws3, 4, r_rows, right_cols=set(range(2, len(series) + 2)))
    else:
        ws3.merge_cells("A1:H1")
        _style_header(ws3, 3, ["口径状态", "说明", "", "", "", "", "", ""])
        cur3 = _write_rows(ws3, 4, [["单企业基线模式不生成横向刻度或评分", "补充对标竞品名单后可启用 1 vs N 横向对标。", "", "", "", "", "", ""]])

    # Objective Multi-Dimension Gap Matrix & Structural Quality Ratios
    gap_rows = list(forensics.get("gap_matrix") or [])
    if gap_rows:
        cur3 += 1
        ws3.cell(row=cur3, column=1, value="客观多维差距矩阵（含结构性质量比率，缺失保持 '-'，绝不补 0）").font = BOLD_FONT
        _style_header(ws3, cur3 + 1, ["分析维度", "指标", "研究主企", "对标样本均值", "样本极值主体", "客观定位说明"], fill=SUB_FILL)
        cur3 = _write_rows(
            ws3, cur3 + 2,
            [[g["dimension"], g["metric"], g["primary_val"], g["peer_avg"], g["peer_extreme"], g["position"]] for g in gap_rows],
            right_cols={3, 4},
        )
    exp_rows = list(forensics.get("expansion_cadence") or [])
    if exp_rows:
        cur3 += 1
        ws3.cell(row=cur3, column=1, value="研发含金量、45类商标防护、权威资质与人才招聘情况对照").font = BOLD_FONT
        _set_col_widths(ws3, {1: 28, 2: 12, 3: 15, 4: 15, 5: 16, 6: 16, 7: 12, 8: 16, 9: 26})
        _style_header(
            ws3, cur3 + 1,
            ["企业名称", "角色", "发明授权占比", "发明总占比", "45类商标覆盖", "权威资质(国家级)", "在招岗位", "招聘平均薪资", "代表权威资质"],
            fill=SUB_FILL,
        )
        _write_rows(
            ws3, cur3 + 2,
            [
                [
                    e["entity"], e["role"], e.get("inv_quality_ratio", "-"), e.get("inv_all_ratio", "-"),
                    e.get("tm_class_display", "-"),
                    f"{e.get('ent_qual_total', '-')}（国家级 {e.get('nat_qual_count', '-')}）",
                    e.get("rec_current_jobs", "-"), e.get("rec_avg_salary", "-"), e.get("qual_highlights", "-"),
                ]
                for e in exp_rows
            ],
            right_cols={3, 4, 7, 8},
        )

    # ------------------------------------------------------------------
    # Sheet 4: 风险时效分层对照（当前存续/近12月 vs 历史已结）
    # ------------------------------------------------------------------
    ws_risk = wb.create_sheet("风险时效分层对照")
    ws_risk.views.sheetView[0].showGridLines = True
    _set_col_widths(ws_risk, {1: 28, 2: 12, 3: 24, 4: 14, 5: 36, 6: 14, 7: 36, 8: 14})
    ws_risk["A1"] = "多主体风险时效分层对照（当前存续 / 近12个月新增 vs 历史已结）"
    ws_risk["A1"].font = TITLE_FONT
    ws_risk.merge_cells("A1:H1")

    rdm = list(forensics.get("risk_dual_matrix") or [])
    cutoff_lbl = str(rdm[0].get("cutoff_date") or "-") if rdm else "-"
    ws_risk["A2"] = f"统一时间窗口切分点：{cutoff_lbl} ｜ 近12个月新增及当前在列存续风险优先核验；12个月前/已移出历史记录独立剥离作背景参考；负面舆情单列不抵消。"
    ws_risk["A2"].font = MUTED_FONT
    ws_risk.merge_cells("A2:H2")

    _style_header(
        ws_risk, 4,
        ["对比主体", "角色", "风险评估", "近12月风险类数", "当前存续 / 近12个月新增风险明细", "历史风险类数", "12个月前 / 已移出历史记录", "负面舆情条数"],
    )
    if rdm:
        _write_rows(
            ws_risk, 5,
            [
                [
                    r.get("entity", "-"),
                    r.get("role", "-"),
                    str(r.get("verdict") or "-").split("（")[0],
                    r.get("current_count") if r.get("current_count") is not None else "-",
                    r.get("current_summary", "-"),
                    r.get("historical_count") if r.get("historical_count") is not None else "-",
                    r.get("historical_summary", "-"),
                    r.get("news_negative") if r.get("news_negative") is not None else "-",
                ]
                for r in rdm
            ],
            right_cols={4, 6, 8},
        )
    else:
        _write_rows(ws_risk, 5, [["-", "-", "未返回司法风险数据", "-", "-", "-", "-", "-"]])

    # ------------------------------------------------------------------
    # Sheet 5: 终端采购方样本交集
    # ------------------------------------------------------------------
    ws_ov = wb.create_sheet("终端采购方样本交集")
    ws_ov.views.sheetView[0].showGridLines = True
    _set_col_widths(ws_ov, {1: 30, 2: 16, 3: 24, 4: 14, 5: 14, 6: 34})
    ov = forensics.get("bidding_overlap") if isinstance(forensics.get("bidding_overlap"), Mapping) else {}
    overlaps = list(ov.get("overlapping_buyers") or forensics.get("bidding_clashes") or [])
    strongholds = list(ov.get("exclusive_strongholds") or [])
    funnel = list(ov.get("bid_funnel") or [])
    ag_filt = int(ov.get("agencies_filtered_total") or 0)
    ent_by_name = {e["name"]: e for e in entities}

    overlap_label = ov.get("sample_overlap_label") or "终端采购方交集待核"
    ws_ov["A1"] = f"终端采购方样本交集与各方单独命中（{overlap_label} · 已剔除招标代理 {ag_filt} 条次）"
    ws_ov["A1"].font = TITLE_FONT
    ws_ov.merge_cells("A1:F1")

    cur_ov = 3
    if funnel:
        ws_ov.cell(row=cur_ov, column=1, value="一、各主体招采体量、角色结构与终端客户覆盖漏斗").font = BOLD_FONT
        _style_header(ws_ov, cur_ov + 1, ["对比主体", "累计中标(全量)", "标讯总量 / 采样", "中标/候选/招标", "样本中标占比", "独立终端甲方 / 剔除代理"], fill=SUB_FILL)
        cur_ov = _write_rows(
            ws_ov, cur_ov + 2,
            [
                [
                    f.get("entity", "-"),
                    (ent_by_name.get(f.get("entity")) or {}).get("winbid_total") if (ent_by_name.get(f.get("entity")) or {}).get("winbid_total") is not None else "-",
                    f"{(ent_by_name.get(f.get('entity')) or {}).get('bidding_total') or '-'} / {f.get('sample_count', 0)}",
                    f"{f.get('vendor_wins', 0)} / {f.get('vendor_candidates', 0)} / {f.get('buyer_tenders', 0)}",
                    f.get("sample_win_rate_display", "-"),
                    f"{f.get('unique_terminal_buyers', 0)} 家 / 剔除代理 {f.get('agencies_filtered', 0)} 条次",
                ]
                for f in funnel
            ],
            right_cols={2},
        ) + 1

    ws_ov.cell(row=cur_ov, column=1, value=f"二、样本内重合终端采购方清单（{overlap_label}）").font = BOLD_FONT
    _style_header(ws_ov, cur_ov + 1, ["重合终端采购单位", "地区", "各方中标/参标对照", "合计频次", "最近日期", "代表中标标的"], fill=SUB_FILL)
    if overlaps:
        cur_ov = _write_rows(
            ws_ov, cur_ov + 2,
            [[c.get("buyer", "-"), c.get("region", "-"), c.get("participants", "-"), c.get("total_bids", 0), c.get("latest_date", "-"), c.get("subjects") or c.get("sample_projects") or "-"] for c in overlaps],
            right_cols={4},
        ) + 1
    else:
        cur_ov = _write_rows(ws_ov, cur_ov + 2, [["核查结果", "-", overlap_label, "-", "-", f"已剥离招标代理 {ag_filt} 条次"]]) + 1

    ws_ov.cell(row=cur_ov, column=1, value="三、各主体在样本内单独命中的终端采购方").font = BOLD_FONT
    _style_header(ws_ov, cur_ov + 1, ["所属主体", "单独命中的采购单位", "地区", "频次(中标数)", "最近日期", "代表标的"], fill=SUB_FILL)
    if strongholds:
        _write_rows(
            ws_ov, cur_ov + 2,
            [[s.get("entity", "-"), s.get("buyer", "-"), s.get("region", "-"), f"{s.get('bid_count', 0)}（中标 {s.get('win_count', 0)}）", s.get("latest_date", "-"), s.get("subjects", "-")] for s in strongholds],
        )
    else:
        _write_rows(ws_ov, cur_ov + 2, [["-", "当前采样未识别可归属终端采购单位的供应商侧中标记录", "-", "-", "-", "-"]])

    # ------------------------------------------------------------------
    # Sheet 6: 竞争对手分析 (+ Opt-In Hidden Equity/Exec Links)
    # ------------------------------------------------------------------
    ws4 = wb.create_sheet("竞争对手分析")
    ws4.views.sheetView[0].showGridLines = True
    _set_col_widths(ws4, {1: 28, 2: 18, 3: 32, 4: 32, 5: 36, 6: 32})
    ws4["A1"] = "各竞争对手的指标差异与核查事项" + ("（含隐蔽股权与高管关联排查）" if deep_on else "")
    ws4["A1"].font = TITLE_FONT
    ws4.merge_cells("A1:F1")

    _style_header(ws4, 3, ["对标竞品名称", "口径来源/覆盖", "较主企数值较高维度事实", "主企数值较高维度事实", "司法风险、负面舆情与资料缺项", "业务核查关注点"])
    if battlecards:
        cur4 = _write_rows(
            ws4,
            4,
            [
                [
                    b["enterprise"],
                    f"{b['source_tag']} / {b['coverage_pct']}%",
                    b["higher_count_facts"],
                    b["primary_higher_facts"],
                    b["risk_and_gaps"],
                    b["field_focus"],
                ]
                for b in battlecards
            ],
        )
    else:
        cur4 = _write_rows(ws4, 4, [["单企业基线模式", "-", "暂无对比企业资料", "-", "-", "补充 1-4 家对标竞品名单或自动发现同赛道竞品后生成"]])

    if deep_on:
        cur4 += 1
        hlinks = list(forensics.get("hidden_links") or [])
        probed_n = int(forensics.get("probed_entities") or 0)
        ws4.cell(row=cur4, column=1, value=f"表面竞品实为关联方排查（已核验 {probed_n} 家主体多层股权与主要人员）").font = BOLD_FONT
        _style_header(ws4, cur4 + 1, ["主体配对", "隐蔽关联类型", "警戒等级", "交叉核验证据", "", ""], fill=SUB_FILL)
        if hlinks:
            _write_rows(ws4, cur4 + 2, [[x["pair"], x["link_type"], x["severity"], x["evidence"], "", ""] for x in hlinks])
        else:
            msg_hl = f"已核验 {probed_n} 家对比主体，暂未检出共同实控人、交叉持股或高管交叉任职线索。" if probed_n >= 2 else "需至少 2 家对比主体方可执行跨主体关联排查。"
            _write_rows(ws4, cur4 + 2, [["核验结果", "-", "暂无关联命中", msg_hl, "", ""]])

    # ------------------------------------------------------------------
    # Sheet 7: 数据源与覆盖缺口
    # ------------------------------------------------------------------
    ws5 = wb.create_sheet("数据源与覆盖缺口")
    ws5.views.sheetView[0].showGridLines = True
    _set_col_widths(ws5, {1: 28, 2: 24, 3: 52})
    ws5["A1"] = "9 域数据覆盖、产品口径与合规边界"
    ws5["A1"].font = TITLE_FONT
    ws5.merge_cells("A1:C1")

    _style_header(ws5, 3, ["数据产品 / 核查项", "所属口径", "说明与备注"])
    p_rows = [[str(p.get("name") or "-"), "9 大业务域公开数据", "已纳入同口径多维分析"] for p in (data_source.get("products") or [])]
    if hygiene_text:
        p_rows.append(["数据问题发现以及处理方式", "自动预处理与去重审计", hygiene_text])
    if data_source.get("tool_errors"):
        p_rows.append(["接口调用缺口", "部分接口未返回", "、".join(str(x) for x in data_source["tool_errors"])])
    p_rows.append(["司法风险的统计范围", "当前存续 vs 历史已结", f"按统一时间切分点 {cutoff_lbl} 将近12个月新增/存续风险与历史陈案严格分轨呈现"])
    p_rows.append(["防误导底线", "客观事实约束", "雷达刻度仅限样本池内部；单企基线不产出排名；负面舆情单列核验；缺失字段标“-”"])
    _write_rows(ws5, 4, p_rows)

    wb.save(output_path)
    return output_path
