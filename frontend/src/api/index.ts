import axios from "axios";
import { getToken, clearAuth } from "../components/AuthGuard";

const api = axios.create({ baseURL: "/api", timeout: 30000 });

// 请求拦截：自动附加 JWT
api.interceptors.request.use((config) => {
  const token = getToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// 响应拦截：401 自动跳登录
api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401) {
      clearAuth();
      window.location.href = "/login";
    }
    return Promise.reject(err);
  }
);

// ── Auth ──────────────────────────────────────────

export interface LoginResponse {
  username: string;
  token: string;
  expires_in_days: number;
  is_admin: boolean;
}

export async function login(username: string, password: string): Promise<LoginResponse> {
  const { data } = await axios.post("/api/auth/login", { username, password });
  return data;
}

// ── Repos ─────────────────────────────────────────

export interface ProjectInfo {
  name: string;
  path: string;
}

export interface CommitInfo {
  hash: string;
  short_hash: string;
  message: string;
  author: string;
  date: string;
}

export async function listProjects(): Promise<ProjectInfo[]> {
  const { data } = await api.get("/repos");
  return data;
}

export async function listCommits(
  projectName: string,
  limit = 50,
  branch = "",
  since = "",
  until = ""
): Promise<CommitInfo[]> {
  const params: Record<string, string | number | undefined> = { limit, branch: branch || undefined };
  if (since) params.since = since;
  if (until) params.until = until;
  const { data } = await api.get(`/repos/${encodeURIComponent(projectName)}/commits`, { params });
  return data;
}

export async function listBranches(projectName: string): Promise<string[]> {
  const { data } = await api.get(`/repos/${encodeURIComponent(projectName)}/branches`);
  return data;
}

export async function remoteBranches(gitUrl: string): Promise<string[]> {
  const { data } = await api.post("/repos/remote-branches", { url: gitUrl });
  return data;
}

export async function cloneRepo(gitUrl: string, branch: string): Promise<ProjectInfo> {
  const timeout = 300_000; // 5 分钟超时
  const { data } = await api.post("/repos/clone", { url: gitUrl, branch }, { timeout });
  return data.repo;
}

// ── Tasks ─────────────────────────────────────────

export interface TaskInfo {
  id: string;
  user_id: string;
  username: string;
  base_ref: string;
  head_ref: string;
  repo_path: string;
  project_name: string;
  diff_mode: string;
  output_format: string;
  max_chunks: number;
  workers: number;
  status: string;
  progress: number;
  chunks_total: number;
  chunks_done: number;
  current_step: string;
  diff_summary: string;
  report: string | null;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface CreateTaskParams {
  base_ref: string;
  head_ref: string;
  repo_path: string;
  project_name: string;
  format: string;
  diff_mode: string;
  max_chunks: number;
  workers: number;
}

export async function createTask(params: CreateTaskParams): Promise<TaskInfo> {
  const { data } = await api.post("/tasks", null, { params });
  return data;
}

export async function listTasks(): Promise<TaskInfo[]> {
  const { data } = await api.get("/tasks");
  return data;
}

export async function getTask(taskId: string): Promise<TaskInfo> {
  const { data } = await api.get(`/tasks/${taskId}`);
  return data;
}

export async function retryTask(taskId: string): Promise<TaskInfo> {
  const { data } = await api.post(`/tasks/${taskId}/retry`);
  return data;
}

export async function cancelTask(taskId: string): Promise<TaskInfo> {
  const { data } = await api.post(`/tasks/${taskId}/cancel`);
  return data;
}

export function getReportUrl(taskId: string): string {
  return `/api/tasks/${taskId}/report`;
}

export async function downloadReport(taskId: string, format: string): Promise<void> {
  const resp = await api.get(`/tasks/${taskId}/report`, { responseType: "blob" });
  const disposition = resp.headers["content-disposition"] || "";
  const match = disposition.match(/filename="?(.+?)"?$/);
  const fallback = `test-points-${taskId}.${format === "csv" ? "csv" : "md"}`;
  const filename = match ? match[1] : fallback;

  const url = URL.createObjectURL(resp.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export function getWsUrl(taskId: string): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/tasks/${taskId}?token=${getToken() || ""}`;
}

// ── Config ────────────────────────────────────────

export interface AppConfig {
  projects_root: string;
}

export async function fetchConfig(): Promise<AppConfig> {
  const { data } = await api.get("/config");
  return data;
}

export async function updateConfig(updates: Partial<AppConfig>): Promise<AppConfig> {
  const { data } = await api.put("/config", updates);
  return data.config || data;
}

// ── Auth extra ────────────────────────────────────

export async function register(
  username: string,
  password: string
): Promise<LoginResponse> {
  const { data } = await axios.post("/api/auth/register", { username, password });
  return data;
}

export async function resetPassword(oldPassword: string, newPassword: string): Promise<void> {
  await api.put("/auth/reset-password", { old_password: oldPassword, new_password: newPassword });
}
