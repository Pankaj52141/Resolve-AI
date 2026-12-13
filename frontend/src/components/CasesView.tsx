import React, { useState } from "react";
import { Plus, Search, Sparkles } from "lucide-react";
import { CaseSummary, ScenarioSpec, User } from "../types";

interface Props {
  cases: CaseSummary[];
  scenarios: ScenarioSpec[];
  user: User;
  onSelectCase: (id: number) => void;
  onCreateCase: (payload: { title?: string; message: string; priority?: string }) => Promise<void>;
  onSwitchPersona: (email: string) => Promise<void>;
  statusFilter: string;
  setStatusFilter: (s: string) => void;
  categoryFilter: string;
  setCategoryFilter: (c: string) => void;
  searchQ: string;
  setSearchQ: (q: string) => void;
}

export const statusBadgeClass = (status: string) => {
  if (["resolved", "closed", "merged"].includes(status)) return "badge badge-success";
  if (["fix_in_review", "pending_validation", "awaiting_approval"].includes(status))
    return "badge badge-primary";
  if (["escalated", "failed", "rejected"].includes(status)) return "badge badge-danger";
  if (["awaiting_info", "blocked"].includes(status)) return "badge badge-warn";
  return "badge";
};

export const CasesView: React.FC<Props> = ({
  cases,
  scenarios,
  user,
  onSelectCase,
  onCreateCase,
  onSwitchPersona,
  statusFilter,
  setStatusFilter,
  categoryFilter,
  setCategoryFilter,
  searchQ,
  setSearchQ,
}) => {
  const [showNew, setShowNew] = useState(false);
  const [title, setTitle] = useState("");
  const [message, setMessage] = useState("");
  const [priority, setPriority] = useState("medium");
  const [submitting, setSubmitting] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!message.trim()) return;
    setSubmitting(true);
    try {
      await onCreateCase({ title: title.trim() || undefined, message: message.trim(), priority });
      setTitle("");
      setMessage("");
      setShowNew(false);
    } finally {
      setSubmitting(false);
    }
  };

  const launchScenario = async (sc: ScenarioSpec) => {
    setSubmitting(true);
    try {
      if (sc.recommended_persona && user.email !== sc.recommended_persona) {
        await onSwitchPersona(sc.recommended_persona);
      }
      await onCreateCase({
        title: sc.title,
        message: sc.starter_prompt,
        priority: "high",
      });
      setShowNew(false);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
        <div>
          <h2 style={{ margin: 0 }}>Requests &amp; Autonomous Cases</h2>
          <div style={{ color: "var(--text-soft)", fontSize: 13 }}>
            Describe any business, product, or engineering problem. ResolveAI investigates, classifies, builds PRDs or PRs, and follows through to closure.
          </div>
        </div>
        <button className="btn btn-primary" onClick={() => setShowNew(true)}>
          <Plus size={16} /> Raise New Problem / Run Demo Scenario
        </button>
      </div>

      {/* Filters */}
      <div className="card" style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
        <div style={{ position: "relative", flex: "1 1 220px" }}>
          <Search size={14} style={{ position: "absolute", left: 10, top: 11, color: "var(--text-soft)" }} />
          <input
            className="input"
            style={{ paddingLeft: 30 }}
            placeholder="Search cases by title or summary..."
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
          />
        </div>
        <select
          className="select"
          style={{ width: 180 }}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option value="">All Statuses</option>
          {[
            "gathering",
            "investigating",
            "awaiting_info",
            "prd_drafting",
            "awaiting_approval",
            "in_progress",
            "fix_in_review",
            "escalated",
            "pending_validation",
            "resolved",
            "duplicate",
          ].map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <select
          className="select"
          style={{ width: 180 }}
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
        >
          <option value="">All Categories</option>
          {["bug", "feature_request", "enhancement", "config_operational", "duplicate", "needs_more_info"].map(
            (c) => (
              <option key={c} value={c}>
                {c}
              </option>
            )
          )}
        </select>
      </div>

      {/* Case List */}
      <div className="card" style={{ padding: 0, overflow: "hidden" }}>
        {cases.length === 0 ? (
          <div style={{ padding: 32, textAlign: "center", color: "var(--text-soft)" }}>
            No cases visible for your current role/filter. Click <strong>Raise New Problem</strong> or switch persona in the sidebar.
          </div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Case</th>
                <th>Category</th>
                <th>Status</th>
                <th>Awaiting</th>
                <th>Requester</th>
                <th>Cost / Attempts</th>
              </tr>
            </thead>
            <tbody>
              {cases.map((c) => (
                <tr
                  key={c.id}
                  onClick={() => onSelectCase(c.id)}
                  style={{ cursor: "pointer" }}
                >
                  <td>
                    <div style={{ fontWeight: 600 }}>
                      #{c.id} {c.title}
                      {c.agent_running && (
                        <span className="badge badge-primary" style={{ marginLeft: 8 }}>
                          AI Working...
                        </span>
                      )}
                    </div>
                    {c.summary && (
                      <div style={{ fontSize: 12, color: "var(--text-soft)", marginTop: 2 }}>
                        {c.summary.slice(0, 120)}
                      </div>
                    )}
                  </td>
                  <td>
                    <span className="badge">{c.category || "unclassified"}</span>
                    {c.category_confidence != null && (
                      <div style={{ fontSize: 11, color: "var(--text-soft)", marginTop: 2 }}>
                        {Math.round(c.category_confidence * 100)}% conf
                      </div>
                    )}
                  </td>
                  <td>
                    <span className={statusBadgeClass(c.status)}>{c.status}</span>
                  </td>
                  <td style={{ fontSize: 12, color: "var(--text-muted)" }}>{c.awaiting}</td>
                  <td style={{ fontSize: 12 }}>{c.requester_name}</td>
                  <td style={{ fontSize: 12, color: "var(--text-soft)" }}>
                    ${c.cost_usd.toFixed(4)} • {c.fix_attempts} fix tries
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {showNew && (
        <div className="modal-backdrop" onClick={() => setShowNew(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3 style={{ marginTop: 0 }}>Raise a New Problem</h3>
            <form onSubmit={submit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <input
                className="input"
                placeholder="Optional short title (auto-generated if blank)"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
              <textarea
                className="textarea"
                rows={4}
                required
                placeholder="Describe the issue or feature request in plain language..."
                value={message}
                onChange={(e) => setMessage(e.target.value)}
              />
              <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
                <label style={{ fontSize: 13 }}>Priority:</label>
                <select
                  className="select"
                  style={{ width: 140 }}
                  value={priority}
                  onChange={(e) => setPriority(e.target.value)}
                >
                  <option value="low">low</option>
                  <option value="medium">medium</option>
                  <option value="high">high</option>
                  <option value="critical">critical</option>
                </select>
                <div style={{ marginLeft: "auto", display: "flex", gap: 8 }}>
                  <button type="button" className="btn" onClick={() => setShowNew(false)}>
                    Cancel
                  </button>
                  <button type="submit" className="btn btn-primary" disabled={submitting}>
                    {submitting ? "Launching..." : "Submit to ResolveAI"}
                  </button>
                </div>
              </div>
            </form>

            {scenarios.length > 0 && (
              <div style={{ marginTop: 22, borderTop: "1px solid var(--border)", paddingTop: 14 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 600, marginBottom: 10 }}>
                  <Sparkles size={15} color="#4f46e5" /> One-Click Mandatory Demo Scenarios
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  {scenarios.map((sc) => (
                    <div
                      key={sc.id}
                      style={{
                        border: "1px solid var(--border)",
                        borderRadius: 8,
                        padding: 10,
                        background: "var(--bg)",
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                        <div>
                          <strong>{sc.title}</strong>{" "}
                          <span className="badge badge-primary">{sc.badge}</span>
                        </div>
                        <button
                          className="btn btn-sm btn-primary"
                          disabled={submitting}
                          onClick={() => launchScenario(sc)}
                        >
                          Launch
                        </button>
                      </div>
                      <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>
                        Prompt: <em>"{sc.starter_prompt}"</em>
                      </div>
                      <div style={{ fontSize: 11, color: "var(--text-soft)", marginTop: 4 }}>
                        {sc.what_to_watch}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
