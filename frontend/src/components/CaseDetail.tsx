import React, { useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  GitPullRequest,
  RefreshCw,
  Send,
  ThumbsDown,
  ThumbsUp,
  UserPlus,
  Wrench,
} from "lucide-react";
import { api } from "../api";
import { CaseDetailData, User } from "../types";
import { statusBadgeClass } from "./CasesView";

interface Props {
  data: CaseDetailData;
  user: User;
  allUsers: User[];
  onBack: () => void;
  onRefresh: () => Promise<void>;
  onError: (msg: string) => void;
}

const DiffView: React.FC<{ diff: string }> = ({ diff }) => {
  if (!diff) return <div style={{ color: "var(--text-soft)" }}>No diff recorded.</div>;
  return (
    <div className="diff-box">
      {diff.split("\n").map((line, i) => {
        const cls = line.startsWith("+") && !line.startsWith("+++")
          ? "diff-add"
          : line.startsWith("-") && !line.startsWith("---")
          ? "diff-del"
          : line.startsWith("@@")
          ? "diff-hunk"
          : "";
        return (
          <div key={i} className={cls}>
            {line}
          </div>
        );
      })}
    </div>
  );
};

export const CaseDetail: React.FC<Props> = ({
  data,
  user,
  allUsers,
  onBack,
  onRefresh,
  onError,
}) => {
  const c = data.case;
  const [tab, setTab] = useState<"overview" | "investigation" | "prd" | "prs" | "audit">("overview");
  const [reply, setReply] = useState("");
  const [sending, setSending] = useState(false);

  // Modals / inline controls
  const [showOverride, setShowOverride] = useState(false);
  const [ovCat, setOvCat] = useState(c.category || "config_operational");
  const [ovRat, setOvRat] = useState("");

  const [showInvite, setShowInvite] = useState(false);
  const [inviteEmail, setInviteEmail] = useState(allUsers[0]?.email || "");

  const [fbMsgId, setFbMsgId] = useState<number | null>(null);
  const [fbCorrection, setFbCorrection] = useState("");

  const [conflictText, setConflictText] = useState<Record<number, string>>({});
  const [approvalComment, setApprovalComment] = useState<Record<number, string>>({});
  const [prComment, setPrComment] = useState<Record<number, string>>({});
  const [reopenReason, setReopenReason] = useState("");
  const [showReopenBox, setShowReopenBox] = useState(false);

  const [editingPrd, setEditingPrd] = useState(false);
  const [prdJson, setPrdJson] = useState("");

  const canOverride = ["pm", "engineer", "admin"].includes(user.role);
  const canPrReview = ["engineer", "admin"].includes(user.role);
  const canConflict = ["pm", "admin"].includes(user.role);
  const canPrdEdit = ["pm", "admin"].includes(user.role);
  const canValidate = user.id === c.requester_id || user.role === "admin";
  const canTicketUpdate = ["engineer", "pm", "admin"].includes(user.role);

  const wrap = async (fn: () => Promise<any>) => {
    try {
      await fn();
      await onRefresh();
    } catch (err: any) {
      onError(err?.message || "Action failed");
    }
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reply.trim()) return;
    setSending(true);
    try {
      await api.postMessage(c.id, reply.trim());
      setReply("");
      await onRefresh();
    } catch (err: any) {
      onError(err?.message || "Failed to send message");
    } finally {
      setSending(false);
    }
  };

  const runsById: Record<number, typeof data.tool_calls> = {};
  for (const tc of data.tool_calls) {
    if (tc.run_id) {
      runsById[tc.run_id] = runsById[tc.run_id] || [];
      runsById[tc.run_id].push(tc);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {/* Header */}
      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <button className="btn btn-sm" onClick={onBack}>
            <ArrowLeft size={14} /> All Cases
          </button>
          <span style={{ fontWeight: 700, fontSize: 17 }}>
            #{c.id} {c.title}
          </span>
          <span className={statusBadgeClass(c.status)}>{c.status}</span>
          <span className="badge">{c.category || "unclassified"}</span>
          {c.category_confidence != null && (
            <span style={{ fontSize: 12, color: "var(--text-soft)" }}>
              ({Math.round(c.category_confidence * 100)}% confidence)
            </span>
          )}
          {c.agent_running && <span className="badge badge-primary">Agent Running...</span>}

          <div style={{ marginLeft: "auto", display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className="btn btn-sm" onClick={() => setShowInvite(true)}>
              <UserPlus size={14} /> Add Stakeholder
            </button>
            {canOverride && (
              <button className="btn btn-sm" onClick={() => setShowOverride(true)}>
                Override Classification
              </button>
            )}
            <button
              className="btn btn-sm"
              onClick={() => wrap(() => api.retryAgent(c.id))}
              title="Trigger another AI pass on this case"
            >
              <RefreshCw size={14} /> Retry Agent
            </button>
          </div>
        </div>

        <div style={{ display: "flex", gap: 16, fontSize: 12, color: "var(--text-soft)", flexWrap: "wrap" }}>
          <span>Requester: <strong>{c.requester_name}</strong></span>
          <span>Awaiting: <strong>{c.awaiting}</strong></span>
          <span>Fix attempts: <strong>{c.fix_attempts}</strong></span>
          <span>Reopens: <strong>{c.reopen_count}</strong></span>
          <span>Cost: <strong>${c.cost_usd.toFixed(4)}</strong> ({c.tokens.toLocaleString()} tokens)</span>
          {c.duplicate_of_id && (
            <span className="badge badge-warn">Duplicate of Case #{c.duplicate_of_id}</span>
          )}
        </div>

        {c.category_rationale && (
          <div style={{ fontSize: 12, color: "var(--text-muted)", background: "var(--bg)", padding: "6px 10px", borderRadius: 6 }}>
            <strong>Classification rationale:</strong> {c.category_rationale}
          </div>
        )}
      </div>

      {/* Requester Validation Banner */}
      {c.status === "pending_validation" && canValidate && (
        <div className="alert alert-info" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
            <div>
              <strong>Validation required:</strong> Please verify whether the original problem is resolved.
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <button
                className="btn btn-sm btn-success"
                onClick={() => wrap(() => api.validateResolution(c.id, true, "Verified by requester."))}
              >
                <CheckCircle2 size={14} /> Confirm Resolved
              </button>
              <button
                className="btn btn-sm btn-danger"
                onClick={() => setShowReopenBox(!showReopenBox)}
              >
                Not Solved — Reopen
              </button>
            </div>
          </div>
          {showReopenBox && (
            <div style={{ display: "flex", gap: 8 }}>
              <input
                className="input"
                placeholder="Describe what is still broken..."
                value={reopenReason}
                onChange={(e) => setReopenReason(e.target.value)}
              />
              <button
                className="btn btn-sm btn-danger"
                onClick={() =>
                  wrap(async () => {
                    await api.validateResolution(c.id, false, reopenReason || "Still seeing the issue.");
                    setShowReopenBox(false);
                    setReopenReason("");
                  })
                }
              >
                Submit Reopen
              </button>
            </div>
          )}
        </div>
      )}

      {/* Main Two-Column Workspace */}
      <div className="case-workspace">
        {/* Left: Conversation + Tool Trace */}
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div style={{ fontWeight: 600 }}>Conversation &amp; Autonomous Execution</div>
          <div className="chat-stream">
            {data.messages.map((m) => {
              const runId = m.meta?.run_id;
              const calls = runId ? runsById[runId] || [] : [];
              return (
                <div key={m.id} className={`msg msg-${m.author_type}`}>
                  <div className="msg-header">
                    <span>
                      <strong>{m.author_name || m.author_type}</strong> •{" "}
                      {new Date(m.created_at + "Z").toLocaleTimeString()}
                    </span>
                    {m.author_type === "ai" && (
                      <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                        {m.meta?.steps != null && (
                          <span>
                            {m.meta.steps} step(s) • ${(m.meta.cost_usd || 0).toFixed(4)}
                          </span>
                        )}
                        <button
                          className="btn btn-sm"
                          style={{ padding: "2px 6px" }}
                          title="Helpful"
                          onClick={() =>
                            wrap(() =>
                              api.submitFeedback(c.id, {
                                target: "response",
                                rating: 1,
                                message_id: m.id,
                              })
                            )
                          }
                        >
                          <ThumbsUp size={12} />
                        </button>
                        <button
                          className="btn btn-sm"
                          style={{ padding: "2px 6px" }}
                          title="Teach ResolveAI a correction"
                          onClick={() => setFbMsgId(fbMsgId === m.id ? null : m.id)}
                        >
                          <ThumbsDown size={12} />
                        </button>
                      </div>
                    )}
                  </div>
                  <div className="msg-body">{m.content}</div>

                  {fbMsgId === m.id && (
                    <div style={{ marginTop: 8, display: "flex", gap: 6 }}>
                      <input
                        className="input"
                        placeholder="Correction (saved as a reusable Lesson in Knowledge Base)..."
                        value={fbCorrection}
                        onChange={(e) => setFbCorrection(e.target.value)}
                      />
                      <button
                        className="btn btn-sm btn-primary"
                        onClick={() =>
                          wrap(async () => {
                            await api.submitFeedback(c.id, {
                              target: "response",
                              rating: -1,
                              correction: fbCorrection,
                              message_id: m.id,
                            });
                            setFbMsgId(null);
                            setFbCorrection("");
                          })
                        }
                      >
                        Save Lesson
                      </button>
                    </div>
                  )}

                  {calls.length > 0 && (
                    <details style={{ marginTop: 8, fontSize: 12 }}>
                      <summary style={{ cursor: "pointer", color: "var(--primary)", fontWeight: 500 }}>
                        <Wrench size={12} style={{ verticalAlign: "middle", marginRight: 4 }} />
                        {calls.length} tool call(s) executed in this run
                      </summary>
                      <div style={{ marginTop: 6, display: "flex", flexDirection: "column", gap: 6 }}>
                        {calls.map((tc) => (
                          <div
                            key={tc.id}
                            style={{
                              background: "#fff",
                              border: "1px solid var(--border)",
                              borderRadius: 6,
                              padding: 8,
                            }}
                          >
                            <div style={{ display: "flex", justifyContent: "space-between" }}>
                              <strong>{tc.tool}</strong>
                              <span className={tc.ok ? "badge badge-success" : "badge badge-danger"}>
                                {tc.ok ? "OK" : "ERR"} • {tc.latency_ms}ms
                              </span>
                            </div>
                            <div style={{ fontFamily: "monospace", fontSize: 11, color: "var(--text-soft)", marginTop: 3 }}>
                              args: {JSON.stringify(tc.args)}
                            </div>
                            <div style={{ fontFamily: "monospace", fontSize: 11, marginTop: 3, maxHeight: 110, overflow: "auto" }}>
                              result: {tc.result}
                            </div>
                          </div>
                        ))}
                      </div>
                    </details>
                  )}
                </div>
              );
            })}
          </div>

          <form onSubmit={handleSend} style={{ display: "flex", gap: 8 }}>
            <textarea
              className="textarea"
              rows={2}
              placeholder={`Reply as ${user.name} (${user.role})...`}
              value={reply}
              onChange={(e) => setReply(e.target.value)}
            />
            <button type="submit" className="btn btn-primary" disabled={sending || !reply.trim()}>
              <Send size={15} /> {sending ? "..." : "Send"}
            </button>
          </form>
        </div>

        {/* Right: Structured Inspector */}
        <div className="card">
          <div className="tabs">
            {[
              ["overview", "Overview"],
              ["investigation", `Investigation (${data.fix_attempts.length})`],
              ["prd", `PRD & Conflicts (${data.conflicts.filter((x) => x.status === "open").length})`],
              ["prs", `PRs & Tickets (${data.pull_requests.length + data.tickets.length})`],
              ["audit", `Audit (${data.audit_events.length})`],
            ].map(([k, label]) => (
              <button
                key={k}
                className={`tab-btn ${tab === k ? "active" : ""}`}
                onClick={() => setTab(k as any)}
              >
                {label}
              </button>
            ))}
          </div>

          {tab === "overview" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>Running Summary</div>
                <div style={{ color: "var(--text-muted)" }}>{c.summary || "No summary yet."}</div>
              </div>

              <div>
                <div style={{ fontWeight: 600, marginBottom: 6 }}>Extracted Case Memory (Facts)</div>
                {Object.keys(c.facts || {}).length === 0 ? (
                  <div style={{ color: "var(--text-soft)" }}>No facts persisted yet.</div>
                ) : (
                  <table className="table">
                    <thead>
                      <tr><th>Fact</th><th>Value</th><th>Source</th></tr>
                    </thead>
                    <tbody>
                      {Object.entries(c.facts).map(([k, v]) => (
                        <tr key={k}>
                          <td style={{ fontFamily: "monospace", fontSize: 12 }}>{k}</td>
                          <td>
                            {typeof v === "object" ? v.value : String(v)}
                            {typeof v === "object" && v.previous && (
                              <div style={{ fontSize: 11, color: "var(--warn)" }}>Previous: {v.previous}</div>
                            )}
                          </td>
                          <td style={{ fontSize: 12, color: "var(--text-soft)" }}>
                            {typeof v === "object" ? v.source : "-"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>

              <div>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>Open Questions</div>
                {(c.open_questions || []).length === 0 ? (
                  <div style={{ color: "var(--success)" }}>No open questions — sufficient context collected.</div>
                ) : (
                  <ul style={{ margin: 0, paddingLeft: 18 }}>
                    {c.open_questions.map((q, idx) => (
                      <li key={idx}>{q}</li>
                    ))}
                  </ul>
                )}
              </div>

              <div>
                <div style={{ fontWeight: 600, marginBottom: 6 }}>Classification History</div>
                {data.classification_history.length === 0 ? (
                  <div style={{ color: "var(--text-soft)" }}>Not classified yet.</div>
                ) : (
                  data.classification_history.map((ch) => (
                    <div
                      key={ch.id}
                      style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 8, marginBottom: 6 }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between" }}>
                        <strong>
                          {ch.previous_category ? `${ch.previous_category} -> ` : ""}
                          {ch.category}
                        </strong>
                        <span className="badge">{ch.decided_by} • {Math.round(ch.confidence * 100)}%</span>
                      </div>
                      <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>{ch.rationale}</div>
                      {ch.change_reason && (
                        <div style={{ fontSize: 12, color: "var(--primary)", marginTop: 2 }}>
                          Change reason: {ch.change_reason}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          {tab === "investigation" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div style={{ display: "grid", gap: 6 }}>
                <div><strong>Expected:</strong> {c.investigation?.expected_behavior || "-"}</div>
                <div><strong>Actual:</strong> {c.investigation?.actual_behavior || "-"}</div>
                <div><strong>Reproduction:</strong> {c.investigation?.reproduction || "-"}</div>
                <div><strong>Root Cause:</strong> {c.investigation?.root_cause || "-"}</div>
              </div>

              <div>
                <div style={{ fontWeight: 600, marginBottom: 6 }}>Hypotheses</div>
                {(c.investigation?.hypotheses || []).length === 0 ? (
                  <div style={{ color: "var(--text-soft)" }}>No hypotheses recorded yet.</div>
                ) : (
                  c.investigation!.hypotheses!.map((h) => (
                    <div key={h.id} style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 8, marginBottom: 6 }}>
                      <div style={{ display: "flex", justifyContent: "space-between" }}>
                        <strong>{h.id}: {h.statement}</strong>
                        <span className={statusBadgeClass(h.status === "confirmed" ? "resolved" : h.status === "rejected" ? "rejected" : "gathering")}>
                          {h.status}
                        </span>
                      </div>
                      {h.evidence && <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>{h.evidence}</div>}
                    </div>
                  ))
                )}
              </div>

              <div>
                <div style={{ fontWeight: 600, marginBottom: 6 }}>Fix Attempts &amp; Test Runs</div>
                {data.fix_attempts.map((fa) => (
                  <div key={fa.id} style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 10, marginBottom: 8 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 6 }}>
                      <strong>Attempt #{fa.attempt_no} ({fa.file_path})</strong>
                      <span className={statusBadgeClass(fa.test_result === "passed" ? "resolved" : fa.test_result === "failed" ? "failed" : "gathering")}>
                        {fa.test_result}
                      </span>
                    </div>
                    <div style={{ fontSize: 12, marginBottom: 6 }}>{fa.hypothesis}</div>
                    <DiffView diff={fa.diff} />
                  </div>
                ))}
                {data.test_runs.map((tr) => (
                  <div key={tr.id} style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 8, marginBottom: 6, fontSize: 12 }}>
                    <strong>Test Run #{tr.id} ({tr.kind})</strong>:{" "}
                    {tr.infra_error ? (
                      <span className="badge badge-danger">INFRA ERROR</span>
                    ) : (
                      <span>{tr.passed} passed, {tr.failed} failed, {tr.errors} errors</span>
                    )}
                    <pre style={{ margin: "6px 0 0", whiteSpace: "pre-wrap", fontSize: 11, maxHeight: 120, overflow: "auto" }}>
                      {tr.output}
                    </pre>
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === "prd" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              {/* Conflicts */}
              {data.conflicts.length > 0 && (
                <div>
                  <div style={{ fontWeight: 600, marginBottom: 6, color: "var(--danger)" }}>
                    <AlertTriangle size={14} style={{ verticalAlign: "middle" }} /> Requirement Conflicts
                  </div>
                  {data.conflicts.map((cf) => (
                    <div key={cf.id} className={cf.status === "open" ? "alert alert-danger" : "alert alert-success"} style={{ marginBottom: 8 }}>
                      <div style={{ fontWeight: 600 }}>
                        [{cf.status.toUpperCase()}] {cf.key}
                      </div>
                      <div style={{ marginTop: 4 }}>{cf.description}</div>
                      {cf.status === "resolved" ? (
                        <div style={{ marginTop: 4, fontSize: 12 }}>
                          Resolved by {cf.resolved_by}: <strong>{cf.resolution}</strong>
                        </div>
                      ) : canConflict ? (
                        <div style={{ marginTop: 8, display: "flex", flexDirection: "column", gap: 6 }}>
                          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                            {cf.options.map((opt, idx) => (
                              <button
                                key={idx}
                                className="btn btn-sm"
                                onClick={() => setConflictText({ ...conflictText, [cf.id]: opt })}
                              >
                                Pick Option {idx + 1}: {opt.slice(0, 40)}
                              </button>
                            ))}
                          </div>
                          <div style={{ display: "flex", gap: 6 }}>
                            <input
                              className="input"
                              placeholder="Winning agreed requirement statement..."
                              value={conflictText[cf.id] || ""}
                              onChange={(e) => setConflictText({ ...conflictText, [cf.id]: e.target.value })}
                            />
                            <button
                              className="btn btn-sm btn-primary"
                              onClick={() =>
                                wrap(() => api.resolveConflict(c.id, cf.id, conflictText[cf.id] || cf.options[0] || ""))
                              }
                            >
                              Resolve
                            </button>
                          </div>
                        </div>
                      ) : null}
                    </div>
                  ))}
                </div>
              )}

              {/* Approvals */}
              {data.approvals.length > 0 && (
                <div>
                  <div style={{ fontWeight: 600, marginBottom: 6 }}>Approvals</div>
                  {data.approvals.map((a) => {
                    const canDecide = (a.approver_id === user.id || canPrdEdit) && a.status === "pending";
                    return (
                      <div key={a.id} style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 10, marginBottom: 6 }}>
                        <div style={{ display: "flex", justifyContent: "space-between" }}>
                          <span>
                            <strong>{a.approver_name}</strong> ({a.approver_role}) — PRD v{a.subject_version}
                          </span>
                          <span className={statusBadgeClass(a.status === "approved" ? "resolved" : a.status === "changes_requested" ? "rejected" : "awaiting_approval")}>
                            {a.status}
                          </span>
                        </div>
                        {a.comment && <div style={{ fontSize: 12, marginTop: 4 }}>{a.comment}</div>}
                        {canDecide && (
                          <div style={{ marginTop: 8, display: "flex", gap: 6 }}>
                            <input
                              className="input"
                              placeholder="Optional approval comment..."
                              value={approvalComment[a.id] || ""}
                              onChange={(e) => setApprovalComment({ ...approvalComment, [a.id]: e.target.value })}
                            />
                            <button
                              className="btn btn-sm btn-success"
                              onClick={() => wrap(() => api.decideApproval(c.id, a.id, "approved", approvalComment[a.id] || ""))}
                            >
                              Approve
                            </button>
                            <button
                              className="btn btn-sm btn-danger"
                              onClick={() => wrap(() => api.decideApproval(c.id, a.id, "changes_requested", approvalComment[a.id] || "Needs changes"))}
                            >
                              Request Changes
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {/* Decision Ledger */}
              {data.decisions.length > 0 && (
                <div>
                  <div style={{ fontWeight: 600, marginBottom: 6 }}>Requirement Decision Ledger</div>
                  <table className="table">
                    <thead><tr><th>Key</th><th>Statement</th><th>Stakeholder</th><th>Status</th></tr></thead>
                    <tbody>
                      {data.decisions.map((d) => (
                        <tr key={d.id}>
                          <td style={{ fontFamily: "monospace", fontSize: 12 }}>{d.key}</td>
                          <td>{d.statement}</td>
                          <td style={{ fontSize: 12 }}>{d.stakeholder_name}</td>
                          <td><span className={statusBadgeClass(d.status === "agreed" ? "resolved" : d.status === "conflict" ? "rejected" : "gathering")}>{d.status}</span></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {/* PRD Document */}
              <div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                  <strong>
                    PRD {data.prd ? `v${data.prd.version} (${data.prd.status})` : "(not created yet)"}
                  </strong>
                  {data.prd && canPrdEdit && (
                    <button
                      className="btn btn-sm"
                      onClick={() => {
                        setPrdJson(JSON.stringify(data.prd!.content, null, 2));
                        setEditingPrd(!editingPrd);
                      }}
                    >
                      {editingPrd ? "Cancel Edit" : "Edit PRD JSON"}
                    </button>
                  )}
                </div>
                {editingPrd ? (
                  <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                    <textarea className="textarea" rows={14} style={{ fontFamily: "monospace", fontSize: 12 }} value={prdJson} onChange={(e) => setPrdJson(e.target.value)} />
                    <button
                      className="btn btn-sm btn-primary"
                      onClick={() =>
                        wrap(async () => {
                          await api.editPrd(c.id, JSON.parse(prdJson), "Edited via UI");
                          setEditingPrd(false);
                        })
                      }
                    >
                      Save PRD Version
                    </button>
                  </div>
                ) : data.prd ? (
                  <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                    {Object.entries(data.prd.content || {}).map(([sec, val]) => (
                      <div key={sec} style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 10 }}>
                        <div style={{ fontSize: 11, textTransform: "uppercase", color: "var(--text-soft)", fontWeight: 700 }}>
                          {sec.replace(/_/g, " ")}
                        </div>
                        <pre style={{ margin: "4px 0 0", whiteSpace: "pre-wrap", fontFamily: "inherit" }}>
                          {typeof val === "string" ? val : JSON.stringify(val, null, 2)}
                        </pre>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div style={{ color: "var(--text-soft)" }}>PRD will appear here for product/enhancement cases.</div>
                )}
              </div>
            </div>
          )}

          {tab === "prs" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div>
                <div style={{ fontWeight: 600, marginBottom: 6 }}>
                  <GitPullRequest size={14} style={{ verticalAlign: "middle" }} /> Pull Requests
                </div>
                {data.pull_requests.length === 0 ? (
                  <div style={{ color: "var(--text-soft)" }}>No pull requests opened yet.</div>
                ) : (
                  data.pull_requests.map((pr) => (
                    <div key={pr.id} style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 12, marginBottom: 10 }}>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                        <strong>PR #{pr.id}: {pr.title}</strong>
                        <span className={statusBadgeClass(pr.status)}>{pr.status}</span>
                      </div>
                      <div style={{ fontSize: 12, color: "var(--text-soft)", margin: "4px 0 8px" }}>
                        Files: {pr.files.join(", ")} • Tests: {pr.test_summary}
                      </div>
                      <DiffView diff={pr.diff} />
                      {pr.status === "open" && canPrReview && (
                        <div style={{ marginTop: 10, display: "flex", gap: 8 }}>
                          <input
                            className="input"
                            placeholder="Review comment..."
                            value={prComment[pr.id] || ""}
                            onChange={(e) => setPrComment({ ...prComment, [pr.id]: e.target.value })}
                          />
                          <button
                            className="btn btn-sm btn-success"
                            onClick={() => wrap(() => api.reviewPr(c.id, pr.id, "merge", prComment[pr.id] || "Approved & merged"))}
                          >
                            Approve &amp; Merge
                          </button>
                          <button
                            className="btn btn-sm btn-danger"
                            onClick={() => wrap(() => api.reviewPr(c.id, pr.id, "reject", prComment[pr.id] || "Needs revision"))}
                          >
                            Reject
                          </button>
                        </div>
                      )}
                      {pr.reviewed_by && (
                        <div style={{ fontSize: 12, marginTop: 6, color: "var(--text-muted)" }}>
                          Reviewed by {pr.reviewed_by}: {pr.review_comment}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>

              <div>
                <div style={{ fontWeight: 600, marginBottom: 6 }}>Engineering &amp; Ops Tickets</div>
                {data.tickets.length === 0 ? (
                  <div style={{ color: "var(--text-soft)" }}>No tickets created for this case.</div>
                ) : (
                  data.tickets.map((t) => (
                    <div key={t.id} style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 10, marginBottom: 8 }}>
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                        <strong>#{t.id} {t.title}</strong>
                        <span className={statusBadgeClass(t.status === "done" ? "resolved" : t.status)}>{t.status}</span>
                      </div>
                      <div style={{ fontSize: 12, color: "var(--text-soft)", marginTop: 2 }}>
                        Type: {t.type} • Assignee: {t.assignee_name} • Priority: {t.priority}
                      </div>
                      <div style={{ fontSize: 12, marginTop: 6, whiteSpace: "pre-wrap" }}>{t.description}</div>
                      {canTicketUpdate && (
                        <div style={{ marginTop: 8, display: "flex", gap: 6 }}>
                          {["in_progress", "blocked", "done"].map((st) => (
                            <button
                              key={st}
                              className="btn btn-sm"
                              disabled={t.status === st}
                              onClick={() =>
                                wrap(() =>
                                  api.updateTicket(t.id, {
                                    status: st,
                                    blocker_note: st === "blocked" ? "Blocked pending dependency" : "",
                                  })
                                )
                              }
                            >
                              Mark {st}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          {tab === "audit" && (
            <table className="table">
              <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Details</th></tr></thead>
              <tbody>
                {data.audit_events.map((ev) => (
                  <tr key={ev.id}>
                    <td style={{ fontSize: 11, whiteSpace: "nowrap" }}>
                      {new Date(ev.created_at + "Z").toLocaleTimeString()}
                    </td>
                    <td style={{ fontSize: 12 }}>{ev.actor || ev.actor_type}</td>
                    <td><code>{ev.action}</code></td>
                    <td style={{ fontSize: 11, fontFamily: "monospace" }}>{JSON.stringify(ev.details)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {/* Override Classification Modal */}
      {showOverride && (
        <div className="modal-backdrop" onClick={() => setShowOverride(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 460 }}>
            <h3 style={{ marginTop: 0 }}>Override Classification</h3>
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <select className="select" value={ovCat} onChange={(e) => setOvCat(e.target.value)}>
                {["bug", "feature_request", "enhancement", "config_operational", "duplicate", "needs_more_info"].map(
                  (cat) => (
                    <option key={cat} value={cat}>{cat}</option>
                  )
                )}
              </select>
              <textarea
                className="textarea"
                rows={3}
                placeholder="Explain why the AI classification is being overridden (saved to audit & triggers AI lesson)..."
                value={ovRat}
                onChange={(e) => setOvRat(e.target.value)}
              />
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
                <button className="btn" onClick={() => setShowOverride(false)}>Cancel</button>
                <button
                  className="btn btn-primary"
                  disabled={!ovRat.trim()}
                  onClick={() =>
                    wrap(async () => {
                      await api.overrideClassification(c.id, ovCat, ovRat);
                      setShowOverride(false);
                      setOvRat("");
                    })
                  }
                >
                  Apply Override
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Invite Stakeholder Modal */}
      {showInvite && (
        <div className="modal-backdrop" onClick={() => setShowInvite(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 420 }}>
            <h3 style={{ marginTop: 0 }}>Add Stakeholder / Participant</h3>
            <select className="select" value={inviteEmail} onChange={(e) => setInviteEmail(e.target.value)}>
              {allUsers.map((u) => (
                <option key={u.id} value={u.email}>
                  {u.name} ({u.role}) — {u.email}
                </option>
              ))}
            </select>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 12 }}>
              <button className="btn" onClick={() => setShowInvite(false)}>Cancel</button>
              <button
                className="btn btn-primary"
                onClick={() =>
                  wrap(async () => {
                    await api.addParticipant(c.id, inviteEmail, "stakeholder");
                    setShowInvite(false);
                  })
                }
              >
                Add to Case
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
