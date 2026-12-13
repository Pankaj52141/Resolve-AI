import React, { useState } from "react";
import { Play } from "lucide-react";
import { User } from "../types";

interface Props {
  cases: any[];
  runs: any[];
  user: User;
  llmConfigured: boolean;
  onRunEval: (mode: "deterministic" | "live") => Promise<void>;
}

export const EvalsView: React.FC<Props> = ({ cases, runs, user, llmConfigured, onRunEval }) => {
  const [running, setRunning] = useState(false);
  const canRun = ["engineer", "admin"].includes(user.role);
  const latest = runs[0];

  const trigger = async (mode: "deterministic" | "live") => {
    setRunning(true);
    try {
      await onRunEval(mode);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
        <div>
          <h2 style={{ margin: 0 }}>AI Evaluation &amp; Quality Framework</h2>
          <div style={{ color: "var(--text-soft)", fontSize: 13 }}>
            8 benchmark cases covering all 5 mandatory scenarios, duplicate detection, outdated KB handling, and safety guardrails.
          </div>
        </div>
        {canRun && (
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn btn-primary" disabled={running} onClick={() => trigger("deterministic")}>
              <Play size={14} /> {running ? "Running..." : "Run Deterministic Suite"}
            </button>
            <button
              className="btn"
              disabled={running || !llmConfigured}
              title={llmConfigured ? "Runs live Gemini + LLM-as-judge" : "Set GEMINI_API_KEY on backend to run live evals"}
              onClick={() => trigger("live")}
            >
              <Play size={14} /> Run Live Gemini Suite
            </button>
          </div>
        )}
      </div>

      {latest && (
        <div className="card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
            <strong>Latest Eval Run #{latest.id}: {latest.label} ({latest.model})</strong>
            <span className={`badge ${latest.summary.failed === 0 ? "badge-success" : "badge-danger"}`}>
              {latest.summary.passed}/{latest.summary.total} passed • avg score {latest.summary.avg_score}/5
            </span>
          </div>
          <table className="table">
            <thead>
              <tr><th>Case</th><th>Category</th><th>Status</th><th>Checks</th><th>Score</th><th>Latency</th></tr>
            </thead>
            <tbody>
              {latest.results.map((r: any) => (
                <tr key={r.id}>
                  <td><strong>{r.title}</strong></td>
                  <td><span className="badge">{r.actual_category}</span></td>
                  <td><span className="badge">{r.actual_status}</span></td>
                  <td style={{ fontSize: 11, fontFamily: "monospace" }}>{JSON.stringify(r.checks)}</td>
                  <td><strong>{r.score}/5</strong></td>
                  <td>{r.latency_ms}ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="card">
        <h4 style={{ marginTop: 0 }}>Benchmark Cases ({cases.length})</h4>
        <table className="table">
          <thead><tr><th>ID</th><th>Scenario</th><th>Prompt</th><th>Expected</th><th>Rubric</th></tr></thead>
          <tbody>
            {cases.map((c) => (
              <tr key={c.id}>
                <td style={{ fontFamily: "monospace", fontSize: 12 }}>{c.id}</td>
                <td>{c.scenario}</td>
                <td><em>"{c.initial_prompt}"</em></td>
                <td>
                  <span className="badge">{c.expected_category}</span>{" "}
                  <span className="badge badge-primary">{c.expected_status}</span>
                </td>
                <td style={{ fontSize: 12, color: "var(--text-muted)" }}>{c.rubric}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
