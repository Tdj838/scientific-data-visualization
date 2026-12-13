---
name: scientific-data-visualization
description: >-
  围绕“科研数据可视化”完成从原始表格/SQLite 到可投稿图件的全链路：读取数据口径并清洗
  （缺失/重复/异常值，记录规则与行数影响）、按数据类型与分析目的选择图型、决定视觉编码
  （位置/长度/颜色/形状/分面，色盲友好与灰度可辨）、补全坐标轴单位/图例/误差线定义/显著性标记/
  样本量与图注、按目标期刊或报告要求做发表级导出（矢量 PDF 字体嵌入 + 300 dpi PNG，栏宽与
  最小字号）。输出真实图件、绘图代码与图注，并保留 sources/change_records/uncertainty/verification。
  触发：数据可视化、绘图、科研图、图表、figure、plot、chart、箱线图、柱状图、散点图、误差线、
  显著性标记、色盲友好配色、发表级导出、300 dpi、矢量图、visualization、data visualization。
  不触发：无表格数据输入的纯写作/翻译/图像后期美化（去水印、调色、修图）。
---

# 科研数据可视化

把一份原始数据加一句「想表达什么」推进到**可投稿图件**：确认数据口径 → 校验统计假设 →
选择图型与编码 → 补标注与图注 → 发表级导出。判对的标准不是画了多少张图，而是图上每个视觉
元素是否与源数据一一对应、交付图能否不经二次修补直接进入投稿/报告、从数据到成图能否被他人
按记录重跑。先完整阅读本文件，正式案例再读 `references/chart-selection.md`、
`references/visual-encoding.md`、`references/annotation-caption.md`、`references/export-specs.md`
与 `references/checklist.md`。

## 目标与调度（先读，再动手）

1. **逐条读输入与输出契约。** 读 `/input/case.json`、`task.md`（通常 `/input/task.md`）、
   `environment/resources.yaml`（提供时）与数据文件/数据库。提取 `case_id`、`output_contract`、
   图要表达的问题、目标图型/编码/标注/导出要求。实际文件是唯一事实依据。
2. **尽早落盘。** 原输入只读；`/app/work` 建副本，产物放 `/app/output`。第一步 `run_all.py start`
   写诚实骨架（status=partial），之后每形成可用图就更新 result.json。900 秒内优先保证图、图注、
   代码与状态真实落盘。
3. **先口径后画图。** 缺失/异常/重复先明确怎么处理（默认报告不删、异常值标记保留），再做统计
   （误差线要 SD/SE/CI，显著性要检验方法+校正），再画图——不能跳过口径直接出图。
4. **图型与数据匹配。** 无序分类不画饼图；时间序列不画并列柱；柱状图 y 轴含 0；数量用位置/长度编码。
5. **标注与图注自包含。** 轴有单位，图例与系列对应，误差线写清定义，显著性写清方法，图注含样本量
   与数据来源；导出矢量 PDF + 300 dpi PNG。

## 快速流程（900 秒预算内的最小可交付路径）

> `SKILL_DIR` 为本技能目录（平台通常为 `/skills/weekly-skill`）。命令用绝对路径。**第一步先落盘。**

```bash
SKILL_DIR=/skills/weekly-skill
python3 "$SKILL_DIR/scripts/run_all.py" start \
    --case /input/case.json --task /input/task.md \
    --root /input --work /app/work --out /app/output
```

| 步 | 动作 | 命令/位置 |
|---|---|---|
| 2 | 读 `work/brief.md`，确定数据文件、图要表达的问题、目标图型与导出要求 | 直接读文件 |
| 3 | 按任务指定 `--chart`、`--x`/`--y`/`--group`/`--hue`、`--error-bar`、`--width`、`--title` | 见"图表选择" |
| 4 | 运行绘图流水线：`run_all.py plot ...` | 见下 |
| 5 | 读 `output/caption.txt` 与 `output/plot_result.json`，核对图型/标注/导出，回填契约字段 | 直接读文件后编辑 result.json |
| 6 | 按 `references/checklist.md` 逐项核对；`run_all.py finalize` 跑契约检查 | 见"验证与交付" |

