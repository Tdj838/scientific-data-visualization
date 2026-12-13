# 交付前核对清单

按此清单逐项核对，未核对项不得在 result.json 中声称已完成。

## A. 预检

- [ ] 已读 `/input/case.json`、`task.md`、`environment/resources.yaml` 与全部实际数据/材料
- [ ] 已提取 case_id、output_contract、目标图型/图要表达的问题/导出要求
- [ ] 已用 `run_all.py start` 落盘 result.json 骨架与 brief.md
- [ ] 已确认数据文件、格式、表名，读的是实际文件而非文件名猜测

## B. 图表选择

- [ ] 图型与「数据类型 × 目的」匹配（分布/比较/相关/趋势/构成）
- [ ] 未用饼图比较无序分类、未用并列柱画时间序列
- [ ] 选择依据写入 chart_reason

## C. 编码与坐标轴

- [ ] 数量用位置/长度编码，未用面积/角度夸大
- [ ] 柱状图 y 轴含 0；对数轴明确标注 log
- [ ] 每条轴有变量名 + 单位
- [ ] 配色色盲友好（Okabe-Ito）+ 灰度可辨（标记/线型冗余）
- [ ] 类别过多已分面/聚合/排序

## D. 标注与图注

- [ ] 图例与系列一一对应
- [ ] 误差线定义明确（SD/SE/CI）
- [ ] 显著性标记含检验方法与校正说明
- [ ] 图注含样本量 n、数据来源，独立可读

## E. 可读性

- [ ] 缩放到单栏（89 mm）后字号 ≥6–7 pt、线宽 ≥0.5 pt
- [ ] 面板编号、留白、网格线合理

## F. 导出

- [ ] 矢量 PDF（字体嵌入）+ 300 dpi PNG 均真实生成
- [ ] 尺寸符合栏宽；无中文乱码（无 CJK 字体时用英文并说明）
- [ ] 导出参数记录在 run_meta/export

## G. 契约与诚实性

- [ ] result.json 保留全部 output_contract 字段 + case_id
- [ ] sources/change_records/uncertainty/verification 齐备
- [ ] status 由校验决定：全部通过才 success；部分产物写清限制
- [ ] `check_result_contract.py --check-files` 已运行
- [ ] 未编造数据、统计量、版本、日志、导出结果或已完成的检查
