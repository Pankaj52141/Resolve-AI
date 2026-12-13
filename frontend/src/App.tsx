import React, { useCallback, useEffect, useState } from "react";
import { api, getToken, setToken } from "./api";
import { CaseDetail } from "./components/CaseDetail";
import { CasesView } from "./components/CasesView";
import { EvalsView } from "./components/EvalsView";
import { KnowledgeView } from "./components/KnowledgeView";
import { ObservabilityView } from "./components/ObservabilityView";
import { SandboxView } from "./components/SandboxView";
import { NavTab, Sidebar } from "./components/Sidebar";
import { TicketsView } from "./components/TicketsView";
import {
  CaseDetailData,
  CaseSummary,
  KnowledgeItem,
  NotificationItem,
  ScenarioSpec,
  TicketItem,
  User,
} from "./types";

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [demoUsers, setDemoUsers] = useState<User[]>([]);
  const [demoPassword, setDemoPassword] = useState<string>("demo123");
  const [allUsers, setAllUsers] = useState<User[]>([]);
  const [emailInput, setEmailInput] = useState("priya@collectpro.io");
  const [pwInput, setPwInput] = useState("demo123");
  const [authError, setAuthError] = useState("");
  const [authLoading, setAuthLoading] = useState(false);
  const [authSlow, setAuthSlow] = useState(false);
  const [bootLoading, setBootLoading] = useState(true);
  const [bannerError, setBannerError] = useState("");
  const [llmConfigured, setLlmConfigured] = useState(false);

  const [tab, setTab] = useState<NavTab>("cases");
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [scenarios, setScenarios] = useState<ScenarioSpec[]>([]);
  const [selectedCaseId, setSelectedCaseId] = useState<number | null>(null);
  const [caseDetail, setCaseDetail] = useState<CaseDetailData | null>(null);

  const [statusFilter, setStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [searchQ, setSearchQ] = useState("");

  const [tickets, setTickets] = useState<TicketItem[]>([]);
  const [kbItems, setKbItems] = useState<KnowledgeItem[]>([]);
  const [kbQuery, setKbQuery] = useState("");
  const [kbKind, setKbKind] = useState("");
  const [obsData, setObsData] = useState<any>(null);
  const [evalCases, setEvalCases] = useState<any[]>([]);
  const [evalRuns, setEvalRuns] = useState<any[]>([]);
  const [sandboxStatus, setSandboxStatus] = useState<any>(null);

  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [showNotifs, setShowNotifs] = useState(false);

  const loadBootstrap = useCallback(async () => {
    setBootLoading(true);
    try {
      const [h, du] = await Promise.all([api.health(), api.demoUsers()]);
      setLlmConfigured(Boolean(h.llm_configured));
      setDemoUsers(du.users || []);
      if (du.demo_password) setDemoPassword(du.demo_password);
      if (getToken()) {
        const me = await api.me();
        setUser(me);
      }
    } catch {
      setToken(null);
      setUser(null);
    } finally {
      setBootLoading(false);
    }
  }, []);

  useEffect(() => {
    loadBootstrap();
  }, [loadBootstrap]);

  const refreshCases = useCallback(async () => {
    if (!user) return;
    const res = await api.cases({ status: statusFilter, category: categoryFilter, q: searchQ });
    setCases(res.cases || []);
  }, [user, statusFilter, categoryFilter, searchQ]);

  const refreshCaseDetail = useCallback(async () => {
    if (!user || !selectedCaseId) return;
    const res = await api.caseDetail(selectedCaseId);
    setCaseDetail(res);
  }, [user, selectedCaseId]);

  const refreshNotifs = useCallback(async () => {
    if (!user) return;
    const res = await api.notifications();
    setNotifications(res.notifications || []);
    setUnreadCount(res.unread || 0);
  }, [user]);

  useEffect(() => {
    if (!user) return;
    api.scenarios().then((r) => setScenarios(r.scenarios || [])).catch(() => {});
    api.users().then((r) => setAllUsers(r.users || [])).catch(() => {});
    refreshNotifs().catch(() => {});
  }, [user, refreshNotifs]);

  useEffect(() => {
    if (!user) return;
    if (tab === "cases") refreshCases().catch((e) => setBannerError(e.message));
    if (tab === "tickets") api.tickets().then((r) => setTickets(r.tickets || [])).catch((e) => setBannerError(e.message));
    if (tab === "knowledge") api.knowledge({ q: kbQuery, kind: kbKind }).then((r) => setKbItems(r.items || [])).catch((e) => setBannerError(e.message));
    if (tab === "observability") api.observability().then(setObsData).catch((e) => setBannerError(e.message));
    if (tab === "evals") {
      api.evalCases().then((r) => setEvalCases(r.cases || [])).catch(() => {});
      api.evalRuns().then((r) => setEvalRuns(r.runs || [])).catch(() => {});
    }
    if (tab === "sandbox") api.sandboxStatus().then(setSandboxStatus).catch((e) => setBannerError(e.message));
  }, [user, tab, refreshCases, kbQuery, kbKind]);

  useEffect(() => {
    if (selectedCaseId) refreshCaseDetail().catch((e) => setBannerError(e.message));
  }, [selectedCaseId, refreshCaseDetail]);

  // Poll while an agent run is active in the currently open case
  useEffect(() => {
    if (!caseDetail?.case.agent_running) return;
    const t = setInterval(() => {
      refreshCaseDetail().catch(() => {});
      refreshCases().catch(() => {});
      refreshNotifs().catch(() => {});
    }, 1800);
    return () => clearInterval(t);
  }, [caseDetail?.case.agent_running, refreshCaseDetail, refreshCases, refreshNotifs]);

  const handleLogin = async (email: string, password: string) => {
    setAuthError("");
    setAuthLoading(true);
    setAuthSlow(false);
    const slowTimer = window.setTimeout(() => setAuthSlow(true), 3500);
    try {
      const res = await api.login(email, password);
      setToken(res.token);
      setUser(res.user);
      setSelectedCaseId(null);
      setCaseDetail(null);
    } catch (err: any) {
      setAuthError(err.message || "Sign-in failed");
    } finally {
      window.clearTimeout(slowTimer);
      setAuthLoading(false);
      setAuthSlow(false);
    }
  };

  const switchPersona = async (email: string) => {
    await handleLogin(email, demoPassword);
  };

  const logout = () => {
    setToken(null);
    setUser(null);
    setSelectedCaseId(null);
    setCaseDetail(null);
  };

  if (!user) {
    return (
      <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 20 }}>
        <div className="card" style={{ maxWidth: 460, width: "100%", padding: 24 }}>
          <h2 style={{ marginTop: 0, marginBottom: 4 }}>ResolveAI</h2>
          <div style={{ color: "var(--text-soft)", marginBottom: 16 }}>
            Autonomous Product &amp; Engineering Agent Platform
          </div>
          {authError && <div className="alert alert-danger" style={{ marginBottom: 12 }}>{authError}</div>}
          {authLoading && (
            <div
              className="alert alert-info"
              role="status"
              aria-live="polite"
              style={{ marginBottom: 12, display: "flex", alignItems: "center", gap: 10 }}
            >
              <span className="spinner" />
              <div>
                <div style={{ fontWeight: 600 }}>Signing in &amp; connecting to server...</div>
                {authSlow && (
                  <div style={{ fontSize: 12, marginTop: 2 }}>
                    Server is waking up from idle (free tier cold start can take ~30–50s). Please wait...
                  </div>
                )}
              </div>
            </div>
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleLogin(emailInput, pwInput);
            }}
            style={{ display: "flex", flexDirection: "column", gap: 10 }}
          >
            <input
              className="input"
              type="email"
              required
              disabled={authLoading}
              value={emailInput}
              onChange={(e) => setEmailInput(e.target.value)}
              placeholder="Email"
            />
            <input
              className="input"
              type="password"
              required
              disabled={authLoading}
              value={pwInput}
              onChange={(e) => setPwInput(e.target.value)}
              placeholder="Password"
            />
            <button
              type="submit"
              className="btn btn-primary"
              disabled={authLoading}
              style={{ justifyContent: "center" }}
            >
              {authLoading ? (
                <>
                  <span className="spinner spinner-light" /> Signing in...
                </>
              ) : (
                "Sign In"
              )}
            </button>
          </form>

          {bootLoading && demoUsers.length === 0 && !authLoading && (
            <div
              style={{
                marginTop: 16,
                display: "flex",
                alignItems: "center",
                gap: 8,
                fontSize: 12,
                color: "var(--text-soft)",
              }}
            >
              <span className="spinner" /> Connecting to server &amp; loading demo accounts...
            </div>
          )}

          {demoUsers.length > 0 && (
            <div style={{ marginTop: 18, borderTop: "1px solid var(--border)", paddingTop: 14 }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text-soft)", marginBottom: 8 }}>
                Quick Demo Persona Sign-In (password: {demoPassword})
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                {demoUsers.map((du) => (
                  <button
                    key={du.id}
                    className="btn btn-sm"
                    disabled={authLoading}
                    onClick={() => handleLogin(du.email, demoPassword)}
                  >
                    {du.name} ({du.role})
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="layout">
      <Sidebar
        activeTab={tab}
        setActiveTab={(t) => {
          setTab(t);
          setSelectedCaseId(null);
          setCaseDetail(null);
        }}
        user={user}
        demoUsers={demoUsers}
        onSwitchPersona={switchPersona}
        onLogout={logout}
        notifications={notifications}
        unreadCount={unreadCount}
        onOpenNotifications={() => setShowNotifs(true)}
      />

      <div className="main">
        <header className="topbar">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span className={`badge ${llmConfigured ? "badge-success" : "badge-warn"}`}>
              {llmConfigured ? "Gemini Connected" : "GEMINI_API_KEY Not Set (Deterministic/Eval Ready)"}
            </span>
            {authLoading && (
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, color: "var(--primary)" }}>
                <span className="spinner" /> Switching persona...
              </span>
            )}
          </div>
          <div style={{ fontSize: 12, color: "var(--text-soft)" }}>
            Role: <strong>{user.role}</strong> • Sandbox: CollectPro v2.7.1
          </div>
        </header>

        <div className="content">
          {bannerError && (
            <div className="alert alert-danger" style={{ marginBottom: 14, display: "flex", justifyContent: "space-between" }}>
              <span>{bannerError}</span>
              <button className="btn btn-sm" onClick={() => setBannerError("")}>Dismiss</button>
            </div>
          )}

          {tab === "cases" && selectedCaseId && caseDetail ? (
            <CaseDetail
              data={caseDetail}
              user={user}
              allUsers={allUsers}
              onBack={() => {
                setSelectedCaseId(null);
                setCaseDetail(null);
                refreshCases();
              }}
              onRefresh={refreshCaseDetail}
              onError={setBannerError}
            />
          ) : tab === "cases" ? (
            <CasesView
              cases={cases}
              scenarios={scenarios}
              user={user}
              onSelectCase={(id) => setSelectedCaseId(id)}
              onCreateCase={async (payload) => {
                const res = await api.createCase(payload);
                await refreshCases();
                setSelectedCaseId(res.case.id);
              }}
              onSwitchPersona={switchPersona}
              statusFilter={statusFilter}
              setStatusFilter={setStatusFilter}
              categoryFilter={categoryFilter}
              setCategoryFilter={setCategoryFilter}
              searchQ={searchQ}
              setSearchQ={setSearchQ}
            />
          ) : null}

          {tab === "tickets" && (
            <TicketsView
              tickets={tickets}
              user={user}
              onOpenCase={(cid) => {
                setTab("cases");
                setSelectedCaseId(cid);
              }}
              onUpdateTicket={async (id, payload) => {
                await api.updateTicket(id, payload);
                const r = await api.tickets();
                setTickets(r.tickets || []);
              }}
            />
          )}

          {tab === "knowledge" && (
            <KnowledgeView
              items={kbItems}
              user={user}
              query={kbQuery}
              setQuery={setKbQuery}
              kindFilter={kbKind}
              setKindFilter={setKbKind}
              onCreate={async (payload) => {
                await api.createKnowledge(payload);
                const r = await api.knowledge({ q: kbQuery, kind: kbKind });
                setKbItems(r.items || []);
              }}
              onMarkOutdated={async (id) => {
                await api.updateKnowledge(id, { status: "outdated" });
                const r = await api.knowledge({ q: kbQuery, kind: kbKind });
                setKbItems(r.items || []);
              }}
            />
          )}

          {tab === "observability" && (
            <ObservabilityView
              data={obsData}
              onRefresh={async () => setObsData(await api.observability())}
              onRunFollowups={async () => {
                await api.runFollowups(true);
                setObsData(await api.observability());
                refreshNotifs();
              }}
            />
          )}

          {tab === "evals" && (
            <EvalsView
              cases={evalCases}
              runs={evalRuns}
              user={user}
              llmConfigured={llmConfigured}
              onRunEval={async (mode) => {
                await api.runEval(mode);
                const r = await api.evalRuns();
                setEvalRuns(r.runs || []);
              }}
            />
          )}

          {tab === "sandbox" && (
            <SandboxView
              status={sandboxStatus}
              user={user}
              onPatchSetting={async (patch) => {
                await api.patchSettings(patch);
                setSandboxStatus(await api.sandboxStatus());
              }}
              onResetSandbox={async () => {
                await api.resetSandbox();
                setSandboxStatus(await api.sandboxStatus());
              }}
            />
          )}
        </div>
      </div>

      {showNotifs && (
        <div className="modal-backdrop" onClick={() => setShowNotifs(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 520 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h3 style={{ margin: 0 }}>Notifications</h3>
              <button
                className="btn btn-sm"
                onClick={async () => {
                  await api.markNotificationsRead();
                  await refreshNotifs();
                }}
              >
                Mark All Read
              </button>
            </div>
            {notifications.length === 0 ? (
              <div style={{ color: "var(--text-soft)" }}>No notifications yet.</div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {notifications.map((n) => (
                  <div
                    key={n.id}
                    className={n.read ? "card" : "alert alert-info"}
                    style={{ padding: 10, cursor: n.case_id ? "pointer" : "default" }}
                    onClick={() => {
                      if (n.case_id) {
                        setTab("cases");
                        setSelectedCaseId(n.case_id);
                        setShowNotifs(false);
                      }
                    }}
                  >
                    <div style={{ fontSize: 11, opacity: 0.75 }}>
                      [{n.kind}] {new Date(n.created_at + "Z").toLocaleString()}
                    </div>
                    <div>{n.message}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
export default App;
