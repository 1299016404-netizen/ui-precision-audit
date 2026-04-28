# UI自动验收总结报告

## 1. 验收结论
- 状态：`{{status}}`
- 页面：`{{page_name}}`
- 结论：{{conclusion}}

## 2. 输入信息
- 审核日期：`{{audit_date}}`
- 设计基线：`{{design_source}}`
- Figma 节点：`{{figma_node_id}}`
- 开发截图：`{{actual_source}}`
- 平台：`{{platform}}`
- DPR：`{{dpr}}`

## 3. 排除范围
- 已忽略区域：{{ignored_regions}}
- 忽略原因：{{ignore_reason}}

## 4. 问题概览
- 问题总数：`{{issue_total}}`
- P0：`{{p0_count}}`
- P1：`{{p1_count}}`
- P2：`{{p2_count}}`
- 对齐方式：`{{alignment_method}}`
- 备注：{{warning_summary}}

## 5. 高优先问题
{{high_priority_block}}

## 6. 全量问题表
| ID | 严重级别 | 属性 | 设计值 | 当前值 | 差异 | 位置 |
| --- | --- | --- | --- | --- | --- | --- |
{{issue_table_rows}}

## 7. 修复顺序
{{fix_order_block}}

## 8. 交付物
- `deliverables/summary-report.md`
- `deliverables/issue-annotated.png`
- `deliverables/overlay-preview.png`
- `deliverables/dev-fix.md`
- `deliverables/summary-report.html`
