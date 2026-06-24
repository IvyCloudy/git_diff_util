import { useState, useEffect, useMemo } from "react";
import { useParams, useNavigate } from "react-router-dom";
import {
  Card,
  Progress,
  Tag,
  Button,
  Space,
  Descriptions,
  Divider,
  Loading,
  Table,
  Input,
} from "tdesign-react";
import { ArrowLeftIcon, DownloadIcon, RefreshIcon, SearchIcon, CloseCircleIcon } from "tdesign-icons-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { getTask, downloadReport, retryTask, cancelTask, getWsUrl, TaskInfo } from "../api";

const STATUS_MAP: Record<string, { label: string; theme: "default" | "primary" | "warning" | "success" | "danger" }> = {
  pending: { label: "等待中", theme: "default" },
  collecting: { label: "收集 diff", theme: "primary" },
  analyzing: { label: "分析中", theme: "warning" },
  merging: { label: "合并中", theme: "warning" },
  done: { label: "已完成", theme: "success" },
  failed: { label: "失败", theme: "danger" },
  cancelled: { label: "已取消", theme: "default" },
};

const PROGRESS_STATUS: Record<string, "active" | "success" | "warning" | "error" | undefined> = {
  pending: undefined,
  collecting: "active",
  analyzing: "warning",
  merging: "warning",
  done: "success",
  failed: "error",
  cancelled: undefined,
};

const FMT_MAP: Record<string, string> = { md: "Markdown", csv: "CSV" };

// ── CSV 解析工具 ──
function parseCsvLine(line: string): string[] {
  const cells: string[] = [];
  let cur = "";
  let inQuote = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      inQuote = !inQuote;
    } else if (ch === "," && !inQuote) {
      cells.push(cur.trim());
      cur = "";
    } else {
      cur += ch;
    }
  }
  cells.push(cur.trim());
  return cells;
}

function parseCsv(text: string): { headers: string[]; rows: Record<string, string>[] } {
  const lines = text.trim().split("\n");
  if (lines.length === 0) return { headers: [], rows: [] };
  const headers = parseCsvLine(lines[0]);
  const rows = lines.slice(1).filter((l) => l.trim()).map((line) => {
    const vals = parseCsvLine(line);
    const obj: Record<string, string> = {};
    headers.forEach((h, i) => {
      obj[h] = vals[i] ?? "";
    });
    return obj;
  });
  return { headers, rows };
}

function TimeAgo({ iso }: { iso: string }) {
  if (!iso) return <span>-</span>;
  return <span>{new Date(iso).toLocaleString()}</span>;
}

// ── CSV 表格可视化组件 ──
function CsvTableView({ csvText }: { csvText: string }) {
  const [keyword, setKeyword] = useState("");
  const [pagination, setPagination] = useState({ current: 1, pageSize: 50 });

  const { headers, rows } = useMemo(() => parseCsv(csvText), [csvText]);

  const filteredRows = useMemo(() => {
    if (!keyword.trim()) return rows;
    const kw = keyword.trim().toLowerCase();
    return rows.filter((row) =>
      headers.some((h) => String(row[h] ?? "").toLowerCase().includes(kw))
    );
  }, [rows, headers, keyword]);

  const columns = useMemo(() => {
    const wideCols = new Set(["描述", "步骤描述", "预期结果"]);
    return headers.map((h) => ({
      colKey: h,
      title: h,
      ellipsis: true,
      width: wideCols.has(h) ? 240 : h === "案例路径" ? 180 : 100,
    }));
  }, [headers]);

  // 分页数据的 key 使用全局偏移，确保翻页后 key 唯一
  const tableData = useMemo(() => {
    const start = (pagination.current - 1) * pagination.pageSize;
    const page = filteredRows.slice(start, start + pagination.pageSize);
    return page.map((row, idx) => ({ ...row, _key: start + idx }));
  }, [filteredRows, pagination]);

  // 切换关键字时重置到第一页
  const handleKeywordChange = (val: string) => {
    setKeyword(val);
    setPagination((prev) => ({ ...prev, current: 1 }));
  };

  const handlePageChange = (pageInfo: { current: number; pageSize: number }) => {
    setPagination({ current: pageInfo.current, pageSize: pageInfo.pageSize });
  };

  if (headers.length === 0) {
    return <div style={{ padding: 24, textAlign: "center", color: "#8a8f99" }}>暂无数据</div>;
  }

  return (
    <Space direction="vertical" size="medium" style={{ width: "100%" }}>
      <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <Input
          value={keyword}
          onChange={handleKeywordChange}
          placeholder="输入关键字筛选..."
          prefixIcon={<SearchIcon />}
          clearable
          style={{ width: 320 }}
        />
        <span style={{ fontSize: 13, color: "#8a8f99" }}>
          共 {filteredRows.length} 条
          {keyword.trim() ? `（共 ${rows.length} 条）` : ""}
        </span>
      </div>
      <Table
        data={tableData}
        columns={columns}
        rowKey="_key"
        bordered
        stripe
        hover
        maxHeight={520}
        empty="无匹配结果"
        pagination={{
          current: pagination.current,
          pageSize: pagination.pageSize,
          total: filteredRows.length,
          showJumper: true,
          pageSizeOptions: [20, 50, 100],
          onChange: handlePageChange,
        }}
      />
    </Space>
  );
}

