#!/usr/bin/env python3
"""把 thesis-format-audit/1 JSON 渲染为零依赖、可离线浏览的 HTML 报告。"""

from __future__ import annotations

import argparse
import html
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "thesis-format-audit/1"
SEVERITIES = ("严重错误", "重要错误", "普通错误", "优化提醒")
ERROR_SEVERITIES = set(SEVERITIES[:3])
DIMENSIONS = (
    "论文结构与标题规范",
    "论文内容要素规范",
    "图表与公式规范",
    "参考文献著录与引用规范",
    "页面布局与版式规范",
    "书写符号与计量单位规范",
)
SEVERITY_CLASS = {
    "严重错误": "critical",
    "重要错误": "important",
    "普通错误": "normal",
    "优化提醒": "tip",
}
SEVERITY_WEIGHT = {name: index for index, name in enumerate(SEVERITIES)}


def e(value: Any) -> str:
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def list_value(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def dict_value(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def display_item(value: Any) -> str:
    if isinstance(value, dict):
        label = value.get("name") or value.get("item") or value.get("dimension")
        note = value.get("note") or value.get("reason") or value.get("scope")
        if label and note:
            return f"{label}（{note}）"
        return str(label or note or json.dumps(value, ensure_ascii=False))
    return str(value)


def validate(data: Any) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(data, dict):
        return ["JSON 顶层必须是对象。"], warnings

    if data.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version 必须是 {SCHEMA_VERSION}。")

    findings = data.get("findings")
    if not isinstance(findings, list):
        errors.append("findings 必须是数组。")
        return errors, warnings

    seen_ids: set[str] = set()
    for index, finding in enumerate(findings, start=1):
        prefix = f"findings[{index - 1}]"
        if not isinstance(finding, dict):
            errors.append(f"{prefix} 必须是对象。")
            continue
        finding_id = finding.get("id")
        if not finding_id:
            errors.append(f"{prefix}.id 不能为空。")
        elif str(finding_id) in seen_ids:
            errors.append(f"发现重复 id：{finding_id}。")
        else:
            seen_ids.add(str(finding_id))

        severity = finding.get("severity")
        if severity not in SEVERITIES:
            errors.append(f"{prefix}.severity 不是允许的四个等级之一。")
        dimension = finding.get("dimension")
        if dimension not in DIMENSIONS:
            errors.append(f"{prefix}.dimension 不是六个标准维度之一。")
        if not finding.get("category"):
            errors.append(f"{prefix}.category 不能为空。")

        counted = finding.get("counted")
        if counted is not None and not isinstance(counted, bool):
            errors.append(f"{prefix}.counted 必须是布尔值。")
        if severity == "优化提醒" and counted is True:
            warnings.append(f"{finding_id} 是优化提醒但 counted=true；不会计入格式错误数。")
        if severity in ERROR_SEVERITIES and counted is False:
            warnings.append(f"{finding_id} 是格式错误但 counted=false；本次汇总将排除该项。")

    document = dict_value(data.get("document"))
    total_characters = document.get("total_characters")
    if total_characters is not None:
        if not isinstance(total_characters, int) or isinstance(total_characters, bool):
            errors.append("document.total_characters 必须是整数或 null。")
        elif total_characters <= 0:
            warnings.append("总字符数不是正数；每万字符差错率不会计算。")

    return errors, warnings


def is_counted_error(finding: dict[str, Any]) -> bool:
    return (
        finding.get("severity") in ERROR_SEVERITIES
        and finding.get("counted", True) is not False
    )


def location_text(finding: dict[str, Any]) -> str:
    location = dict_value(finding.get("location"))
    parts: list[str] = []
    if finding.get("section"):
        parts.append(str(finding["section"]))
    if location.get("page") not in (None, ""):
        parts.append(f"第 {location['page']} 页")
    if location.get("paragraph") not in (None, ""):
        parts.append(f"第 {location['paragraph']} 段")
    if location.get("object"):
        parts.append(str(location["object"]))
    if location.get("excerpt"):
        parts.append(f"“{location['excerpt']}”")
    return " · ".join(parts) if parts else "未提供定位"


def coverage_names(coverage: dict[str, Any], key: str) -> list[str]:
    return [display_item(item) for item in list_value(coverage.get(key))]


def derive(data: dict[str, Any]) -> dict[str, Any]:
    findings = [item for item in data.get("findings", []) if isinstance(item, dict)]
    counted_errors = [item for item in findings if is_counted_error(item)]
    reminders = [item for item in findings if item.get("severity") == "优化提醒"]
    severity_counts = Counter(item.get("severity") for item in findings)
    category_counts = Counter(
        (str(item.get("dimension", "")), str(item.get("category", "")))
        for item in counted_errors
    )
    dimension_findings: dict[str, list[dict[str, Any]]] = defaultdict(list)
    section_findings: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in findings:
        dimension_findings[str(item.get("dimension", "未分类"))].append(item)
        section_findings[str(item.get("section") or "未定位结构")].append(item)

    document = dict_value(data.get("document"))
    total_characters = document.get("total_characters")
    rate = None
    if isinstance(total_characters, int) and not isinstance(total_characters, bool) and total_characters > 0:
        rate = len(counted_errors) * 10000 / total_characters

    category_severity: dict[tuple[str, str], int] = {}
    for item in counted_errors:
        key = (str(item.get("dimension", "")), str(item.get("category", "")))
        weight = SEVERITY_WEIGHT.get(str(item.get("severity")), 99)
        category_severity[key] = min(category_severity.get(key, 99), weight)
    high_frequency = sorted(
        category_counts.items(),
        key=lambda pair: (-pair[1], category_severity.get(pair[0], 99), pair[0][1]),
    )[:10]

    return {
        "findings": findings,
        "counted_errors": counted_errors,
        "reminders": reminders,
        "severity_counts": severity_counts,
        "category_counts": category_counts,
        "dimension_findings": dimension_findings,
        "section_findings": section_findings,
        "total_characters": total_characters,
        "rate": rate,
        "high_frequency": high_frequency,
    }


def default_overview(data: dict[str, Any], stats: dict[str, Any]) -> str:
    error_count = len(stats["counted_errors"])
    reminder_count = len(stats["reminders"])
    dimension_counts = Counter(
        item.get("dimension") for item in stats["counted_errors"]
    )
    main_dimensions = "、".join(
        str(name) for name, _ in dimension_counts.most_common(2) if name
    )
    if error_count == 0:
        message = f"当前检测范围内未发现计入统计的格式错误，共有 {reminder_count} 项优化提醒。"
    else:
        message = f"本文共发现 {error_count} 项格式错误、{reminder_count} 项优化提醒。"
        if main_dimensions:
            message += f"问题主要集中在{main_dimensions}。"
        message += "建议按严重错误、重要错误、普通错误、优化提醒的顺序处理。"
    not_checked = coverage_names(dict_value(data.get("coverage")), "not_checked")
    if not_checked:
        message += f"未检测范围包括：{'、'.join(not_checked)}。"
    return message


def render_basis(data: dict[str, Any]) -> str:
    document = dict_value(data.get("document"))
    coverage = dict_value(data.get("coverage"))
    basis = list_value(data.get("basis"))
    basis_rows = []
    for item in basis:
        if not isinstance(item, dict):
            continue
        source = item.get("source")
        source_html = e(source)
        if isinstance(source, str) and source.startswith(("https://", "http://")):
            source_html = f'<a href="{e(source)}" target="_blank" rel="noreferrer">官方或提供来源</a>'
        basis_rows.append(
            "<tr>"
            f"<td>{e(item.get('name') or '未命名依据')}</td>"
            f"<td>{e(item.get('version') or '未注明')}</td>"
            f"<td>{e(item.get('scope') or '未注明')}</td>"
            f"<td>{e(item.get('priority') or '—')}</td>"
            f"<td>{e(item.get('verified_on') or '未核验')}</td>"
            f"<td>{source_html or '—'}</td>"
            "</tr>"
        )
    if not basis_rows:
        basis_rows.append('<tr><td colspan="6" class="muted">未提供检测依据；报告应按一致性检查解读。</td></tr>')

    coverage_groups = (
        ("已完整检测", coverage_names(coverage, "fully_checked"), "ok"),
        ("部分检测", coverage_names(coverage, "partially_checked"), "partial"),
        ("未检测", coverage_names(coverage, "not_checked"), "unchecked"),
        ("人工复核", coverage_names(coverage, "manual_review"), "review"),
    )
    coverage_html = []
    for label, items, css_class in coverage_groups:
        item_html = "".join(f"<li>{e(item)}</li>" for item in items) or "<li>无记录</li>"
        coverage_html.append(
            f'<div class="coverage-card {css_class}"><strong>{e(label)}</strong><ul>{item_html}</ul></div>'
        )

    metadata = [
        ("文献类型", document.get("document_type") or "未注明"),
        ("输入格式", document.get("input_format") or "未注明"),
        ("证据等级", coverage.get("evidence_level") or "未注明"),
        ("语言", document.get("language") or "未注明"),
    ]
    chips = "".join(f'<span class="meta-chip"><b>{e(k)}</b>{e(v)}</span>' for k, v in metadata)
    return f"""
    <section id="basis">
      <h2>检测依据与覆盖范围</h2>
      <div class="meta-row">{chips}</div>
      <div class="coverage-grid">{''.join(coverage_html)}</div>
      <div class="table-wrap"><table>
        <thead><tr><th>依据</th><th>版本</th><th>范围</th><th>优先级</th><th>核验日期</th><th>来源</th></tr></thead>
        <tbody>{''.join(basis_rows)}</tbody>
      </table></div>
    </section>"""


def render_overall(data: dict[str, Any], stats: dict[str, Any]) -> str:
    error_count = len(stats["counted_errors"])
    category_count = len(stats["category_counts"])
    cards = [
        ("格式错误", error_count, "error-total"),
        ("严重错误", stats["severity_counts"].get("严重错误", 0), "critical"),
        ("重要错误", stats["severity_counts"].get("重要错误", 0), "important"),
        ("普通错误", stats["severity_counts"].get("普通错误", 0), "normal"),
        ("优化提醒", stats["severity_counts"].get("优化提醒", 0), "tip"),
        ("问题类别", category_count, "category"),
    ]
    cards_html = "".join(
        f'<div class="stat-card {css_class}"><span>{e(label)}</span><strong>{value}</strong><small>项</small></div>'
        for label, value, css_class in cards
    )
    total_characters = stats["total_characters"]
    total_display = f"{total_characters:,}" if isinstance(total_characters, int) and total_characters > 0 else "未统计"
    rate_display = f"{stats['rate']:.2f} 项/万字符" if stats["rate"] is not None else "未计算"
    document = dict_value(data.get("document"))
    method = document.get("character_count_method") or "未注明统计方法"
    return f"""
    <section id="overall">
      <h2>总体检测结果</h2>
      <div class="stats-grid">{cards_html}</div>
      <div class="formula-row">
        <span><b>总字符数：</b>{e(total_display)}</span>
        <span><b>每万字符差错率：</b>{e(rate_display)}</span>
        <span><b>字符口径：</b>{e(method)}</span>
      </div>
      <p class="formula-note">格式错误数 = 严重错误 + 重要错误 + 普通错误；优化提醒不计入。每万字符差错率 = 格式错误数 × 10000 ÷ 总字符数。</p>
    </section>"""


def render_overview(data: dict[str, Any], stats: dict[str, Any]) -> str:
    overview = data.get("overview") or default_overview(data, stats)
    repair_order = list_value(data.get("repair_order"))
    order_html = ""
    if repair_order:
        order_html = '<ol class="repair-order">' + "".join(
            f"<li>{e(display_item(item))}</li>" for item in repair_order
        ) + "</ol>"
    return f"""
    <section id="overview">
      <h2>检测结果综述</h2>
      <div class="overview-box"><p>{e(overview)}</p>{order_html}</div>
    </section>"""


def render_levels(stats: dict[str, Any]) -> str:
    groups = []
    for severity in SEVERITIES:
        findings = [item for item in stats["findings"] if item.get("severity") == severity]
        rows = []
        for item in findings:
            rows.append(
                '<div class="level-row">'
                f'<span class="badge {SEVERITY_CLASS[severity]}">{e(severity)}</span>'
                f'<div><strong>{e(item.get("category"))}</strong><small>{e(location_text(item))}</small></div>'
                f'<span class="dimension-label">{e(item.get("dimension"))}</span>'
                '</div>'
            )
        if not rows:
            rows.append('<div class="empty">本等级无问题项</div>')
        groups.append(
            f'<details class="level-group" {"open" if severity in ("严重错误", "重要错误") else ""}>'
            f'<summary><span class="badge {SEVERITY_CLASS[severity]}">{e(severity)}</span>'
            f'<b>{len(findings)} 项</b></summary>{"".join(rows)}</details>'
        )
    return f'<section id="levels"><h2>错误等级清单</h2>{"".join(groups)}</section>'


def render_dimensions(data: dict[str, Any], stats: dict[str, Any]) -> str:
    coverage = dict_value(data.get("coverage"))
    fully = set(coverage_names(coverage, "fully_checked"))
    partial = set(coverage_names(coverage, "partially_checked"))
    unchecked = set(coverage_names(coverage, "not_checked"))
    cards = []
    for dimension in DIMENSIONS:
        findings = stats["dimension_findings"].get(dimension, [])
        errors = [item for item in findings if is_counted_error(item)]
        reminders = [item for item in findings if item.get("severity") == "优化提醒"]
        if dimension in unchecked:
            status, status_class = "未检测", "unchecked"
        elif errors:
            status, status_class = f"{len(errors)} 项错误", "has-errors"
        elif reminders:
            status, status_class = f"仅 {len(reminders)} 项提醒", "has-tips"
        elif dimension in fully:
            status, status_class = "当前范围无错误", "clean"
        elif dimension in partial:
            status, status_class = "部分检测，无已知错误", "partial"
        else:
            status, status_class = "未提供覆盖记录", "unknown"
        categories = Counter(str(item.get("category")) for item in findings)
        main = "、".join(name for name, _ in categories.most_common(3)) or "无问题明细"
        cards.append(
            f'<div class="dimension-card {status_class}">'
            f'<div class="dimension-head"><strong>{e(dimension)}</strong><span>{e(status)}</span></div>'
            f'<div class="severity-line">严重 {sum(i.get("severity") == "严重错误" for i in findings)} · '
            f'重要 {sum(i.get("severity") == "重要错误" for i in findings)} · '
            f'普通 {sum(i.get("severity") == "普通错误" for i in findings)} · '
            f'提醒 {len(reminders)}</div>'
            f'<p><b>主要问题：</b>{e(main)}</p></div>'
        )
    return f'<section id="dimensions"><h2>检测维度错误明细</h2><div class="dimension-grid">{"".join(cards)}</div></section>'


def render_structure(data: dict[str, Any]) -> str:
    structure = dict_value(data.get("structure"))
    completeness = dict_value(structure.get("completeness"))
    order = dict_value(structure.get("order"))
    required = [display_item(x) for x in list_value(completeness.get("required"))]
    detected = [display_item(x) for x in list_value(completeness.get("detected"))]
    missing = [display_item(x) for x in list_value(completeness.get("missing"))]
    optional_absent = [display_item(x) for x in list_value(completeness.get("optional_absent"))]

    completeness_rows = []
    for name in required:
        status = "已识别" if name in detected else ("缺失" if name in missing else "未确认")
        css_class = "ok-text" if status == "已识别" else ("error-text" if status == "缺失" else "muted")
        completeness_rows.append(f'<tr><td>{e(name)}</td><td class="{css_class}">{e(status)}</td></tr>')
    if not completeness_rows:
        completeness_rows.append('<tr><td colspan="2" class="muted">未提供结构完整性结果</td></tr>')

    length_rows = []
    for item in list_value(structure.get("length_checks")):
        if not isinstance(item, dict):
            continue
        bounds = "—"
        if item.get("minimum") is not None or item.get("maximum") is not None:
            bounds = f"{item.get('minimum', '不限')}—{item.get('maximum', '不限')} {item.get('unit', '')}".strip()
        actual = f"{item.get('actual', '未统计')} {item.get('unit', '')}".strip()
        length_rows.append(
            f"<tr><td>{e(item.get('section') or '未命名结构')}</td><td>{e(bounds)}</td>"
            f"<td>{e(actual)}</td><td>{e(item.get('status') or '未检测')}</td><td>{e(item.get('source') or '未注明')}</td></tr>"
        )
    if not length_rows:
        length_rows.append('<tr><td colspan="5" class="muted">没有带明确来源的字数检测项</td></tr>')

    expected = " → ".join(display_item(x) for x in list_value(order.get("expected"))) or "未提供"
    actual = " → ".join(display_item(x) for x in list_value(order.get("actual"))) or "未提供"
    optional_note = f'<p class="muted">可选且未出现：{e("、".join(optional_absent))}</p>' if optional_absent else ""
    return f"""
    <section id="structure">
      <h2>结构与字数规范</h2>
      <div class="structure-grid">
        <div><h3>结构完整性</h3><div class="table-wrap"><table><thead><tr><th>必备结构</th><th>当前状态</th></tr></thead><tbody>{''.join(completeness_rows)}</tbody></table></div>{optional_note}</div>
        <div><h3>结构顺序</h3><div class="order-box"><b>模板顺序</b><p>{e(expected)}</p><b>当前顺序</b><p>{e(actual)}</p><span class="status-pill">{e(order.get('status') or '未检测')}</span></div></div>
      </div>
      <h3>结构字数</h3>
      <div class="table-wrap"><table><thead><tr><th>结构</th><th>要求</th><th>当前</th><th>结果</th><th>来源</th></tr></thead><tbody>{''.join(length_rows)}</tbody></table></div>
    </section>"""


def render_frequency(stats: dict[str, Any]) -> str:
    total = len(stats["counted_errors"])
    rows = []
    max_count = max((count for _, count in stats["high_frequency"]), default=1)
    for index, ((dimension, category), count) in enumerate(stats["high_frequency"], start=1):
        percentage = count / total * 100 if total else 0
        bar_width = count / max_count * 100 if max_count else 0
        rows.append(
            f'<div class="frequency-row"><span class="rank">{index}</span>'
            f'<div class="frequency-name"><b>{e(category)}</b><small>{e(dimension)}</small></div>'
            f'<div class="bar-track"><span style="width:{bar_width:.2f}%"></span></div>'
            f'<span class="frequency-value">{count} 项 · {percentage:.2f}%</span></div>'
        )
    if not rows:
        rows.append('<div class="empty">没有计入统计的格式错误</div>')
    return f'<section id="frequency"><h2>高频错误统计</h2><p class="section-note">最多展示 10 类；百分比分母为格式错误数，不含优化提醒。</p>{"".join(rows)}</section>'


def render_section_analysis(stats: dict[str, Any]) -> str:
    cards = []
    sorted_sections = sorted(
        stats["section_findings"].items(),
        key=lambda pair: (-sum(is_counted_error(item) for item in pair[1]), pair[0]),
    )
    for section, findings in sorted_sections:
        errors = [item for item in findings if is_counted_error(item)]
        reminders = [item for item in findings if item.get("severity") == "优化提醒"]
        categories = Counter(str(item.get("category")) for item in findings)
        main = "、".join(name for name, _ in categories.most_common(3)) or "无"
        total_for_bar = max(len(findings), 1)
        segments = []
        for severity in SEVERITIES:
            count = sum(item.get("severity") == severity for item in findings)
            if count:
                segments.append(
                    f'<span class="segment {SEVERITY_CLASS[severity]}" style="width:{count / total_for_bar * 100:.2f}%"></span>'
                )
        cards.append(
            f'<div class="section-card"><div class="section-head"><strong>{e(section)}</strong><span>{len(errors)} 项错误</span></div>'
            f'<div class="stacked-bar">{"".join(segments)}</div>'
            f'<p>严重 {sum(i.get("severity") == "严重错误" for i in findings)} · '
            f'重要 {sum(i.get("severity") == "重要错误" for i in findings)} · '
            f'普通 {sum(i.get("severity") == "普通错误" for i in findings)} · 提醒 {len(reminders)}</p>'
            f'<p><b>主要问题：</b>{e(main)}</p></div>'
        )
    if not cards:
        cards.append('<div class="empty">没有可按论文结构聚合的问题</div>')
    return f'<section id="sections"><h2>结构错误分析</h2><div class="section-grid">{"".join(cards)}</div></section>'


def render_findings(stats: dict[str, Any]) -> str:
    items = []
    for finding in stats["findings"]:
        severity = str(finding.get("severity"))
        css_class = SEVERITY_CLASS.get(severity, "unknown")
        location = location_text(finding)
        rule_bits = [finding.get("rule_id"), finding.get("rule_source")]
        rule_text = " · ".join(str(bit) for bit in rule_bits if bit) or "未注明规则来源"
        items.append(
            f'<details class="finding-card {css_class}">'
            f'<summary><span class="finding-id">{e(finding.get("id"))}</span>'
            f'<span class="badge {css_class}">{e(severity)}</span>'
            f'<strong>{e(finding.get("category"))}</strong><span class="finding-location">{e(location)}</span></summary>'
            '<div class="finding-body">'
            f'<div><b>所属维度</b><p>{e(finding.get("dimension"))}</p></div>'
            f'<div><b>实际情况</b><p>{e(finding.get("observed") or "未说明")}</p></div>'
            f'<div><b>期望要求</b><p>{e(finding.get("expected") or "未说明")}</p></div>'
            f'<div><b>规则依据</b><p>{e(rule_text)}</p></div>'
            f'<div class="wide"><b>修改建议</b><p>{e(finding.get("suggestion") or "请人工复核")}</p></div>'
            f'<div><b>置信度</b><p>{e(finding.get("confidence") or "未标注")}</p></div>'
            f'<div><b>证据类型</b><p>{e(finding.get("evidence_type") or "未标注")}</p></div>'
            '</div></details>'
        )
    if not items:
        items.append('<div class="empty">没有问题明细。请结合覆盖范围判断，不能据此推断全文完全合规。</div>')
    return f'<section id="details"><h2>逐项问题明细</h2>{"".join(items)}</section>'


def render_notes(data: dict[str, Any], warnings: list[str]) -> str:
    coverage = dict_value(data.get("coverage"))
    notes = [display_item(x) for x in list_value(data.get("notes"))]
    notes.extend(display_item(x) for x in list_value(coverage.get("limitations")))
    notes.extend(warnings)
    fixed = [
        "本报告用于论文格式复核，不评价研究质量、事实正确性、查重或 AIGC 风险。",
        "格式错误按问题实例计数；优化提醒不计入格式错误数和高频错误百分比。",
        "“未检测”表示证据或工具不足，不等于“通过”。",
    ]
    all_notes = fixed + notes
    items = "".join(f"<li>{e(item)}</li>" for item in all_notes)
    return f'<section id="notes"><h2>检测说明</h2><ul class="notes-list">{items}</ul></section>'


def render(data: dict[str, Any], warnings: list[str]) -> str:
    stats = derive(data)
    document = dict_value(data.get("document"))
    title = document.get("title") or document.get("file_name") or "论文格式检测报告"
    generated_at = data.get("generated_at") or "未注明"
    body = "".join(
        (
            render_basis(data),
            render_overall(data, stats),
            render_overview(data, stats),
            render_levels(stats),
            render_dimensions(data, stats),
            render_structure(data),
            render_frequency(stats),
            render_section_analysis(stats),
            render_findings(stats),
            render_notes(data, warnings),
        )
    )
    nav_items = (
        ("overall", "总体结果"),
        ("overview", "结果综述"),
        ("levels", "等级清单"),
        ("dimensions", "维度明细"),
        ("structure", "结构字数"),
        ("frequency", "高频统计"),
        ("sections", "结构分析"),
        ("details", "问题明细"),
        ("notes", "检测说明"),
    )
    nav = "".join(f'<a href="#{target}">{e(label)}</a>' for target, label in nav_items)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{e(title)}｜论文格式检测报告</title>
  <style>
    :root {{--teal:#16a085;--teal-soft:#e9f8f5;--ink:#172033;--muted:#667085;--line:#dde3ec;--panel:#fff;--bg:#f5f7fa;--critical:#ef476f;--important:#ed8b3b;--normal:#7857e8;--tip:#3b82f6;}}
    * {{box-sizing:border-box}} html {{scroll-behavior:smooth}} body {{margin:0;background:var(--bg);color:var(--ink);font:14px/1.7 "Microsoft YaHei","PingFang SC",system-ui,sans-serif}}
    a {{color:#087c6b;text-decoration:none}} a:hover {{text-decoration:underline}} .page {{max-width:1180px;margin:0 auto;padding:28px 20px 80px}}
    header {{background:linear-gradient(135deg,#ffffff 0%,#eefaf8 100%);border:1px solid var(--line);border-radius:16px;padding:28px 32px;box-shadow:0 8px 28px rgba(27,44,74,.06)}}
    header h1 {{margin:0 0 6px;font-size:28px}} header p {{margin:2px 0;color:var(--muted)}}
    nav {{position:sticky;top:0;z-index:5;display:flex;gap:10px;overflow:auto;padding:12px 4px;margin:12px 0;background:rgba(245,247,250,.92);backdrop-filter:blur(8px)}} nav a {{white-space:nowrap;padding:7px 12px;border-radius:999px;background:#fff;border:1px solid var(--line);color:#344054}}
    section {{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:24px;margin:16px 0;box-shadow:0 5px 18px rgba(27,44,74,.04)}}
    h2 {{font-size:20px;margin:0 0 18px;padding-left:12px;border-left:4px solid var(--teal)}} h3 {{font-size:16px;margin:18px 0 10px}} .muted,.section-note {{color:var(--muted)}}
    .meta-row {{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px}} .meta-chip {{display:flex;gap:6px;padding:6px 10px;background:#f2f5f8;border-radius:8px}} .meta-chip b {{color:#475467}}
    .coverage-grid,.stats-grid,.dimension-grid,.section-grid,.structure-grid {{display:grid;gap:12px}} .coverage-grid {{grid-template-columns:repeat(4,1fr);margin-bottom:18px}} .coverage-card {{padding:14px;border-radius:10px;border:1px solid var(--line);background:#fafbfc}} .coverage-card ul {{margin:8px 0 0;padding-left:20px}} .coverage-card.ok {{border-color:#a7e5d8}} .coverage-card.partial {{border-color:#f0d89b}} .coverage-card.unchecked {{border-color:#cfd5df}} .coverage-card.review {{border-color:#c9c0f2}}
    .stats-grid {{grid-template-columns:repeat(6,1fr)}} .stat-card {{padding:16px;border:1px solid var(--line);border-top:4px solid #8994a7;border-radius:10px;text-align:center;background:#fff}} .stat-card span {{display:block;color:var(--muted)}} .stat-card strong {{font-size:30px;margin:2px 3px}} .stat-card small {{color:var(--muted)}} .stat-card.critical {{border-top-color:var(--critical)}} .stat-card.important {{border-top-color:var(--important)}} .stat-card.normal {{border-top-color:var(--normal)}} .stat-card.tip {{border-top-color:var(--tip)}} .stat-card.error-total {{border-top-color:#e53e3e}} .stat-card.category {{border-top-color:var(--teal)}}
    .formula-row {{display:flex;flex-wrap:wrap;gap:20px;margin-top:16px;padding:14px 16px;background:#f6f8fa;border-radius:10px}} .formula-note {{margin:10px 0 0;color:var(--muted);font-size:13px}}
    .overview-box {{padding:18px 20px;background:#f7fafc;border-left:4px solid var(--teal);border-radius:8px}} .overview-box p {{margin:0}} .repair-order {{margin:12px 0 0}}
    details {{border:1px solid var(--line);border-radius:10px;margin:10px 0;background:#fff}} summary {{cursor:pointer;list-style:none}} summary::-webkit-details-marker {{display:none}} .level-group summary {{display:flex;align-items:center;gap:10px;padding:13px 15px;background:#f8fafc}} .level-row {{display:grid;grid-template-columns:90px 1fr auto;gap:12px;align-items:center;padding:12px 15px;border-top:1px solid #edf0f4}} .level-row small {{display:block;color:var(--muted)}}
    .badge {{display:inline-block;padding:3px 9px;border-radius:5px;font-size:12px}} .badge.critical {{color:#c92e56;background:#ffe7ed}} .badge.important {{color:#c45c12;background:#fff0e4}} .badge.normal {{color:#5b3aca;background:#eeebff}} .badge.tip {{color:#2468c5;background:#e7f1ff}} .dimension-label {{color:#475467}}
    .dimension-grid {{grid-template-columns:repeat(2,1fr)}} .dimension-card {{border:1px solid var(--line);border-left:4px solid #9aa4b5;border-radius:10px;padding:16px}} .dimension-card.has-errors {{border-left-color:var(--important)}} .dimension-card.has-tips {{border-left-color:var(--tip)}} .dimension-card.clean {{border-left-color:var(--teal)}} .dimension-card.unchecked {{background:#f8f9fb}} .dimension-head,.section-head {{display:flex;justify-content:space-between;gap:12px}} .dimension-head span,.section-head span,.status-pill {{padding:3px 9px;border-radius:999px;background:#f0f3f7;font-size:12px}} .severity-line {{margin:12px 0 8px;color:var(--muted)}} .dimension-card p {{margin:0}}
    .table-wrap {{overflow:auto}} table {{width:100%;border-collapse:collapse}} th,td {{padding:10px 12px;border:1px solid var(--line);text-align:left;vertical-align:top}} th {{background:#f0f4f8;font-weight:600}} .structure-grid {{grid-template-columns:1fr 1fr}} .order-box {{position:relative;padding:14px;background:#f8fafc;border-radius:10px}} .order-box p {{margin:4px 0 14px}} .ok-text {{color:#07866e}} .error-text {{color:#d73757}}
    .frequency-row {{display:grid;grid-template-columns:32px minmax(170px,1.3fr) minmax(200px,3fr) 130px;gap:12px;align-items:center;padding:9px 0}} .rank {{width:24px;height:24px;display:grid;place-items:center;border:1px solid var(--line);border-radius:5px}} .frequency-name small {{display:block;color:var(--muted)}} .bar-track {{height:10px;background:#e9edf2;border-radius:999px;overflow:hidden}} .bar-track span {{display:block;height:100%;background:#8ba0bd;border-radius:999px}} .frequency-value {{text-align:right}}
    .section-grid {{grid-template-columns:repeat(2,1fr)}} .section-card {{padding:15px;border:1px solid var(--line);border-radius:10px}} .section-card p {{margin:8px 0 0}} .stacked-bar {{display:flex;height:9px;margin:12px 0;background:#e9edf2;border-radius:999px;overflow:hidden}} .segment.critical {{background:var(--critical)}} .segment.important {{background:var(--important)}} .segment.normal {{background:var(--normal)}} .segment.tip {{background:var(--tip)}}
    .finding-card {{border-left:4px solid #9aa4b5}} .finding-card.critical {{border-left-color:var(--critical)}} .finding-card.important {{border-left-color:var(--important)}} .finding-card.normal {{border-left-color:var(--normal)}} .finding-card.tip {{border-left-color:var(--tip)}} .finding-card summary {{display:grid;grid-template-columns:90px 90px minmax(180px,1fr) minmax(180px,1.5fr);gap:10px;align-items:center;padding:14px}} .finding-location {{color:var(--muted);text-align:right}} .finding-id {{font-family:ui-monospace,monospace;color:#475467}} .finding-body {{display:grid;grid-template-columns:repeat(2,1fr);gap:12px;padding:0 16px 16px}} .finding-body>div {{padding:10px 12px;background:#f8fafc;border-radius:8px}} .finding-body p {{margin:4px 0 0}} .finding-body .wide {{grid-column:1/-1}}
    .notes-list {{margin:0;padding-left:22px}} .empty {{padding:22px;text-align:center;color:var(--muted);background:#f8fafc;border-radius:8px}}
    footer {{text-align:center;color:var(--muted);padding:20px}}
    @media (max-width:900px) {{.coverage-grid,.stats-grid {{grid-template-columns:repeat(2,1fr)}} .dimension-grid,.section-grid,.structure-grid {{grid-template-columns:1fr}} .frequency-row {{grid-template-columns:28px 1fr 90px}} .bar-track {{grid-column:2/4}} .finding-card summary {{grid-template-columns:80px 80px 1fr}} .finding-location {{grid-column:1/-1;text-align:left}}}}
    @media (max-width:560px) {{.page {{padding:12px}} header,section {{padding:18px}} .stats-grid,.coverage-grid {{grid-template-columns:1fr 1fr}} .level-row {{grid-template-columns:80px 1fr}} .dimension-label {{grid-column:2}} .finding-body {{grid-template-columns:1fr}} .finding-body .wide {{grid-column:auto}}}}
    @media print {{body {{background:#fff}} nav {{display:none}} .page {{max-width:none;padding:0}} section,header {{box-shadow:none;break-inside:avoid}} details {{break-inside:avoid}} details>* {{display:block}}}}
  </style>
</head>
<body>
  <div class="page">
    <header>
      <h1>论文格式检测报告</h1>
      <p><b>{e(title)}</b></p>
      <p>报告生成时间：{e(generated_at)} · 数据契约：{SCHEMA_VERSION}</p>
    </header>
    <nav>{nav}</nav>
    {body}
    <footer>本报告仅用于格式复核，以目标学校、期刊或会议的正式要求为准。</footer>
  </div>
</body>
</html>
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="把 thesis-format-audit/1 JSON 渲染为 HTML 报告。")
    parser.add_argument("input", type=Path, help="输入 JSON 文件")
    parser.add_argument("-o", "--output", type=Path, help="输出 HTML 文件；默认与输入文件同名")
    parser.add_argument("--validate-only", action="store_true", help="只校验 JSON，不生成 HTML")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"错误：找不到输入文件 {args.input}", file=sys.stderr)
        return 2
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"错误：无法读取 JSON：{exc}", file=sys.stderr)
        return 2

    errors, warnings = validate(data)
    for warning in warnings:
        print(f"警告：{warning}", file=sys.stderr)
    if errors:
        for error in errors:
            print(f"错误：{error}", file=sys.stderr)
        return 2
    if args.validate_only:
        print(f"校验通过：{len(data.get('findings', []))} 条问题明细，{len(warnings)} 条警告。")
        return 0

    output = args.output or args.input.with_suffix(".html")
    try:
        output.write_text(render(data, warnings), encoding="utf-8")
    except OSError as exc:
        print(f"错误：无法写入 HTML：{exc}", file=sys.stderr)
        return 2
    print(f"已生成报告：{output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
