# Git Diff → 测试要点（LangGraph）

基于 LangGraph 的 Python CLI：对比两个 Git 引用之间的 diff，调用 LLM 生成结构化测试要点 Markdown 报告。

支持 **分支名 / tag / commit hash**，**并行分析**、**断点续传**、**Windows 兼容**。

## 功能概览

| 功能 | 说明 |
|------|------|
| 多种引用 | `--base` / `--head` 支持分支、tag、commit hash、`HEAD` |
| 两种 diff 模式 | `two-dot`（默认，直比）/ `three-dot`（merge-base 分支对比） |
| 并行 LLM | 多块 diff 并行分析，默认 3 workers |
| 断点续传 | 中断后重跑跳过已完成块 |
| 思考模式 | DeepSeek 默认关闭 thinking，加速响应 |
| 跨平台 | Windows / macOS；Git 输出 UTF-8/GBK 自动兼容 |

## 架构

```mermaid
flowchart LR
  A[collect_diff] --> B[analyze_parallel]
  B --> C[merge_report]
  C --> D[Markdown 报告]
```

| 节点 | 职责 |
|------|------|
| `collect_diff` | 执行 `git diff`，过滤 lock 文件，按 ~12k 字符分块 |
| `analyze_parallel` | 线程池并行调用 LLM，每块生成测试要点 |
| `merge_report` | 去重合并为一份完整文档 |

## 项目结构

```
git比对工具/
├── main.py                 # CLI 入口
├── requirements.txt
├── pyproject.toml          # pip install -e .
├── .env.example
├── output/                 # 报告与检查点（gitignore）
│   └── .checkpoints/
└── src/git_test_points/
    ├── git.py              # git diff 收集、引用校验
    ├── graph.py            # LangGraph 流程
    ├── checkpoint.py       # 断点续传
    ├── prompts.py
    └── state.py
```

## 安装

### macOS / Linux

```bash
cd git比对工具
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# 编辑 .env 填入 OPENAI_API_KEY
```

### Windows（PowerShell）

```powershell
cd D:\projects\2026\git比对工具
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# 编辑 .env 填入 OPENAI_API_KEY
```

## 配置（.env）

| 变量 | 必填 | 说明 |
|------|------|------|
| `OPENAI_API_KEY` | 是 | API 密钥 |
| `OPENAI_BASE_URL` | 否 | OpenAI 兼容端点，如 `https://opencode.ai/zen/go/v1` |
| `OPENAI_MODEL` | 否 | 默认 `gpt-4o-mini`，可用 `deepseek-v4-flash` 等 |
| `OPENAI_TIMEOUT` | 否 | 单请求超时秒数，大 diff 建议 `180`~`300` |
| `DISABLE_THINKING` | 否 | 默认 `true`，DeepSeek 关闭思考模式 |
| `PARALLEL_WORKERS` | 否 | 并行块数，默认 `3`，建议 2~4 |

## 使用方法

### 分支 / commit 对比（默认 two-dot）

默认使用 `A..B` 直接对比：

```bash
python main.py --base origin/uat --head HEAD --repo /path/to/repo
```

Windows 示例：

```powershell
python main.py --base origin/uat --head HEAD --repo D:\2026-opencode\LM09.03_plugin_manager
```

若需 **merge-base 分支对比**（`A...B`，适合分叉 PR），显式指定：

```bash
python main.py --base origin/uat --head HEAD --diff-mode three-dot --repo /path/to/repo
```

### 两个 commit hash 对比

```bash
git log --oneline -10

python main.py \
  --base a1b2c3d4 \
  --head e5f6g7h8 \
  --repo /path/to/repo \
  -o output/report.md
```

短 hash（7~8 位）同样有效。默认已是 `two-dot`，无需额外指定。

### diff 模式说明

| `--diff-mode` | Git 语法 | 含义 | 推荐场景 |
|---------------|----------|------|----------|
| `two-dot`（**默认**） | `A..B` | 从 commit A **直接到** B | commit 对比、线性分支差异 |
| `three-dot` | `A...B` | B 相对 A、B **共同祖先** 的变更 | 分叉分支、PR 评审 |

> 若 A 是 B 的祖先，两种模式结果通常一致；分叉历史上会有差异。

### 指定输出文件

```bash
python main.py --base origin/production --head dev \
  --repo /path/to/repo \
  -o output/opencode-dev-vs-production.md
```

未指定 `-o` 时，默认写入 `output/test-points-<时间戳>.md`。

## CLI 参数

```
python main.py [选项]

  --base REF          基准引用（默认 origin/main）
  --head REF          目标引用（默认 HEAD）
  --diff-mode MODE    two-dot | three-dot（默认 two-dot）
  --repo PATH         Git 仓库路径（默认当前目录）
  -o, --output PATH   输出 Markdown 路径
  --workers N         并行 workers（默认 3）
  --max-chunks N      仅处理前 N 块（调试用，0=全部）
  --fresh             清除检查点，强制重来
  --no-resume         禁用断点续传
```

查看内置示例：

```bash
python main.py --help
```

## 断点续传

默认开启。每完成一块分析，进度写入 `output/.checkpoints/<任务>.json`。

| 场景 | 行为 |
|------|------|
| Ctrl+C / 超时 / 断网 | 相同参数重跑，跳过已完成块 |
| diff 变化（新 commit） | 自动废弃旧检查点 |
| 已全部完成 | 直接输出报告，不再调 LLM |
| 强制重来 | 加 `--fresh` |

```bash
# 中断后继续（参数与上次一致）
python main.py --base origin/uat --head HEAD --repo /path/to/repo -o output/report.md

# 全部重跑
python main.py --base origin/uat --head HEAD --repo /path/to/repo --fresh
```

## 常见问题

### 1. `unknown revision` / 引用不存在

`--base` / `--head` 写错了，或远端未拉取：

```bash
git branch -a
git fetch --all
git rev-parse --verify <commit-hash>
```

常见修正：`origin/main` → `origin/master`；或只用本地分支名 `main`（不加 `origin/`）。

### 2. Windows `UnicodeDecodeError: gbk`

已在 `git.py` 中处理 Git 输出的 UTF-8/GBK 混编。请同步最新代码。可选全局配置：

```powershell
git config --global i18n.logOutputEncoding utf-8
git config --global core.quotepath false
```

### 3. 运行很慢

瓶颈在 LLM API，不在本地 Git。单块 diff 约 1~3 分钟属正常。

- 确认 `DISABLE_THINKING=true`
- 适当增大 `OPENAI_TIMEOUT`
- 调试时用 `--max-chunks 1` 快速验证

### 4. IDE 报红「找不到 git_test_points」

运行时 `main.py` 会动态加入 `src/`，命令行能跑但 IDE 可能报红。

**PyCharm**：右键 `src` → Mark Directory as → **Sources Root**；或执行 `pip install -e .`

**Cursor / VS Code**：`pip install -e .`，解释器选项目 `.venv`

## 调试脚本

```bash
python scripts/debug_run.py
```

分步检测：git diff 收集 → API 探活 → 单块 LLM 耗时。

## 与 Agent Skill 的关系

| 方式 | 场景 |
|------|------|
| **本工具（LangGraph CLI）** | 命令行、CI、批量、可编排流程 |
| **Agent Skill（可选）** | Cursor 对话式触发，共用 `git.py` 逻辑 |

## License

MIT（如需可自行添加）
