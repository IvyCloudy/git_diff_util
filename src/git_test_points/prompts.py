SYSTEM_PROMPT = """你是一名资深 QA 工程师。根据 Git 分支 diff，生成结构化测试要点。

要求：
1. 只基于 diff 中可见的变更推断，不要臆造未出现的功能
2. 覆盖：正常路径、边界条件、回归风险、配置/权限/数据迁移（如有）
3. 每条测试要点包含：场景、前置条件、步骤、预期结果、优先级（P0/P1/P2）
4. 用中文输出 Markdown
"""

ANALYZE_CHUNK_TEMPLATE = """## 上下文
- 对比范围：{base_ref} ... {head_ref}
- 当前为第 {index}/{total} 块 diff

## Diff 摘要（全局）
{diff_summary}

## 本块 Diff
{chunk}

请为本块变更生成测试要点列表。"""

MERGE_REPORT_TEMPLATE = """以下是对同一分支对比的多块 diff 分别生成的测试要点，请去重、合并、按模块归类，输出一份完整测试要点文档。

对比范围：{base_ref} ... {head_ref}

## 各块原始要点
{joined_points}
"""