export default function TaskDetailPage() {
  const { taskId } = useParams<{ taskId: string }>();
  const navigate = useNavigate();
  const [task, setTask] = useState<TaskInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [retryCount, setRetryCount] = useState(0);

  const handleRetry = async () => {
    if (!taskId) return;
    setRetrying(true);
    try {
      await retryTask(taskId);
      setRetryCount((c) => c + 1);
    } catch {
      // 错误由后端返回，task 状态会保持
    } finally {
      setRetrying(false);
    }
  };

  const handleCancel = async () => {
    if (!taskId) return;
    setCancelling(true);
    try {
      await cancelTask(taskId);
    } catch {
      // 错误由后端返回
    } finally {
      setCancelling(false);
    }
  };

  const handleDownload = async () => {
    if (!taskId || !task) return;
    setDownloading(true);
    try {
      await downloadReport(taskId, task.output_format);
    } catch {
      // ignore
    } finally {
      setDownloading(false);
    }
  };

  useEffect(() => {
    if (!taskId) return;
    let ws: WebSocket | null = null;
    let unmounted = false;

    const init = async () => {
      const initial = await getTask(taskId).catch(() => null as TaskInfo | null);
      if (unmounted) return;
      if (initial) {
        setTask(initial);
        setLoading(false);
      } else {
        setLoading(false);
        return;
      }
      if (["done", "failed", "cancelled"].includes(initial.status)) return;

      ws = new WebSocket(getWsUrl(taskId));
      ws.onmessage = (e) => {
        if (unmounted) return;
        const updated: TaskInfo = JSON.parse(e.data);
        if (updated.error) return;
        setTask((prev) => (prev ? { ...prev, ...updated } : updated));
      };
      ws.onerror = () => ws?.close();
    };

    init();
    return () => {
      unmounted = true;
      ws?.close();
    };
  }, [taskId, retryCount]);

  if (loading) {
    return <div style={{ textAlign: "center", padding: 80 }}><Loading text="加载任务..." size="large" /></div>;
  }
  if (!task) {
    return (
      <Card title="任务不存在" bordered>
        <p>未找到任务 {taskId}</p>
        <Button icon={<ArrowLeftIcon />} onClick={() => navigate("/")}>返回列表</Button>
      </Card>
    );
  }

  const statusInfo = STATUS_MAP[task.status] || { label: task.status, theme: "default" as const };
  const isRunning = !["done", "failed", "cancelled"].includes(task.status);
  const isTerminated = ["done", "failed", "cancelled"].includes(task.status);
  const isCsv = task.output_format === "csv";

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space>
        <Button variant="text" icon={<ArrowLeftIcon />} onClick={() => navigate("/")}>返回列表</Button>
      </Space>

      <Card title={`任务 ${task.id}`} bordered>
        <Descriptions bordered column={3} size="small">
          <Descriptions.DescriptionsItem label="项目">{task.project_name || "-"}</Descriptions.DescriptionsItem>
          <Descriptions.DescriptionsItem label="基准 Commit">{task.base_ref.slice(0, 10)}...</Descriptions.DescriptionsItem>
          <Descriptions.DescriptionsItem label="目标 Commit">{task.head_ref.slice(0, 10)}...</Descriptions.DescriptionsItem>
          <Descriptions.DescriptionsItem label="输出格式">
            <Tag size="small">{FMT_MAP[task.output_format] || task.output_format}</Tag>
          </Descriptions.DescriptionsItem>
          <Descriptions.DescriptionsItem label="状态">
            <Tag theme={statusInfo.theme} variant="light">{statusInfo.label}</Tag>
          </Descriptions.DescriptionsItem>
          <Descriptions.DescriptionsItem label="进度">
            <Space>
              <span>{task.chunks_done}/{task.chunks_total}</span>
              <Progress percentage={task.progress || 0} size="small" style={{ width: 100 }} />
            </Space>
          </Descriptions.DescriptionsItem>
          <Descriptions.DescriptionsItem label="当前步骤" span={2}>{task.current_step}</Descriptions.DescriptionsItem>
          <Descriptions.DescriptionsItem label="创建时间"><TimeAgo iso={task.created_at} /></Descriptions.DescriptionsItem>
          <Descriptions.DescriptionsItem label="更新时间" span={2}><TimeAgo iso={task.updated_at} /></Descriptions.DescriptionsItem>
        </Descriptions>

        {isRunning && (
          <div style={{ marginTop: 16, textAlign: "center" }}>
            <Progress percentage={task.progress || 0} strokeWidth={16}
              status={PROGRESS_STATUS[task.status]} label={`${task.progress}%`} />
            <p style={{ marginTop: 8, color: "#8a8f99" }}>{task.current_step}</p>
            <div style={{ marginTop: 12 }}>
              <Button
                theme="danger"
                variant="outline"
                icon={<CloseCircleIcon />}
                loading={cancelling}
                onClick={handleCancel}
              >
                取消任务
              </Button>
            </div>
          </div>
        )}

        {task.status === "cancelled" && (
          <div style={{ marginTop: 16, padding: 16, background: "#f5f5f5", borderRadius: 6, color: "#666", display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
            <span>任务已被用户取消</span>
            <Button
              theme="primary"
              variant="outline"
              icon={<RefreshIcon />}
              loading={retrying}
              onClick={handleRetry}
            >
              重新运行
            </Button>
          </div>
        )}

        {task.error && (
          <div style={{ marginTop: 16, padding: 16, background: "#fff0ed", borderRadius: 6, color: "#d54941", display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
            <span><strong>错误：</strong>{task.error}</span>
            <Button
              theme="warning"
              variant="outline"
              icon={<RefreshIcon />}
              loading={retrying}
              onClick={handleRetry}
            >
              重试
            </Button>
          </div>
        )}
      </Card>

      {task.status === "done" && task.report && (
        <>
          <Divider />
          <Card
            title={`测试${isCsv ? "用例" : "要点"}报告`}
            bordered
            actions={
              <Space>
                <Button variant="outline" icon={<RefreshIcon />} loading={retrying} onClick={handleRetry}>重试</Button>
                <Button theme="primary" icon={<DownloadIcon />}
                  loading={downloading}
                  onClick={handleDownload}>
                  下载 {isCsv ? "CSV" : "报告"}
                </Button>
              </Space>
            }
          >
            {isCsv ? (
              <CsvTableView csvText={task.report} />
            ) : (
              <div className="markdown-body">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{task.report}</ReactMarkdown>
              </div>
            )}
          </Card>
        </>
      )}
    </Space>
  );
}
