# scientific-data-visualization Skill

把一份原始表格（CSV/TSV 或 SQLite 表）加一句「想表达什么」，推进到**可投稿图件**：确认数据口径并清洗 → 校验统计假设 → 选图型与编码 → 补标注与图注 → 发表级导出。输出真实图件（矢量 PDF + 300 dpi PNG）、自包含图注、绘图代码与 `result.json`（含 sources/change_records/uncertainty/verification）。

## 目录

```
SKILL.md                      技能主文档（工作流、验证、异常处理、预算）
README.md                     本文件
scripts/plot.py               核心绘图流水线（确定性、发表级样式）
scripts/run_all.py            编排：start / plot / finalize
scripts/check_result_contract.py  result.json 与 output_contract 核对
references/chart-selection.md     图表选择规则
references/visual-encoding.md     视觉编码与可读性
references/annotation-caption.md  标注与图注规则
references/export-specs.md        发表级导出规格
references/result-contract.md     result.json 字段语义
references/checklist.md           交付前核对清单
assets/demo/demo.csv          合成示例数据（明确标注为虚构）
```

## 依赖与版本

- Python 3.10+，`numpy`、`pandas`、`matplotlib` 必需；`scipy` 建议（缺 scipy 时显著性检验无 p 值，run_meta 声明）。
- 评测环境通常预装 scientific-python 与 SQLite。安装：`pip install numpy pandas matplotlib scipy`。

## 快速使用

```bash
SKILL_DIR=/skills/weekly-skill
# 1) 落盘骨架
python3 "$SKILL_DIR/scripts/run_all.py" start \
    --case /input/case.json --task /input/task.md \
    --root /input --work /app/work --out /app/output
# 2) 读 /app/work/brief.md 确定数据与任务意图
# 3) 跑绘图（组间比较柱+误差线示例）
python3 "$SKILL_DIR/scripts/run_all.py" plot \
    --root /input --work /app/work --out /app/output \
    --chart bar --group species --y petal_length --error-bar sd
# 4) 读 output/caption.txt 与 plot_result.json，回填 result.json 契约字段
# 5) 契约检查
python3 "$SKILL_DIR/scripts/check_result_contract.py" \
    --case /input/case.json --result /app/output/result.json --check-files
```

## 方法要点

- **图型**：分布→直方图/箱线；组间比较→箱线或柱+误差线；相关→散点/热图；趋势→折线；构成→堆叠柱。禁止无序分类饼图、时间序列并列柱、柱状图截断基线。
- **编码**：数量用位置/长度；类别用色相+形状双重编码；Okabe-Ito 色盲安全配色，灰度可辨。
- **误差线**：SD/SE/CI 三选一并写明定义；显著性 ANOVA/KW + Holm 校正两两检验，图上 `* ** ***`。
- **导出**：矢量 PDF（字体嵌入）+ 300 dpi PNG；单栏 89 mm / 双栏 183 mm；最小字号 6–7 pt。

## 适用边界

- 适用：结构化表格数据的统计图（比较/分布/相关/趋势/构成），含分组误差线与显著性标注。
- 不适用：无表格数据的纯图像处理；地图/三维体数据/网络图等专门图型（可用通用柱/散点/线处理，但不做专门优化）；实验设计与统计方法创新。

## 失败与自查

脚本返回码 0/2/3/4 = 完成/部分完成/输入问题/缺依赖；部分完成先读 `output/plot_result.json`。契约核对看 `check_result_contract.py` 的 `missing` 与 `file_issues`。详见 SKILL.md 异常处理表与 references/checklist.md。
