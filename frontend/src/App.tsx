import { useState, useCallback, useRef } from "react";
import { Routes, Route, useLocation, useNavigate } from "react-router-dom";
import { Button, Space, Dialog, Input, MessagePlugin } from "tdesign-react";
import type { InputRef } from "tdesign-react";
import { LogoutIcon, SettingIcon, LockOnIcon } from "tdesign-icons-react";
import AuthGuard, { clearAuth, getUsername } from "./components/AuthGuard";
import LoginPage from "./pages/LoginPage";
import TasksPage from "./pages/TasksPage";
import TaskDetailPage from "./pages/TaskDetailPage";
import { fetchConfig, updateConfig, resetPassword } from "./api";

function Header() {
  const navigate = useNavigate();
  const username = getUsername();
  const [settingsVisible, setSettingsVisible] = useState(false);
  const [projectsRoot, setProjectsRoot] = useState("");
  const [saving, setSaving] = useState(false);

  // ── 重置密码 ──
  const [pwdVisible, setPwdVisible] = useState(false);
  const [pwdSaving, setPwdSaving] = useState(false);
  const oldPwdRef = useRef<InputRef>(null);
  const newPwdRef = useRef<InputRef>(null);
  const newPwd2Ref = useRef<InputRef>(null);

  const handleLogout = () => {
    clearAuth();
    navigate("/login", { replace: true });
  };

  const openSettings = useCallback(async () => {
    setSettingsVisible(true);
    try {
      const cfg = await fetchConfig();
      setProjectsRoot(cfg.projects_root || "");
    } catch {
      setProjectsRoot("");
    }
  }, []);

  const handleSaveSettings = async () => {
    if (!projectsRoot.trim()) {
      MessagePlugin.warning("请输入项目目录路径");
      return;
    }
    setSaving(true);
    try {
      await updateConfig({ projects_root: projectsRoot.trim() });
      MessagePlugin.success("已更新，请刷新页面加载最新项目列表");
      setSettingsVisible(false);
    } catch {
      MessagePlugin.error("保存失败");
    } finally {
      setSaving(false);
    }
  };

  const handleResetPassword = async () => {
    const oldPwd = oldPwdRef.current?.inputElement?.value || "";
    const newPwd = newPwdRef.current?.inputElement?.value || "";
    const newPwd2 = newPwd2Ref.current?.inputElement?.value || "";

    if (!oldPwd || !newPwd) {
      MessagePlugin.warning("请填写完整信息");
      return;
    }
    if (newPwd !== newPwd2) {
      MessagePlugin.warning("两次新密码输入不一致");
      return;
    }

    setPwdSaving(true);
    try {
      await resetPassword(oldPwd, newPwd);
      MessagePlugin.success("密码已更新，请重新登录");
      setPwdVisible(false);
      handleLogout();
    } catch {
      MessagePlugin.error("原密码错误");
    } finally {
      setPwdSaving(false);
    }
  };

  return (
    <>
      <header className="app-header">
        <span className="header-icon">🧪</span>
        <h1 style={{ flex: 1 }}>Git Diff 测试要点生成器</h1>
        <Space size="small">
          <span style={{ color: "rgba(255,255,255,0.85)", fontSize: 13 }}>
            {username}
          </span>
          <Button
            variant="text"
            theme="default"
            size="small"
            icon={<LockOnIcon />}
            onClick={() => setPwdVisible(true)}
            style={{ color: "rgba(255,255,255,0.7)" }}
          >
            重置密码
          </Button>
          <Button
            variant="text"
            theme="default"
            size="small"
            icon={<SettingIcon />}
            onClick={openSettings}
            style={{ color: "rgba(255,255,255,0.7)" }}
          >
            设置
          </Button>
          <Button
            variant="text"
            theme="default"
            size="small"
            icon={<LogoutIcon />}
            onClick={handleLogout}
            style={{ color: "rgba(255,255,255,0.7)" }}
          >
            退出
          </Button>
        </Space>
      </header>

      {/* 重置密码弹窗 */}
      <Dialog
        header="重置密码"
        visible={pwdVisible}
        onClose={() => setPwdVisible(false)}
        onConfirm={handleResetPassword}
        confirmBtn={{ content: "确认修改", loading: pwdSaving }}
        cancelBtn="取消"
        width={400}
      >
        <div style={{ display: "flex", flexDirection: "column", gap: 12, paddingTop: 8 }}>
          <Input
            ref={oldPwdRef}
            type="password"
            placeholder="原密码"
            prefixIcon={<LockOnIcon />}
            size="large"
          />
          <Input
            ref={newPwdRef}
            type="password"
            placeholder="新密码"
            prefixIcon={<LockOnIcon />}
            size="large"
          />
          <Input
            ref={newPwd2Ref}
            type="password"
            placeholder="确认新密码"
            prefixIcon={<LockOnIcon />}
            size="large"
          />
        </div>
      </Dialog>

      {/* 系统设置弹窗 */}
      <Dialog
        header="系统设置"
        visible={settingsVisible}
        onClose={() => setSettingsVisible(false)}
        onConfirm={handleSaveSettings}
        confirmBtn={{ content: "保存", loading: saving }}
        cancelBtn="取消"
        width={480}
      >
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div>
            <div style={{ fontSize: 13, fontWeight: 600, color: "#4e5565", marginBottom: 6 }}>
              Git 项目根目录
            </div>
            <Input
              value={projectsRoot}
              onChange={(val) => setProjectsRoot(val as string)}
              placeholder="例：/Users/liujia/projects"
              size="large"
              clearable
            />
            <p style={{ fontSize: 12, color: "#8a8f99", marginTop: 6 }}>
              系统将扫描该目录下所有包含 .git 的文件夹，作为可选项目列表。
            </p>
          </div>
        </div>
      </Dialog>
    </>
  );
}

function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <Header />
      <div className="container">{children}</div>
    </>
  );
}

export default function App() {
  const location = useLocation();
  const isLoginPage = location.pathname === "/login";

  if (isLoginPage) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
      </Routes>
    );
  }

  return (
    <AuthGuard>
      <AppLayout>
        <Routes>
          <Route path="/" element={<TasksPage />} />
          <Route path="/task/:taskId" element={<TaskDetailPage />} />
          <Route path="/login" element={<LoginPage />} />
        </Routes>
      </AppLayout>
    </AuthGuard>
  );
}
