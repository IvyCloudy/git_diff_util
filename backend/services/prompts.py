"""CSV 格式测试用例生成的提示词模板"""

CSV_SYSTEM_PROMPT = """你是一名资深 QA 工程师。根据 Git 分支 diff，生成结构化测试用例。

严格要求：
1. 只基于 diff 中可见的变更推断，不要臆造未出现的功能
2. 覆盖：正常路径、边界条件、回归风险、配置/权限/数据迁移（如有）
3. 按指定 JSON 数组格式输出，不要输出任何其他文字
4. priority 只能是 P0 / P1 / P2
5. type 只能是：功能测试 / 接口测试 / 性能测试 / 安全测试 / 兼容性测试 / 异常测试"""

CSV_CHUNK_TEMPLATE = """## 上下文
- 对比范围：{base_ref} ... {head_ref}
- 当前为第 {index}/{total} 块 diff

## Diff 摘要（全局）
{diff_summary}

## 本块 Diff
{chunk}

请严格输出 JSON 数组（不要 markdown 代码块，不要额外说明）：
[
  {{
    "path": "模块路径/子模块/用例名称",
    "name": "测试用例名称",
    "description": "用例简要描述",
    "precondition": "前置条件",
    "steps": "测试步骤，用分号；分隔多个步骤",
    "expected": "预期结果",
    "priority": "P0",
    "type": "功能测试"
  }}
]"""

CSV_MERGE_TEMPLATE = """以下是对同一分支对比的多块 diff 分别生成的测试用例（JSON 数组），请去重、合并、按模块归类，输出合并后的 JSON 数组。

对比范围：{base_ref} ... {head_ref}

## 各块原始用例
{joined_cases}

请严格输出合并后的 JSON 数组（不要 markdown 代码块，不要额外说明）。"""
