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
    nav_rows = [
        ["7维核心指标横向对标", "工商 / 经营成长 / 专利 / 商标 / 资质 / 标讯 / 舆情及结构性质量比率对比表", "", "", ""],
        ["雷达维度与差距取证", "样本池相对刻度 + 客观多维差距矩阵与结构性质量比率对比", "", "", ""],
        ["竞品攻防Battlecard", "逐家定量差异事实、风险与核查重点" + (" + 关联方/同买家交锋穿透" if deep_on else ""), "", "", ""],
        ["数据源与覆盖缺口", f"7 域数据覆盖与首步核查：{hygiene_text or '已完成主体去重与指标校验'}", "", "", ""],
    ]
    if deep_on:
        fk = forensics.get("summary_kpis") or {}
        nav_rows.append([
            "深度关联与交锋穿透",
            f"穿透 {fk.get('probed_entities', 0)} 家主体，检出隐蔽股权/高管关联 {fk.get('hidden_links_count', 0)} 组、招投标同买家交锋 {fk.get('bidding_clashes_count', 0)} 处",
            "", "", "",
        ])
    _write_rows(ws1, cur1 + 2, nav_rows)

    # ------------------------------------------------------------------
    # Sheet 2: 7维核心指标横向对标
    # ------------------------------------------------------------------
    ws2 = wb.create_sheet("7维核心指标横向对标")
    ws2.views.sheetView[0].showGridLines = True
    headers2 = ["维度分类", "核验指标", "单位/口径"] + entity_names
    if mode == "multi_benchmark":
        headers2.extend(["样本池均值", "样本池最大值"])
    widths2 = {1: 14, 2: 22, 3: 14}
    for i in range(4, len(headers2) + 1):
        widths2[i] = 22
    _set_col_widths(ws2, widths2)

    ws2["A1"] = "7 维公开事实指标横向对标明细（缺失值保持 '-'，绝不补 0）"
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
        ws3.cell(row=cur3, column=1, value="结构性质量比率与扩张节奏对比（标“约”为推算比率）").font = BOLD_FONT
        _set_col_widths(ws3, {1: 28, 2: 12, 3: 16, 4: 16, 5: 18, 6: 14, 7: 12, 8: 14})
        _style_header(ws3, cur3 + 1, ["企业名称", "角色", "发明专利占比", "有效商标率", "近一年获证活跃度", "近一年获证数", "融资轮次", "招投标总量"], fill=SUB_FILL)
        _write_rows(
            ws3, cur3 + 2,
            [[e["entity"], e["role"], e.get("inv_quality_ratio", "-"), e.get("tm_valid_ratio", "-"), e.get("cert_active_ratio", "-"), e["cert_recent_year"], e["financing_count"], e["bidding_total"]] for e in exp_rows],
            right_cols={3, 4, 5, 6, 7, 8},
        )

    # ------------------------------------------------------------------
    # Sheet 4: 竞品攻防Battlecard (+ Opt-In Hidden Equity/Exec Links & Bidding Clashes)
    # ------------------------------------------------------------------
    ws4 = wb.create_sheet("竞品攻防Battlecard")
    ws4.views.sheetView[0].showGridLines = True
    _set_col_widths(ws4, {1: 28, 2: 18, 3: 32, 4: 32, 5: 34, 6: 30})
    ws4["A1"] = "逐家竞品定量差异与攻防切入要点" + ("（含关联方与招采交锋穿透）" if deep_on else "")
    ws4["A1"].font = TITLE_FONT
    ws4.merge_cells("A1:F1")

    _style_header(ws4, 3, ["对标竞品名称", "口径来源/覆盖", "较主企数值较高维度事实", "主企数值较高维度事实", "舆情风险与数据缺口", "业务核查关注点"])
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
        cur4 = _write_rows(ws4, 4, [["单企业基线模式", "-", "暂无对标竞品 Battlecard", "-", "-", "补充 1-4 家对标竞品名单后可自动生成"]])

    # Opt-in deep probe sub-tables — STRICTLY omitted when deep_on=False
    if deep_on:
        cur4 += 1
        hlinks = list(forensics.get("hidden_links") or [])
        clashes = list(forensics.get("bidding_clashes") or [])
        probed_n = int(forensics.get("probed_entities") or 0)
        ws4.cell(row=cur4, column=1, value=f"表面竞品实为关联方排查（已穿透 {probed_n} 家主体股权/高管图谱）").font = BOLD_FONT
        _style_header(ws4, cur4 + 1, ["主体配对", "隐蔽关联类型", "警戒等级", "交叉核验证据", "", ""], fill=SUB_FILL)
        if hlinks:
            cur4 = _write_rows(ws4, cur4 + 2, [[x["pair"], x["link_type"], x["severity"], x["evidence"], "", ""] for x in hlinks])
        else:
            msg_hl = f"已穿透 {probed_n} 家对比主体，暂未检出共同实控人、交叉持股或高管交叉任职线索。" if probed_n >= 2 else "需至少 2 家对比主体方可执行跨主体关联穿透。"
            cur4 = _write_rows(ws4, cur4 + 2, [["核验结果", "-", "暂无关联命中", msg_hl, "", ""]])

        cur4 += 1
        ws4.cell(row=cur4, column=1, value="招投标同买家正面交锋明细（招投标专项穿透）").font = BOLD_FONT
        _style_header(ws4, cur4 + 1, ["共同采购买家", "交锋主体数", "参标/中标交锋分布", "合计记录数", "代表招标项目样本", ""], fill=SUB_FILL)
        if clashes:
            _write_rows(ws4, cur4 + 2, [[c["buyer"], c["competitor_count"], c["participants"], c["total_bids"], c["sample_projects"], ""] for c in clashes], right_cols={2, 4})
        else:
            msg_cl = f"已核验 {probed_n} 家主体招投标记录，当前页暂未检出同买家直接正面交锋记录。" if probed_n >= 2 else "需至少 2 家对比主体方可执行同买家交锋比对。"
            _write_rows(ws4, cur4 + 2, [["核验结果", 0, "-", 0, msg_cl, ""]])

    # ------------------------------------------------------------------
    # Sheet 5: 数据源与覆盖缺口
    # ------------------------------------------------------------------
    ws5 = wb.create_sheet("数据源与覆盖缺口")
    ws5.views.sheetView[0].showGridLines = True
    _set_col_widths(ws5, {1: 28, 2: 24, 3: 44})
    ws5["A1"] = "7 域数据覆盖、产品口径与合规边界"
    ws5["A1"].font = TITLE_FONT
    ws5.merge_cells("A1:C1")

    _style_header(ws5, 3, ["数据产品", "所属服务/口径", "备注"])
    p_rows = [[str(p.get("name") or "-"), "7 大业务域公开数据", "已纳入多维分析口径"] for p in (data_source.get("products") or [])]
    if hygiene_text:
        p_rows.append(["首步数据核查", "自动预处理审计", hygiene_text])
    if data_source.get("tool_errors"):
        p_rows.append(["接口调用缺口", "工具失败列表", "、".join(str(x) for x in data_source["tool_errors"])])
    p_rows.append(["防误导底线", "客观事实约束", "单企基线绝不产出排名或领先声明；负面舆情不可与正面抵消；缺失字段标“-”"])
    _write_rows(ws5, 4, p_rows)

    wb.save(output_path)
    return output_path