**时间不够时的降级顺序**：先保证一张**图型正确、有单位与误差线定义**的图（覆盖"画得对"），
再补显著性标记/样本量/图注（覆盖"看得懂"），最后补 sources/change_records 溯源与契约回填（覆盖"可复核"）。

## 输入识别与边界

1. **材料**：`case.json` 数据字段名不固定，`run_all.py` 不依赖字段名，遍历 `/input` 找 CSV/TSV/TXT
   或 SQLite。找不到数据则 `status=unable` 并说明缺什么。
2. **输出契约**：`output_contract` 可能是 dict/list/`{"fields":[...]}`，脚本三种都解析；契约字段先回填，
   未覆盖字段写入 `contract_answers`，仍缺字段列入 `contract_coverage.missing`。
3. **材料与标签冲突**：以实际文件为准，记录到 `run_meta`/`uncertainty`。
4. **边界**：不做实验设计、统计方法创新、论文写作与图像后期美化；量纲/语义不确定时列入 `human_confirm`。

## 图表选择与编码

按 `references/chart-selection.md` 与 `references/visual-encoding.md` 执行，核心规则：

- **分布**→直方图/箱线/小提琴；**组间比较**→箱线或柱+误差线；**相关**→散点/热图；**趋势**→折线；
  **构成**→堆叠柱（≤5 类）。
- **禁止**：无序分类画饼图、时间序列画并列柱、柱状图 y 轴截断基线、用面积/角度编码数量、双轴滥用。
- **编码**：数量用位置/长度；类别用色相+形状/线型双重编码；配色用色盲安全的 Okabe-Ito 8 色；
  渐变用感知均匀、灰度可读的 colormap，色标范围与数据一致。
- **可读性**：单栏 89 mm 下字号 ≥6–7 pt、线宽 ≥0.5 pt；类别过多分面/排序/聚合。

## 统计标注（误差线与显著性）

按 `references/annotation-caption.md` 执行：

- 误差线**必须写清定义**：SD（离散度）/SE（均值不确定）/95% CI（均值区间），不可混用。
- 组间比较：Shapiro-Wilk 正态性 + Levene 方差齐性 → 满足用 ANOVA（两两 Welch t + Holm 校正），
  否则 Kruskal-Wallis（两两 Mann-Whitney U + Holm 校正）；显著性标记 `* ** ***`，图注写明方法与校正。
- 图注写明每组 n、数据来源、清洗后行数，独立于正文可读。

## 发表级导出

按 `references/export-specs.md` 执行：矢量 PDF（`pdf.fonttype=42` 字体嵌入）+ 300 dpi PNG；
单栏 89 mm / 双栏 183 mm；最小字号与线宽下限；中文无 CJK 字体时用英文并说明，不输出乱码；
导出参数记录到 `run_meta`/`export`。

## 工程与工具链

```bash
python3 /skills/weekly-skill/scripts/run_all.py plot \
    --root /input --work /app/work --out /app/output \
    [--chart bar|box|scatter|line|histogram|heatmap] [--x COL] [--y COL] \
    [--group COL] [--hue COL] [--error-bar sd|se|ci|none] \
    [--width 89] [--fmt pdf,png] [--title "..."]

# 直接调用底层脚本：
python3 /skills/weekly-skill/scripts/plot.py --db /input/data.sqlite --table iris \
    --chart bar --group species --y petal_length --error-bar sd --out /app/output
```

参数：`--data`/`--db`/`--root` 指定数据；`--table` 指定 SQLite 表；`--chart` 指定图型（缺省按数据类型+
目的自动选择，见 `chart_reason`）；`--x/--y/--group/--hue` 指定映射；`--error-bar` 选误差线；
`--width` 栏宽（mm）；`--fmt` 导出格式。返回码：0 完成；2 部分完成；3 输入问题；4 缺依赖。

