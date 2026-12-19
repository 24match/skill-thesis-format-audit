# 报告契约

报告采用“明细驱动汇总”：问题明细是唯一统计事实来源，总数、比例、维度统计、结构统计和高频类别都由明细计算。

## 面向用户的报告顺序

1. **检测依据与覆盖范围**：文献类型、输入类型、目标规范、规则版本、已检/部分检测/未检测项及限制。
2. **总体检测结果**：格式错误数，严重/重要/普通错误数，优化提醒数，总字符数，每万字符差错率，以及问题类别数。
3. **检测结果综述**：用一段话说明问题集中维度、系统性程度和建议修改顺序，不做学术质量评价。
4. **错误等级清单**：按严重、重要、普通、优化提醒分组，显示类别、位置与所属维度。
5. **检测维度错误明细**：六个维度分别显示检查覆盖、错误数、提醒数、状态和主要问题；未检测与无错误必须视觉区分。
6. **结构与字数规范**：结构完整性、结构顺序、标题层级和有明确来源的字数上下限。
7. **高频错误统计**：最多 10 类；百分比分母为格式错误数，不含优化提醒。
8. **结构错误分析**：按封面、摘要、目录、章节、参考文献等结构统计严重度分布和主要问题。
9. **逐项问题明细**：定位、证据、实际情况、期望值、规则来源、建议、置信度和证据类型。
10. **检测说明**：统计口径、抽取限制、人工复核项、标准状态和任何汇总校验警告。

## 机器可读 JSON

HTML 生成器接受以下结构。没有证据的字段使用 `null`、空数组或省略，不能猜测补全。

```json
{
  "schema_version": "thesis-format-audit/1",
  "generated_at": "YYYY-MM-DDTHH:MM:SS+08:00",
  "document": {
    "title": null,
    "file_name": null,
    "document_type": "学位论文|课程论文|期刊稿件|其他",
    "input_format": "docx|pdf|scan|text|other",
    "language": "zh-CN",
    "total_characters": null,
    "character_count_method": null
  },
  "basis": [
    {
      "name": "学校论文模板或标准名称",
      "version": null,
      "scope": null,
      "priority": 1,
      "verified_on": "YYYY-MM-DD",
      "source": null
    }
  ],
  "coverage": {
    "evidence_level": "source|rendered|text|scan|mixed",
    "fully_checked": [],
    "partially_checked": [],
    "not_checked": [],
    "manual_review": [],
    "limitations": []
  },
  "overview": "总体问题分布与修改顺序。",
  "repair_order": [],
  "findings": [
    {
      "id": "TFA-0001",
      "severity": "严重错误|重要错误|普通错误|优化提醒",
      "dimension": "页面布局与版式规范",
      "category": "段前间距不符合要求",
      "section": "正文",
      "location": {
        "page": 12,
        "paragraph": 3,
        "object": null,
        "excerpt": "用于定位的最短摘录"
      },
      "observed": "段前 12 磅",
      "expected": "段前 0 磅",
      "rule_id": "LAYOUT-SPACING-02",
      "rule_source": "某校模板第 4.2 节",
      "suggestion": "将该段段前间距改为 0 磅。",
      "confidence": "高|中|低",
      "evidence_type": "source_property|rendered_page|extracted_text|ocr|inference",
      "counted": true
    }
  ],
  "structure": {
    "completeness": {
      "required": [],
      "detected": [],
      "missing": [],
      "optional_absent": []
    },
    "order": {
      "expected": [],
      "actual": [],
      "status": "通过|错误|未检测"
    },
    "length_checks": [
      {
        "section": "中文摘要",
        "minimum": 300,
        "maximum": 500,
        "actual": 630,
        "unit": "字符",
        "status": "超限",
        "source": "规则来源"
      }
    ]
  },
  "notes": []
}
```

### 明细不变量

- `severity` 只能使用四个中文等级。
- 严重、重要、普通错误的 `counted` 应为 `true`；优化提醒应为 `false`。确有特殊排除时必须在 `notes` 解释。
- `id` 在单份报告内唯一，建议按文档顺序使用 `TFA-0001` 起的连续编号。
- `dimension` 使用六个标准维度名称之一，避免同义词造成重复统计。
- 一个问题跨多个维度时选择主要维度，其余关系写在说明中，不重复计数。
- 总体汇总字段不是必需的；如外部系统附加了汇总，渲染器仍以 `findings` 重算。

## 总体统计

从 `findings` 派生：

- 格式错误数：`counted=true` 且等级为严重、重要、普通的项目数；
- 优化提醒数：等级为优化提醒的项目数；
- 不同问题类别数：格式错误项中 `(dimension, category)` 的去重数；
- 高频类别比例：该类别格式错误项数 ÷ 格式错误数；
- 维度与结构统计：按 `dimension` 和 `section` 分组；
- 每万字符差错率：格式错误数 × 10000 ÷ `document.total_characters`，保留两位小数。

总字符数为空、非正数或口径不可靠时显示“未计算”，不得用 0 代替。

## 文字综述模板

综述只总结已经检测的内容，可采用以下逻辑，不要求逐字套用：

> 本文共发现 {格式错误数} 项格式错误、{优化提醒数} 项优化提醒。问题主要集中在 {前若干维度/类别}。建议先处理 {严重或系统性问题}，再统一 {版式/引用/图表等}，最后复核 {局部普通错误和提醒}。未检测范围包括 {覆盖缺口}。

不要写“已完全符合所有规范”，除非全部适用规则确实有完整证据并逐项通过。
