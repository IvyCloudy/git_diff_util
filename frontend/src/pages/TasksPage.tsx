import { useState, useEffect, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import {
  Card,
  Steps,
  Select,
  Button,
  Space,
  Table,
  Tag,
  Radio,
  Input,
  DatePicker,
  MessagePlugin,
  Dialog,
  Divider,
} from "tdesign-react";
import type { SelectValue } from "tdesign-react";
import { PlayCircleIcon, RefreshIcon, SwapIcon, CloudUploadIcon } from "tdesign-icons-react";
import {
  listProjects,
  listCommits,
  listBranches,
  remoteBranches,
  cloneRepo,
  createTask,
  listTasks,
  getWsUrl,
  ProjectInfo,
  CommitInfo,
  TaskInfo,
} from "../api";

const { StepItem } = Steps;

const STATUS_MAP: Record<string, { label: string; theme: "default" | "primary" | "warning" | "success" | "danger" }> = {
  pending: { label: "等待中", theme: "default" },
  collecting: { label: "收集 diff", theme: "primary" },
  analyzing: { label: "分析中", theme: "warning" },
  merging: { label: "合并中", theme: "warning" },
  done: { label: "已完成", theme: "success" },
  failed: { label: "失败", theme: "danger" },
  cancelled: { label: "已取消", theme: "default" },
  default: { label: "未知", theme: "default" },
};

const STATUS_THEMES: Record<string, "default" | "primary" | "warning" | "success" | "danger"> = {
  pending: "default",
  collecting: "primary",
  analyzing: "warning",
  merging: "warning",
  done: "success",
  failed: "danger",
  cancelled: "default",
};

const FMT_MAP: Record<string, string> = { md: "Markdown", csv: "CSV" };

const TASK_COLUMNS = [
  { colKey: "project_name", title: "项目", width: 120, ellipsis: true },
  { colKey: "base_ref", title: "基准", width: 130, ellipsis: true, cell: ({ row }: { row: TaskInfo }) => row.base_ref.slice(0, 8) + "..." },
  { colKey: "head_ref", title: "目标", width: 130, ellipsis: true, cell: ({ row }: { row: TaskInfo }) => row.head_ref.slice(0, 8) + "..." },
  {
    colKey: "output_format", title: "格式", width: 70,
    cell: ({ row }: { row: TaskInfo }) => <Tag size="small">{FMT_MAP[row.output_format] || row.output_format}</Tag>,
  },
  {
    colKey: "status", title: "状态", width: 90,
    cell: ({ row }: { row: TaskInfo }) => {
      const theme = STATUS_THEMES[row.status] || "default";
      const s = STATUS_MAP[row.status] || STATUS_MAP["default"];
      return <Tag theme={theme} variant="light" size="small">{s.label}</Tag>;
    },
  },
  { colKey: "current_step", title: "进度", ellipsis: true },
  {
    colKey: "created_at", title: "创建时间", width: 150,
    cell: ({ row }: { row: TaskInfo }) => row.created_at ? new Date(row.created_at).toLocaleString() : "-",
  },
];

export default function TasksPage() {
  const navigate = useNavigate();

  // 步骤状态：0=项目, 1=选择分支, 2=commits, 3=参数
  const [step, setStep] = useState(0);

  // Step 0: 项目选择
  const [projects, setProjects] = useState<ProjectInfo[]>([]);
  const [selectedProject, setSelectedProject] = useState<string>("");
  const [projectsLoading, setProjectsLoading] = useState(false);

  // Step 1: 分支选择
  const [branches, setBranches] = useState<string[]>([]);
  const [selectedBranch, setSelectedBranch] = useState<string>("");
  const [branchesLoading, setBranchesLoading] = useState(false);

  // Step 2: commit 选择
  const [commits, setCommits] = useState<CommitInfo[]>([]);
  const [baseCommit, setBaseCommit] = useState<string>("");
  const [headCommit, setHeadCommit] = useState<string>("");
  const [commitsLoading, setCommitsLoading] = useState(false);
  const [sinceDate, setSinceDate] = useState<string>("");
  const [untilDate, setUntilDate] = useState<string>("");

  // Step 3: 格式 & 参数
  const [outFormat, setOutFormat] = useState<string>("md");
  const [workers, setWorkers] = useState<number>(3);
  const [submitting, setSubmitting] = useState(false);

  // ── 克隆对话框状态 ──
  const [cloneVisible, setCloneVisible] = useState(false);
  const [cloneUrl, setCloneUrl] = useState("");
  const [remoteBranchList, setRemoteBranchList] = useState<string[]>([]);
  const [cloneBranch, setCloneBranch] = useState("");
  const [remoteBranchesLoading, setRemoteBranchesLoading] = useState(false);
  const [cloning, setCloning] = useState(false);

  // 任务列表
  const [tasks, setTasks] = useState<TaskInfo[]>([]);
  const [tasksLoading, setTasksLoading] = useState(false);

  // ── 加载项目 ──
  const fetchProjects = useCallback(async () => {
    setProjectsLoading(true);
    const data = await listProjects().catch(() => [] as ProjectInfo[]);
    setProjects(data);
    setProjectsLoading(false);
  }, []);

  useEffect(() => {
    fetchProjects();
  }, [fetchProjects]);

  // ── 选择项目后加载分支 ──
  const handleProjectChange = async (val: SelectValue) => {
    const v = String(val ?? "");
    setSelectedProject(v);
    setSelectedBranch("");
    setBranches([]);
    setBaseCommit("");
    setHeadCommit("");
    if (!v) { setStep(0); return; }

    setStep(1);
    setBranchesLoading(true);
    try {
      const data = await listBranches(v);
      setBranches(data);
      // 自动选中 main/master
      const preferred = data.find((b) => b === "main" || b === "master");
      if (preferred) {
        setSelectedBranch(preferred);
      }
    } catch {
      setBranches([]);
    } finally {
      setBranchesLoading(false);
    }
  };

  // ── 选择分支后加载 commits ──
  const handleBranchChange = async (val: SelectValue) => {
    const v = String(val ?? "");
    setSelectedBranch(v);
    setBaseCommit("");
    setHeadCommit("");
    if (!v) return;

    setStep(2);
    setCommitsLoading(true);
    const data = await listCommits(selectedProject, 50, v, sinceDate, untilDate).catch(() => [] as CommitInfo[]);
    setCommits(data);
    setCommitsLoading(false);
  };

  // ── 日期筛选变化后重新加载 commits ──
  const handleDateFilter = async () => {
    if (!selectedBranch) return;
    setBaseCommit("");
    setHeadCommit("");
    setCommitsLoading(true);
    const data = await listCommits(selectedProject, 50, selectedBranch, sinceDate, untilDate).catch(() => [] as CommitInfo[]);
    setCommits(data);
    setCommitsLoading(false);
  };

  // ── 克隆：输入 URL 后获取远端分支 ──
  const handleCloneUrlBlur = async () => {
    const url = cloneUrl.trim();
    if (!url) return;
    setRemoteBranchesLoading(true);
    try {
      const data = await remoteBranches(url);
      setRemoteBranchList(data);
      // 自动选中 main/master
      const preferred = data.find((b: string) => b === "main" || b === "master");
      setCloneBranch(preferred || data[0] || "");
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : "";
      MessagePlugin.error(msg || "获取分支失败");
    } finally {
      setRemoteBranchesLoading(false);
    }
  };

  // ── 执行克隆 ──
  const handleClone = async () => {
    if (!cloneUrl.trim() || !cloneBranch) {
      MessagePlugin.warning("请输入仓库地址并选择分支");
      return;
    }
    setCloning(true);
    try {
      const repo = await cloneRepo(cloneUrl.trim(), cloneBranch);
      setCloneVisible(false);
      setCloneUrl("");
      setRemoteBranchList([]);
      setCloneBranch("");
      // 刷新项目列表并自动选中克隆的项目
      await fetchProjects();
      setSelectedProject(repo.name);
      // 触发项目选择流程
      setStep(1);
      setBranchesLoading(true);
      const data = await listBranches(repo.name).catch(() => [] as string[]);
      setBranches(data);
      const preferred = data.find((b) => b === "main" || b === "master");
      if (preferred) setSelectedBranch(preferred);
      setBranchesLoading(false);
      MessagePlugin.success(`已克隆: ${repo.name}`);
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : "";
      MessagePlugin.error(msg || "克隆失败，请检查地址和网络");
    } finally {
      setCloning(false);
    }
  };

  // ── 选择 commit ──
  const handleBaseSelect = (val: SelectValue) => {
    setBaseCommit(String(val ?? ""));
    if (headCommit || String(val ?? "")) setStep(3);
  };
  const handleHeadSelect = (val: SelectValue) => {
    setHeadCommit(String(val ?? ""));
    if (baseCommit || String(val ?? "")) setStep(3);
  };

  // ── 交换 base/head ──
  const swapCommits = () => {
    const tmp = baseCommit;
    setBaseCommit(headCommit);
    setHeadCommit(tmp);
  };

  // ── 提交分析 ──
  const handleSubmit = async () => {
    const proj = projects.find((p) => p.name === selectedProject);
    if (!proj || !baseCommit || !headCommit) {
      MessagePlugin.warning("请完成所有步骤");
      return;
    }
    setSubmitting(true);
    const task = await createTask({
      base_ref: baseCommit,
      head_ref: headCommit,
      repo_path: proj.path,
      project_name: proj.name,
      format: outFormat,
      diff_mode: "two-dot",
      max_chunks: 0,
      workers,
    }).catch(() => null as TaskInfo | null);

    if (task) {
      MessagePlugin.success("任务已创建");
      setTasks((prev) => [task, ...prev]);
      setStep(0);
      setSelectedProject("");
      setSelectedBranch("");
      setBaseCommit("");
      setHeadCommit("");
      navigate(`/task/${task.id}`);
    } else {
      MessagePlugin.error("创建失败");
    }
    setSubmitting(false);
  };

  // ── 加载任务列表 + WebSocket ──
  const fetchTasks = useCallback(async () => {
    setTasksLoading(true);
    const data = await listTasks().catch(() => [] as TaskInfo[]);
    setTasks(data);
    setTasksLoading(false);
  }, []);

  useEffect(() => {
    fetchTasks();
  }, [fetchTasks]);

  useEffect(() => {
    const wsMap: Record<string, WebSocket> = {};
    const pending = tasks.filter((t) => !["done", "failed", "cancelled"].includes(t.status));
    for (const t of pending) {
      if (wsMap[t.id]) continue;
      const ws = new WebSocket(getWsUrl(t.id));
      ws.onmessage = (e) => {
        const u: TaskInfo = JSON.parse(e.data);
        if (u.error) return;
        setTasks((prev) => prev.map((item) => (item.id === u.id ? { ...item, ...u } : item)));
      };
      wsMap[t.id] = ws;
    }
    return () => {
      Object.values(wsMap).forEach((ws) => ws.close());
    };
  }, [tasks.map((t) => t.id + t.status).join(",")]);

  // ── commit 列表选项（两种排序） ──
  // 起始 commit：从早到晚（升序）
  const baseCommitOptions = [...commits]
    .sort((a, b) => a.date.localeCompare(b.date))
    .map((c) => ({
      value: c.hash,
      label: `${c.short_hash} | ${c.date} | ${c.message.slice(0, 60)}`,
    }));
  // 结束 commit：从晚到早（降序）
  const headCommitOptions = [...commits]
    .sort((a, b) => b.date.localeCompare(a.date))
    .map((c) => ({
      value: c.hash,
      label: `${c.short_hash} | ${c.date} | ${c.message.slice(0, 60)}`,
    }));

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      {/* ── 步骤式创建 ── */}
      <Card title="新建分析任务" bordered>
        <Steps current={step} style={{ marginBottom: 24 }}>
          <StepItem title="选择项目" />
          <StepItem title="选择分支" />
          <StepItem title="选择 Commit" />
          <StepItem title="参数设置" />
        </Steps>

        {/* Step 0: 选择项目 */}
        {step >= 0 && (
          <Space direction="vertical" style={{ width: "100%" }} size="small">
            <div style={{ display: "flex", gap: 12, alignItems: "center" }}>
              <Select
                value={selectedProject}
                onChange={handleProjectChange}
                placeholder="请选择 Git 项目..."
                loading={projectsLoading}
                filterable
                clearable
                size="large"
                style={{ flex: 1, maxWidth: 500 }}
              >
                {projects.map((p) => (
                  <Select.Option key={p.name} value={p.name} label={p.name} />
                ))}
              </Select>
              <Button
                variant="outline"
                icon={<CloudUploadIcon />}
                onClick={() => setCloneVisible(true)}
              >
                克隆远程仓库
              </Button>
            </div>
          </Space>
        )}

        {/* Step 1: 选择分支 */}
        {step >= 1 && selectedProject && (
          <Space direction="vertical" style={{ width: "100%", marginTop: 16 }}>
            <div style={{ fontSize: 13, color: "#8a8f99", marginBottom: 4 }}>选择分支（查看该分支 commit 历史）</div>
            <Select
              value={selectedBranch}
              onChange={handleBranchChange}
              placeholder="选择分支..."
              loading={branchesLoading}
              filterable
              size="large"
              style={{ maxWidth: 500 }}
            >
              {branches.map((b) => (
                <Select.Option key={b} value={b} label={b} />
              ))}
            </Select>
          </Space>
        )}

        {/* Step 2: 选择起始/结束 commit */}
        {step >= 2 && selectedProject && selectedBranch && (
          <Space direction="vertical" style={{ width: "100%", marginTop: 16 }} size="medium">
            {/* ── 时间过滤 ── */}
            <div style={{ display: "flex", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
              <div>
                <div style={{ fontSize: 13, color: "#8a8f99", marginBottom: 4 }}>起始日期</div>
                <DatePicker
                  value={sinceDate}
                  onChange={(val) => { setSinceDate(String(val ?? "")); }}
                  placeholder="YYYY-MM-DD"
                  clearable
                  style={{ width: 180 }}
                />
              </div>
              <div>
                <div style={{ fontSize: 13, color: "#8a8f99", marginBottom: 4 }}>截止日期</div>
                <DatePicker
                  value={untilDate}
                  onChange={(val) => { setUntilDate(String(val ?? "")); }}
                  placeholder="YYYY-MM-DD"
                  clearable
                  style={{ width: 180 }}
                />
              </div>
              <Button
                variant="base"
                size="medium"
                onClick={handleDateFilter}
                style={{ marginTop: 20 }}
              >
                筛选 Commit
              </Button>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
              <div style={{ flex: 1, minWidth: 300 }}>
                <div style={{ fontSize: 13, color: "#8a8f99", marginBottom: 4 }}>基准 Commit（起始）— 从早到晚</div>
                <Select
                  value={baseCommit}
                  onChange={handleBaseSelect}
                  placeholder="选择起始 commit..."
                  loading={commitsLoading}
                  filterable
                  size="large"
                  popupProps={{ overlayStyle: { minWidth: 500 } }}
                >
                  {baseCommitOptions.map((opt) => (
                    <Select.Option key={opt.value} value={opt.value} label={opt.label} />
                  ))}
                </Select>
              </div>
              <Button variant="outline" shape="circle" icon={<SwapIcon />} onClick={swapCommits} style={{ marginTop: 20 }} />
              <div style={{ flex: 1, minWidth: 300 }}>
                <div style={{ fontSize: 13, color: "#8a8f99", marginBottom: 4 }}>目标 Commit（结束）— 从晚到早</div>
                <Select
                  value={headCommit}
                  onChange={handleHeadSelect}
                  placeholder="选择结束 commit..."
                  loading={commitsLoading}
                  filterable
                  size="large"
                  popupProps={{ overlayStyle: { minWidth: 500 } }}
                >
                  {headCommitOptions.map((opt) => (
                    <Select.Option key={opt.value} value={opt.value} label={opt.label} />
                  ))}
                </Select>
              </div>
            </div>
          </Space>
        )}

        {/* Step 3: 参数设置 */}
        {step >= 3 && (
          <Space direction="vertical" style={{ width: "100%", marginTop: 16 }} size="medium">
            <div>
              <div style={{ fontSize: 13, color: "#8a8f99", marginBottom: 6 }}>输出格式</div>
              <Radio.Group value={outFormat} onChange={(val) => setOutFormat(val as string)}>
                <Radio.Button value="md">Markdown 报告</Radio.Button>
                <Radio.Button value="csv">CSV 测试用例表</Radio.Button>
              </Radio.Group>
              {outFormat === "csv" && (
                <p style={{ fontSize: 12, color: "#8a8f99", marginTop: 4 }}>
                  CSV 表头：案例路径 | 案例名称 | 描述 | 前置条件 | 步骤描述 | 预期结果 | 优先级 | 用例类型
                </p>
              )}
            </div>
            <div>
              <div style={{ fontSize: 13, color: "#8a8f99", marginBottom: 6 }}>并行 Workers</div>
              <Input
                type="number"
                value={String(workers)}
                onChange={(val) => setWorkers(Number(val) || 3)}
                placeholder="3"
                style={{ width: 120 }}
              />
            </div>
            <Button theme="primary" size="large" icon={<PlayCircleIcon />} loading={submitting} onClick={handleSubmit}>
              开始分析
            </Button>
          </Space>
        )}
      </Card>

      {/* ── 克隆对话框 ── */}
      <Dialog
        header="克隆远程仓库"
        visible={cloneVisible}
        onClose={() => { setCloneVisible(false); setCloneUrl(""); setRemoteBranchList([]); setCloneBranch(""); }}
        footer={null}
        width={520}
      >
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div>
            <div style={{ fontSize: 13, fontWeight: 600, color: "#4e5565", marginBottom: 6 }}>Git 仓库地址</div>
            <Input
              value={cloneUrl}
              onChange={(val) => setCloneUrl(val as string)}
              onBlur={handleCloneUrlBlur}
              placeholder="例：https://gitee.com/user/repo.git 或 git@gitee.com:user/repo.git"
              size="large"
              clearable
            />
          </div>

          {remoteBranchList.length > 0 && (
            <div>
              <div style={{ fontSize: 13, fontWeight: 600, color: "#4e5565", marginBottom: 6 }}>选择分支</div>
              <Select
                value={cloneBranch}
                onChange={(val) => setCloneBranch(String(val ?? ""))}
                placeholder="选择分支..."
                loading={remoteBranchesLoading}
                filterable
                size="large"
              >
                {remoteBranchList.map((b) => (
                  <Select.Option key={b} value={b} label={b} />
                ))}
              </Select>
            </div>
          )}

          <Divider />

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 12 }}>
            <Button variant="outline" onClick={() => { setCloneVisible(false); setCloneUrl(""); setRemoteBranchList([]); setCloneBranch(""); }}>
              取消
            </Button>
            <Button
              theme="primary"
              loading={cloning}
              disabled={!cloneUrl.trim() || !cloneBranch}
              onClick={handleClone}
            >
              开始克隆
            </Button>
          </div>

          <p style={{ fontSize: 12, color: "#8a8f99", margin: 0 }}>
            私有仓库请确保服务器已配置 SSH key 或 token。克隆后将自动出现在项目列表中。
          </p>
        </div>
      </Dialog>

      {/* ── 任务列表 ── */}
      <Card
        title="我的任务"
        bordered
        actions={
          <Button variant="text" icon={<RefreshIcon />} onClick={fetchTasks} loading={tasksLoading}>
            刷新
          </Button>
        }
      >
        <Table
          data={tasks}
          columns={TASK_COLUMNS}
          rowKey="id"
          loading={tasksLoading}
          hover
          stripe
          onRowClick={({ row }) => navigate(`/task/${row.id}`)}
          empty="暂无任务"
          maxHeight={500}
        />
      </Card>
    </Space>
  );
}
