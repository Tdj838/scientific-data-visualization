# 运行时结果契约（result.json）

每个正式案例返回一份结构化结果，放在 `/app/output/result.json`。必须逐字保留原 `output_contract` 的全部字段及 `case_id`；未覆盖字段在 `contract_answers` 中直接给值，仍缺字段列入 `contract_coverage.missing` 并说明，不得留空装作完成。

## 1. 解析 output_contract

`/input/case.json` 中 `output_contract` 可能是 dict、list 或 `{"fields": [...]}` 三种形状，脚本与人工检查都兼容（见 `check_result_contract.py`）。

## 2. 固定字段（可视化）

```json
{
  "case_id": "原 case_id",
  "status": "success | success_with_warnings | partial | failed | unable",
  "status_reason": "一句话说明",
  "chart": "bar|box|scatter|line|histogram|heatmap",
  "chart_reason": "为什么选这个图型",
  "figures": ["/app/output/figure_bar.pdf", "/app/output/figure_bar.png"],
  "caption": "自包含图注（含误差线定义、样本量、显著性方法、数据来源）",
  "field_dictionary": [{"name": "...", "dtype": "...", "role": "...", "n_missing": 0, "n_unique": 0}],
  "cleaning": [{"step": "...", "rule": "...", "rows_before": 0, "rows_after": 0, "rows_removed": 0}],
  "group_summary": [{"group": "...", "n": 0, "mean": 0, "sd": 0, "se": 0, "ci95": 0, "error_bar": "sd"}],
  "significance": {"method": "anova|kruskal", "p_value": 0, "pairs": [{"a": "...", "b": "...", "p_holm": 0, "significant": true}]},
  "artifacts": {"figures": [], "caption": "/app/output/caption.txt", "result": "/app/output/plot_result.json"},
  "sources": [{"claim": "图上数字/系列", "source": "data:column 或 figure 文件", "confidence": "computed|inferred|assumed"}],
  "uncertainty": ["缺失/异常/字体缺失/无法解释项"],
  "change_records": [{"anchor": "data:column", "before": "...", "after": "...", "reason": "...", "diagnosis": "..."}],
  "human_confirm": ["需人工确认项"],
  "contract_answers": {"任意未覆盖契约字段": "真实值"},
  "contract_coverage": {"present": [], "missing": [], "check": {}},
  "verification": [{"check": "误差线定义/显著性标记/单位/分辨率", "result": "pass|fail", "detail": "..."}],
  "run_meta": {"skill": "scientific-data-visualization", "python": "...", "matplotlib": "...",
               "command": "plot.py ...", "exit_code": 0, "export": {"format": "pdf,png", "width_mm": 89, "dpi": 300}}
}
```

## 3. status 语义

| status | 何时使用 |
|---|---|
| `success` | 图型/标注/导出全部符合任务与数据，契约字段齐备，核验通过 |
| `success_with_warnings` | 图可用，但存在非阻断警告（如个别离群点保留、CJK 字体缺失改用英文） |
| `partial` | 有可交付的图，但某些要求未完成或未验证；写明限制 |
| `failed` | 数据不可读或关键目标未达成 |
| `unable` | 输入缺失/工具缺失，无法开始 |

## 4. sources（视觉元素-数据映射）

- 每个关键视觉元素（误差线高度、系列值、色标范围、显著性标记）定位到 `data:column`、`data:table:column`、`figure_*.pdf/png` 或 `plot_result.json`。
- `confidence=computed`：由脚本从数据直接计算；`inferred`：合理推出；`assumed`：无来源，列入 `human_confirm`。

## 5. change_records（清洗/修改记录）

每条：`anchor`（数据列或文件位置）、`before`、`after`、`reason`、`diagnosis`；去重/缺失/异常处理各自记录规则与行数影响，不静默丢数据。

## 6. 交付物

- 图：`/app/output/figure_*.pdf`（矢量）+ `figure_*.png`（300 dpi）；
- 图注：`/app/output/caption.txt`；
- 溯源：`/app/output/result.json` + `/app/output/plot_result.json`（含字段字典、清洗、统计、导出参数）。
