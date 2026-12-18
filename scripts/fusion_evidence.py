"""Compare patent structure and match terminal buyers without overstating rivalry."""

from __future__ import annotations


def _count(value):
    text = str(value).replace(",", "").strip()
    return int(text) if text.isdecimal() else None


def _patents(benchmark, entities):
    primary = benchmark.get("primary_name")
    metrics = {}
    for entity in entities:
        total = _count(entity.get("patent_total"))
        grants = _count(entity.get("invention_lic"))
        if total and grants is not None and grants <= total:
            metrics[entity["name"]] = total, grants
    if primary not in metrics or len(metrics) < 2:
        return "部分对标企业缺少可比的专利总量或发明授权统计，补齐同口径数据后再比较技术布局。"
    total, grants = metrics.pop(primary)
    # Prefer a peer where the total and grant counts order the two firms differently.
    different = [name for name, (pt, pg) in metrics.items() if (total - pt) * (grants - pg) < 0]
    peer = max(different or metrics, key=lambda name: metrics[name][1])
    peer_total, peer_grants = metrics[peer]
    return (
        f"{primary}披露专利 {total:,} 件、发明授权 {grants:,} 件，"
        f"{peer}分别为 {peer_total:,} 件和 {peer_grants:,} 件。"
        "结合目标品类逐项核对有效权属、同族专利及关键权利要求，再判断技术差异。"
    )


def _buyers(forensics, names):
    overlap = forensics.get("bidding_overlap") or {}
    funnel = {row.get("entity"): row for row in overlap.get("bid_funnel") or []}
    buyers = overlap.get("overlapping_buyers") or []
    counts = [_count(funnel.get(name, {}).get("sample_count")) for name in names]
    terminal = [_count(funnel.get(name, {}).get("unique_terminal_buyers")) for name in names]
    if len(names) < 2 or not all(counts) or not all(terminal):
        return "部分对标企业缺少可识别的终端采购方样本，补齐同品类、同期标讯后再核对客户交集。"
    combined = "、".join(f"{name} {n:,} 条" for name, n in zip(names, counts))
    overlapping = _count(overlap.get("overlapping_count"))
    if overlapping and buyers:
        focus = buyers[0].get("buyer")
        example = f"（如{focus}）" if focus else ""
        return (
            f"终端采购方样本识别出 {overlapping:,} 家重合客户{example}。"
            "优先按采购品类、项目编号和标段批次回看，确认哪些记录可以用于同标竞争分析。"
        )
    if overlapping == 0:
        return f"本次标讯样本（{combined}）未见重合终端采购方。扩展同品类、同期样本后再验证客户交集。"
    return "本次标讯缺少可复核的采购方交集统计，先按项目编号、品类和标段批次重建对照。"


def fusion_findings(data: dict) -> list[str]:
    if data.get("report_type") != "competitive_analysis_direct":
        return []
    if (data.get("data_source") or {}).get("dry_run"):
        return []
    if (data.get("subject") or {}).get("resolved") is not True:
        return ["先核验对标主体的工商身份及曾用名，再匹配专利申请人和终端采购方。"]

    core = data.get("core_analysis") or {}
    benchmark = core.get("competitor_benchmark") or {}
    peers = benchmark.get("entities") or []
    entities = [row for row in peers if row.get("name") and row.get("resolved") is True]
    if len(entities) != len(peers):
        return ["部分对标企业尚待工商主体核验，先确认权利人及采购标讯主体，再做跨企业对比。"]
    names = list(dict.fromkeys(row["name"] for row in entities))
    return [_patents(benchmark, entities), _buyers(core.get("comp_forensics") or {}, names)]


def repair_fusion_caliber(data: dict) -> None:
    """Use procurement organization matches as leads for project-level checking."""
    if data.get("report_type") != "competitive_analysis_direct":
        return
    core = data.get("core_analysis") or {}
    forensics = core.get("comp_forensics") or {}
    overlap = forensics.get("bidding_overlap") or {}
    if overlap:
        entity_names = [
            row["name"] for row in (core.get("competitor_benchmark") or {}).get("entities") or []
            if row.get("name")
        ]
        funnel = {row.get("entity"): row for row in overlap.get("bid_funnel") or []}
        missing = [
            name for name in entity_names
            if not _count(funnel.get(name, {}).get("unique_terminal_buyers"))
        ]
        overlap["missing_terminal_buyer_samples"] = missing
        buyers = overlap.get("overlapping_buyers") or []
        if buyers:
            overlap["sample_overlap_label"] = f"样本内发现 {len(buyers)} 家重合采购方"
            if missing:
                overlap["sample_overlap_label"] += "，部分主体样本待补"
        elif missing or len(entity_names) < 2:
            overlap["sample_overlap_label"] = "部分主体的终端采购方样本待补"
        else:
            overlap["sample_overlap_label"] = "本次样本未见重合采购方"
    for finding in forensics.get("synthesized_conclusions") or []:
        old_layer = finding.get("layer")
        if old_layer not in {"重合终端甲方争夺分析", "招采客群错位与独占阵地"}:
            continue
        old_summary = finding.get("summary_line")
        buyers = overlap.get("overlapping_buyers") or []
        if buyers:
            example = "、".join(row["buyer"] for row in buyers[:3] if row.get("buyer"))
            headline = f"本次标讯样本识别 {len(buyers)} 家重合终端采购方"
            if example:
                headline += f"（包括{example}）"
        else:
            headline = "本次标讯样本内的采购方交集待按同品类、同期复核"
        action = "按采购品类、项目编号和标段批次核对两方是否参与同一标段"
        evidence = "采购方交集来自已纳入样本，按终端采购方归并"
        summary = f"{headline}。{action}。"
        finding.update(
            layer="终端采购方样本交集", headline=headline, action=action,
            evidence=evidence, summary_line=summary, confidence="标讯样本",
        )
        data["executive_summary"] = [summary if s == old_summary else s for s in data.get("executive_summary") or []]
        for insight in data.get("insights") or []:
            feature = insight.get("feature") or ""
            if old_layer in feature:
                insight.update(
                    feature=feature.replace(old_layer, finding["layer"]), evidence=evidence, interpretation=summary,
                )
