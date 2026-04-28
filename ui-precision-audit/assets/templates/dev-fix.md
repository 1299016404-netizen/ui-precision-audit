# UI开发修复文档

## 1. 修复目标
- 页面：`{{page_name}}`
- 修复范围：{{fix_scope}}
- 修复标准：{{acceptance_goal}}

## 2. 修复优先级
{{priority_block}}

## 3. 逐项修复说明
### {{issue_id}} [{{issue_severity}}] {{issue_title}}
- 设计基线：{{design_baseline}}
- 当前实现：{{actual_state}}
- 差异说明：{{delta_summary}}
- 疑似原因：{{suspected_cause}}
- 修复建议：{{fix_suggestion}}
- 验收标准：{{acceptance_check}}

{{issue_blocks}}

## 4. 回归检查清单
- 文案与数字是否与设计稿一致
- 间距、位置、圆角、边框、颜色是否回到设计基线
- 忽略区域外是否仍存在新增偏差
- 标注图中的 P0 与 P1 是否全部关闭
