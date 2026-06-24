import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button, Input, MessagePlugin, Tabs } from "tdesign-react";
import type { InputRef } from "tdesign-react";
import { LockOnIcon, UserIcon, GitBranchIcon } from "tdesign-icons-react";
import axios from "axios";
import { setAuth } from "../components/AuthGuard";
import { register as registerApi } from "../api";

export default function LoginPage() {
  const navigate = useNavigate();
  const [tab, setTab] = useState("login");
  const [loading, setLoading] = useState(false);

  // ── 登录字段 ──
  const loginUserRef = useRef<InputRef>(null);
  const loginPwdRef = useRef<InputRef>(null);

  // ── 注册字段 ──
  const regUserRef = useRef<InputRef>(null);
  const regPwdRef = useRef<InputRef>(null);
  const regPwd2Ref = useRef<InputRef>(null);

  const doLogin = async (username: string, password: string) => {
    if (!username || !password) {
      MessagePlugin.warning("请输入用户名和密码");
      return;
    }
    setLoading(true);
    try {
      const { data } = await axios.post("/api/auth/login", { username, password });
      if (data?.token) {
        setAuth(data.token, username, data.is_admin || false);
        MessagePlugin.success(`欢迎，${username}`);
        navigate("/", { replace: true });
      }
    } catch {
      MessagePlugin.error("用户名或密码错误");
    } finally {
      setLoading(false);
    }
  };

  const handleLogin = () => {
    const username = loginUserRef.current?.inputElement?.value || "";
    const password = loginPwdRef.current?.inputElement?.value || "";
    doLogin(username, password);
  };

  const handleRegister = async () => {
    const username = regUserRef.current?.inputElement?.value || "";
    const password = regPwdRef.current?.inputElement?.value || "";
    const password2 = regPwd2Ref.current?.inputElement?.value || "";

    if (!username || !password) {
      MessagePlugin.warning("请输入用户名和密码");
      return;
    }
    if (password !== password2) {
      MessagePlugin.warning("两次密码输入不一致");
      return;
    }
    if (username.toLowerCase() === "admin") {
      MessagePlugin.warning("不允许使用该用户名");
      return;
    }

    setLoading(true);
    try {
      const data = await registerApi(username, password);
      if (data?.token) {
        setAuth(data.token, username, data.is_admin || false);
        MessagePlugin.success("注册成功，已自动登录");
        navigate("/", { replace: true });
      }
    } catch {
      MessagePlugin.error("注册失败，用户名可能已被占用");
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (_val: string, ctx: { e: React.KeyboardEvent }) => {
    if (ctx.e.key === "Enter") {
      tab === "login" ? handleLogin() : handleRegister();
    }
  };

  const isLogin = tab === "login";

  return (
    <div className="login-wrapper">
      <div className="login-bg">
        <div className="login-bg-circle c1" />
        <div className="login-bg-circle c2" />
        <div className="login-bg-circle c3" />
        <div className="login-bg-dots" />
      </div>

      {/* 左侧品牌区 */}
      <div className="login-brand">
        <div className="login-brand-inner">
          <div className="login-logo">
            <GitBranchIcon size="32" />
          </div>
          <h1 className="login-title">
            Git Diff
            <span className="login-title-accent">测试要点生成器</span>
          </h1>
          <p className="login-subtitle">
            基于 AI 智能分析代码变更，自动生成测试关注点，<br />
            帮助 QA 高效完成代码评审与回归验证。
          </p>
          <div className="login-features">
            <div className="login-feature-item">
              <span className="login-feature-dot" />
              自动扫描 Git 仓库差异
            </div>
            <div className="login-feature-item">
              <span className="login-feature-dot" />
              AI 驱动的测试要点生成
            </div>
            <div className="login-feature-item">
              <span className="login-feature-dot" />
              支持 Markdown / CSV 导出
            </div>
          </div>
        </div>
      </div>

      {/* 右侧表单区 */}
      <div className="login-form-panel">
        <div className="login-card">
          <div className="login-card-header">
            <div className="login-card-icon">
              <LockOnIcon size="22" />
            </div>
            <div>
              <h2 className="login-card-title">{isLogin ? "登录" : "注册"}</h2>
              <p className="login-card-desc">
                {isLogin ? "使用账号密码登录系统" : "创建新账号"}
              </p>
            </div>
          </div>

          <Tabs
            value={tab}
            onChange={(v) => setTab(v as string)}
            style={{ marginBottom: 12 }}
            list={[
              { label: "登录", value: "login" },
              { label: "注册", value: "register" },
            ]}
          />

          {isLogin ? (
            <>
              <div className="login-fields">
                <Input
                  ref={loginUserRef}
                  placeholder="用户名"
                  prefixIcon={<UserIcon />}
                  size="large"
                  onKeydown={handleKeyDown}
                />
                <Input
                  ref={loginPwdRef}
                  type="password"
                  placeholder="密码"
                  prefixIcon={<LockOnIcon />}
                  size="large"
                  onKeydown={handleKeyDown}
                />
              </div>
              <Button
                className="login-submit-btn"
                theme="primary"
                block
                size="large"
                loading={loading}
                onClick={handleLogin}
              >
                登录
              </Button>
              <p className="login-footer-text">登录信息将缓存至浏览器</p>
            </>
          ) : (
            <>
              <div className="login-fields">
                <Input
                  ref={regUserRef}
                  placeholder="用户名"
                  prefixIcon={<UserIcon />}
                  size="large"
                  onKeydown={handleKeyDown}
                />
                <Input
                  ref={regPwdRef}
                  type="password"
                  placeholder="密码"
                  prefixIcon={<LockOnIcon />}
                  size="large"
                  onKeydown={handleKeyDown}
                />
                <Input
                  ref={regPwd2Ref}
                  type="password"
                  placeholder="确认密码"
                  prefixIcon={<LockOnIcon />}
                  size="large"
                  onKeydown={handleKeyDown}
                />
              </div>
              <Button
                className="login-submit-btn"
                theme="primary"
                block
                size="large"
                loading={loading}
                onClick={handleRegister}
              >
                注册
              </Button>
              <p className="login-footer-text">注册成功后将自动登录</p>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
