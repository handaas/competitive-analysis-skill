#!/usr/bin/env python3
"""First-step MCP data hygiene for competitive-analysis-skill.

Deduplicates peer lists (preventing self-comparison and bracket/whitespace-variant
duplicates), cleans raw multi-MCP lists, validates comparable metrics without
fabricating missing values, and emits data_source.data_hygiene.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_SENTINELS = {"", "-", "—", "--", "null", "none", "n/a", "暂无", "无", "未知"}


def norm_entity_key(name: Any) -> str:
    if name in (None, ""):
        return ""
    s = str(name).strip().replace("（", "(").replace("）", ")").replace("　", " ")
    s = re.sub(r"\s+", "", s).strip()
    return "" if s.casefold() in _SENTINELS else s.casefold()


def clean_peer_list(
    primary_name: str,
    competitors: Sequence[str],
    *,
    max_peers: int = 4,
) -> Tuple[List[str], Dict[str, Any]]:
    """Deduplicate peer names, removing self-comparisons and bracket/whitespace variants."""
    prim_key = norm_entity_key(primary_name)
    seen: set[str] = set()
    clean_peers: List[str] = []
    self_removed = 0
    dup_removed = 0
    anomalies: List[Dict[str, str]] = []

    for raw in competitors:
        txt = " ".join(str(raw or "").split()).strip()
        key = norm_entity_key(txt)
        if not key:
            continue
        if prim_key and key == prim_key:
            self_removed += 1
            anomalies.append({"dataset": "竞品名单", "item": txt, "issue": "剔除与目标主企重复的自比条目"})
            continue
        if key in seen:
            dup_removed += 1
            anomalies.append({"dataset": "竞品名单", "item": txt, "issue": "剔除全半角/空白变体重复竞品"})
            continue
        seen.add(key)
        clean_peers.append(txt)

    return clean_peers[:max_peers], {
        "raw_peers": len([x for x in competitors if str(x or "").strip()]),
        "clean_peers": len(clean_peers[:max_peers]),
        "self_removed": self_removed,
        "peer_duplicates_removed": dup_removed,
        "anomalies": anomalies,
    }


def _dedup_dict_list(items: Any, key_fields: Sequence[str]) -> Tuple[List[Any], int]:
    if not isinstance(items, list):
        return [], 0
    seen: set[Tuple[str, ...]] = set()
    out: List[Any] = []
    removed = 0
    for item in items:
        if not isinstance(item, Mapping):
            out.append(item)
            continue
        sig = tuple(norm_entity_key(item.get(k)) for k in key_fields)
        if any(sig):
            if sig in seen:
                removed += 1
                continue
            seen.add(sig)
        out.append(dict(item))
    return out, removed


def clean_raw_domain_data(data: Mapping[str, Any]) -> Tuple[Dict[str, Any], Dict[str, int]]:
    """Deduplicate raw sub-lists inside a single entity's multi-MCP data bundle."""
    cleaned = dict(data)
    raw_rows = 0
    removed_rows = 0

    for domain, list_key, kfields in (
        ("bidding", "bidding_info", ("biddingId", "title", "publishDate")),
        ("bidding", "bids", ("biddingId", "title", "biddingPublishTime")),
        ("enterprise", "holders", ("name", "holderName", "股东名称")),
        ("enterprise", "investments", ("name", "entName", "被投资企业")),
        ("enterprise", "persons", ("name", "personName", "姓名", "position")),
        ("enterprise", "main_persons", ("name", "personName", "姓名", "position")),
        ("operation", "rankings", ("rankingName", "name", "year")),
        ("qualification", "enterpriseQualifications", ("qualificationType", "qualificationLevel", "publishYear", "agency")),
    ):
        sub = cleaned.get(domain)
        if isinstance(sub, Mapping) and isinstance(sub.get(list_key), list):
            arr = sub[list_key]
            raw_rows += len(arr)
            deduped, rem = _dedup_dict_list(arr, kfields)
            removed_rows += rem
            sub_copy = dict(sub)
            sub_copy[list_key] = deduped
            cleaned[domain] = sub_copy

    return cleaned, {"raw_rows": raw_rows, "removed_rows": removed_rows, "clean_rows": raw_rows - removed_rows}