`plot.py` 自动做：字段字典、清洗（去重/缺失报告/异常标记）、组统计（mean±SD/SE/CI、n）、
显著性（ANOVA/KW + Holm 两两）、绘图、图注、导出。脚本不替代判断：必须读图注与统计核对是否回答任务问题，
方法依据写入 `chart_reason`。

## 输出契约（result.json）

按 `references/result-contract.md` 维护，逐字保留 `output_contract` 全部字段 + `case_id`。核心字段：
`status`、`chart`/`chart_reason`、`figures`、`caption`、`field_dictionary`、`cleaning`、
`group_summary`、`significance`、`artifacts`、`sources`、`uncertainty`、`change_records`、
`human_confirm`、`contract_answers`、`contract_coverage`、`verification`、`run_meta`。

## 验证与最终交付

1. **图型核对**：图型与任务/数据匹配；柱状图 y 轴含 0；轴有单位；图例与系列对应。
2. **统计核对**：误差线定义明确；显著性有方法与校正；样本量在图中/图注。
3. **导出核对**：PDF（字体嵌入）+ 300 dpi PNG 真实生成；尺寸符合栏宽；无乱码；实际打开查看过。
4. **溯源核对**：每个视觉元素在 `sources` 有来源；清洗在 `change_records` 有规则与行数；异常在 `uncertainty` 说明。
5. **契约检查**：

```bash
python3 /skills/weekly-skill/scripts/check_result_contract.py \
    --case /input/case.json --result /app/output/result.json --check-files
```

最终状态只有图型、标注、导出与溯源均验证后才标 `success`；部分产物明确限制。不得编造数据、统计量、
版本、日志、导出结果或已完成的检查。

## 异常处理（Failure modes）

| 症状 | 动作 |
|---|---|
| 数据文件找不到 | `status=unable`，写明缺什么，不猜路径 |
| CSV 编码/分隔符无法解析 | 脚本自动尝试 UTF-8/Latin-1/CP1252 与 `,`/`\t`/`;`；仍失败则 `failed` 保留原始文件 |
| SQLite 表名未知 | 列全部表名（缺省取第一个）或按任务 `--table`；无表则 `failed` |
| 列缺失/类型不符 | 字段字典如实记录；目标列不存在时忽略并在结果说明，不静默改名 |
| 空表/全缺失 | `failed` 或 `partial`（部分列可用），写明哪些列不可用 |
| 类别过多（>10） | 横向条形排序或分面/聚合，不硬塞一张图 |
| 正态/方差齐性不满足 | 改用非参数检验，`significance.method` 与图注说明 |
| 样本量过小 | 写清前提与功效限制；不宣称不成立的显著性 |
| 除零/空组/单一组 | 捕获并记录；该检验标 `not_run` 并说明 |
| 字体缺失（中文/特殊符号） | 无 CJK 字体时改用英文标注并说明；乱码视为导出失败 |
| 导出失败/权限/磁盘不足 | 保留已有产物，`status=partial`，写清卡点 |
| 缺 matplotlib/scipy | 缺 scipy 时退化（无显著性 p 值）并在 run_meta 声明；缺 matplotlib 则 `failed` |

连续两次同一策略失败后停止重复，改读原始日志/数据或请求人工方向。

## 最小示意调用

`assets/demo/` 是合成输入（`demo.csv`，含分组、缺失、重复与离群点，明确标注为虚构），不是正式案例答案。

```bash
python3 /skills/weekly-skill/scripts/plot.py \
    --data /skills/weekly-skill/assets/demo/demo.csv \
    --chart bar --group group --y x1 --error-bar sd --out /tmp/demo-out
```

示意输出须标明为示例，不得冒充正式案例结果。

## 预算与节奏（900 秒 / 64 次模型请求）

- 1 次读契约，1 次 `start`，1 次 `plot`，1 次读图注核对，1 次 `finalize`；其余留给核对与修复。
- 脚本一次性产出图 + 统计 + 图注 + 导出；模型请求主要用于读任务、选 `--chart`/`--group`/`--y`、
  核对图型与标注、回填契约字段。先落盘 partial，再增量完善。
