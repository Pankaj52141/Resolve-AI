import React from "react";
import { RefreshCw } from "lucide-react";

interface Props {
  data: any;
  onRefresh: () => Promise<void>;
  onRunFollowups: () => Promise<void>;
}

export const ObservabilityView: React.FC<Props> = ({ data, onRefresh, onRunFollowups }) => {
  if (!data) return <div className="card">Loading observability metrics...</div>;
  const s = data.summary;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
        <div>
          <h2 style={{ margin: 0 }}>Observability, Cost &amp; Auditability</h2>
          <div style={{ color: "var(--text-soft)", fontSize: 13 }}>
            Real-time LLM latency, token cost, tool error rates, classification override rate, and proactive follow-ups.
          </div>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn" onClick={onRunFollowups}>
            Run Proactive Follow-up Sweep
          </button>
          <button className="btn btn-primary" onClick={onRefresh}>
            <RefreshCw size={14} /> Refresh
          </button>
        </div>
      </div>

      <div className="grid-4">
        <div className="card">
          <div style={{ fontSize: 12, color: "var(--text-soft)" }}>Total Cases</div>
          <div style={{ fontSize: 24, fontWeight: 700 }}>{s.total_cases}</div>
          <div style={{ fontSize: 11, color: "var(--text-soft)" }}>
            Override rate: {Math.round((s.classification_override_rate || 0) * 100)}%
          </div>
        </div>
        <div className="card">
          <div style={{ fontSize: 12, color: "var(--text-soft)" }}>Total LLM Cost</div>
          <div style={{ fontSize: 24, fontWeight: 700 }}>${Number(s.total_cost_usd || 0).toFixed(4)}</div>
          <div style={{ fontSize: 11, color: "var(--text-soft)" }}>
            {(s.total_tokens || 0).toLocaleString()} tokens • {s.llm_calls} calls
          </div>
        </div>
        <div className="card">
          <div style={{ fontSize: 12, color: "var(--text-soft)" }}>LLM Latency (avg / p95)</div>
          <div style={{ fontSize: 24, fontWeight: 700 }}>
            {s.avg_latency_ms}ms / {s.p95_latency_ms}ms
          </div>
          <div style={{ fontSize: 11, color: "var(--text-soft)" }}>
            LLM error rate: {Math.round((s.llm_error_rate || 0) * 100)}%
          </div>
        </div>
        <div className="card">
          <div style={{ fontSize: 12, color: "var(--text-soft)" }}>Tool Calls &amp; Feedback</div>
          <div style={{ fontSize: 24, fontWeight: 700 }}>{s.tool_calls}</div>
          <div style={{ fontSize: 11, color: "var(--text-soft)" }}>
            Tool err: {Math.round((s.tool_error_rate || 0) * 100)}% • +{s.feedback.positive} / -{s.feedback.negative}
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <h4 style={{ marginTop: 0 }}>Cases by Status</h4>
          <pre style={{ margin: 0, fontSize: 12 }}>{JSON.stringify(s.by_status, null, 2)}</pre>
        </div>
        <div className="card">
          <h4 style={{ marginTop: 0 }}>Cases by Category</h4>
          <pre style={{ margin: 0, fontSize: 12 }}>{JSON.stringify(s.by_category, null, 2)}</pre>
        </div>
      </div>

      <div className="card">
        <h4 style={{ marginTop: 0 }}>Recent LLM Gateway Calls</h4>
        <table className="table">
          <thead>
            <tr><th>ID</th><th>Case</th><th>Purpose</th><th>Model</th><th>Tokens</th><th>Latency</th><th>Cost</th><th>OK</th></tr>
          </thead>
          <tbody>
            {data.recent_llm_calls.map((r: any) => (
              <tr key={r.id}>
                <td>#{r.id}</td>
                <td>{r.case_id || "-"}</td>
                <td>{r.purpose}</td>
                <td style={{ fontFamily: "monospace", fontSize: 12 }}>{r.model}</td>
                <td>{r.input_tokens + r.output_tokens}</td>
                <td>{r.latency_ms}ms</td>
                <td>${Number(r.cost_usd).toFixed(5)}</td>
                <td><span className={`badge ${r.ok ? "badge-success" : "badge-danger"}`}>{r.ok ? "OK" : "ERR"}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h4 style={{ marginTop: 0 }}>Global Audit Log</h4>
        <table className="table">
          <thead><tr><th>Time</th><th>Case</th><th>Actor</th><th>Action</th><th>Details</th></tr></thead>
          <tbody>
            {data.recent_audits.map((a: any) => (
              <tr key={a.id}>
                <td style={{ fontSize: 11 }}>{new Date(a.created_at + "Z").toLocaleString()}</td>
                <td>{a.case_id ? `#${a.case_id}` : "-"}</td>
                <td>{a.actor || a.actor_type}</td>
                <td><code>{a.action}</code></td>
                <td style={{ fontSize: 11, fontFamily: "monospace" }}>{JSON.stringify(a.details)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