def audit_benchmark_entities(
    entities: Sequence[Mapping[str, Any]],
    *,
    peer_audit: Optional[Mapping[str, Any]] = None,
    raw_list_stats: Optional[Mapping[str, int]] = None,
    agencies_filtered: int = 0,
) -> Dict[str, Any]:
    """Validate comparable metrics across benchmark entities without fabricating missing values."""
    anomalies: List[Dict[str, str]] = list((peer_audit or {}).get("anomalies") or [])
    metric_checks = 0

    for ent in entities:
        ename = str(ent.get("name") or "-")
        for mk, label in (
            ("patent_total", "专利总数"),
            ("invention_lic", "发明授权数"),
            ("tm_total", "商标总数"),
            ("tm_valid", "有效商标数"),
            ("tm_class_count", "45类商标覆盖数"),
            ("cert_total", "资质证书总数"),
            ("ent_qual_total", "权威资质认定数"),
            ("bidding_total", "招投标总量"),
            ("winbid_total", "累计中标统计"),
            ("rec_current_jobs", "在招岗位数"),
            ("news_total", "舆情总量"),
            ("news_negative", "负面舆情数"),
            ("financing_count", "融资次数"),
        ):
            val = ent.get(mk)
            if val is not None:
                metric_checks += 1
                if isinstance(val, (int, float)) and val < 0:
                    anomalies.append({"dataset": "指标校验", "item": f"{ename}:{label}", "issue": f"负值异常({val})"})

        pt, il = ent.get("patent_total"), ent.get("invention_lic")
        if isinstance(pt, (int, float)) and isinstance(il, (int, float)) and il > pt:
            anomalies.append({"dataset": "指标校验", "item": ename, "issue": f"发明授权({il})大于专利总数({pt})"})
        tt, tv = ent.get("tm_total"), ent.get("tm_valid")
        if isinstance(tt, (int, float)) and isinstance(tv, (int, float)) and tv > tt:
            anomalies.append({"dataset": "指标校验", "item": ename, "issue": f"有效商标({tv})大于商标总数({tt})"})
        nt, nn = ent.get("news_total"), ent.get("news_negative")
        if isinstance(nt, (int, float)) and isinstance(nn, (int, float)) and nn > nt:
            anomalies.append({"dataset": "指标校验", "item": ename, "issue": f"负面舆情({nn})大于舆情总量({nt})"})

    rl = raw_list_stats or {}
    pa = peer_audit or {}
    raw_records = int(rl.get("raw_rows") or 0) + int(pa.get("raw_peers") or 0) + len(entities)
    dedup_removed = int(rl.get("removed_rows") or 0) + int(pa.get("self_removed") or 0) + int(pa.get("peer_duplicates_removed") or 0)
    clean_records = max(0, raw_records - dedup_removed)

    findings_and_actions: List[Dict[str, str]] = []
    if dedup_removed > 0:
        findings_and_actions.append({
            "问题类型": "自比与重复明细去重",
            "发现情况": f"在原始 {raw_records} 条记录及竞品名单中检出 {dedup_removed} 条重复、自比或变体条目。",
            "处理方式": f"已按主体主键与公告/资质主键自动去重归并，保留 {clean_records} 条唯一有效记录进入对比矩阵。",
        })
    if agencies_filtered > 0:
        findings_and_actions.append({
            "问题类型": "招标代理机构剥离",
            "发现情况": f"在多页标讯采购方字段中检出 {agencies_filtered} 条次招标代理机构、项目管理公司或采购中心记录。",
            "处理方式": "已通过规范代理词典自动剥离，确保重合终端甲方统计仅反映真实医院/高校/企事业单位客户。",
        })
    if anomalies:
        sample_issues = "；".join(f"{a.get('item', '')}:{a.get('issue', '')}" for a in anomalies[:3])
        findings_and_actions.append({
            "问题类型": "名单与逻辑边界校准",
            "发现情况": f"共标注 {len(anomalies)} 处名单或指标校验异常（{sample_issues}）。",
            "处理方式": "已按同口径原则完成剔除或保留原始空值标记“-”，不进行人为补零或估算。",
        })
    if not findings_and_actions:
        findings_and_actions.append({
            "问题类型": "多维数据质量核查通过",
            "发现情况": f"已对 {len(entities)} 家对比主体的 {clean_records} 条有效记录与 {metric_checks} 项指标执行一致性、空值与去重校验。",
            "处理方式": "全部有效数据按统一口径直接进入多维对标矩阵、双轨风控分层与可视化看板。",
        })

    parts = [f"核查竞品主体 {len(entities)} 家及明细记录（原始 {raw_records} 条，清洗后有效 {clean_records} 条），校验可比指标 {metric_checks} 项（缺失原样标'-'不补0）"]
    if dedup_removed:
        parts.append(f"剔除自比/重名/明细重复 {dedup_removed} 条")
    if agencies_filtered:
        parts.append(f"剥离招标代理机构记录 {agencies_filtered} 条次")
    if anomalies:
        parts.append(f"标注逻辑/名单异常 {len(anomalies)} 处")

    return {
        "raw_records": raw_records,
        "dedup_removed": dedup_removed,
        "clean_records": clean_records,
        "self_removed": int(pa.get("self_removed") or 0),
        "peer_duplicates_removed": int(pa.get("peer_duplicates_removed") or 0),
        "agencies_filtered": int(agencies_filtered),
        "metric_checks": metric_checks,
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:12],
        "findings_and_actions": findings_and_actions,
        "summary_text": "；".join(parts) + "。",
    }
