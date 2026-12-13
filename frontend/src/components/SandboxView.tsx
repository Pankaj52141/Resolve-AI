import React from "react";
import { RotateCcw } from "lucide-react";
import { User } from "../types";

interface Props {
  status: any;
  user: User;
  onPatchSetting: (patch: Record<string, any>) => Promise<void>;
  onResetSandbox: () => Promise<void>;
}

export const SandboxView: React.FC<Props> = ({ status, user, onPatchSetting, onResetSandbox }) => {
  if (!status) return <div className="card">Loading CollectPro sandbox status...</div>;
  const isAdmin = user.role === "admin";
  const s = status.settings || {};

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
        <div>
          <h2 style={{ margin: 0 }}>CollectPro Production Sandbox &amp; Fault Injection</h2>
          <div style={{ color: "var(--text-soft)", fontSize: 13 }}>
            Live state of the simulated production app ResolveAI investigates, plus Admin controls for governance and failure injection.
          </div>
        </div>
        {isAdmin && (
          <button className="btn btn-danger" onClick={onResetSandbox}>
            <RotateCcw size={14} /> Reset Sandbox to Pristine
          </button>
        )}
      </div>

      <div className="grid-2">
        <div className="card">
          <h4 style={{ marginTop: 0 }}>Dashboard vs Bank Settlement (2026-12-10)</h4>
          <div style={{ fontSize: 13 }}>
            <div>Dashboard API reports: <strong>{status.dashboard_2026_12_10?.total_collected}</strong></div>
            <div style={{ marginTop: 8 }}>Recent HDFC Escrow Settlements:</div>
            <pre style={{ fontSize: 12, background: "var(--bg)", padding: 8, borderRadius: 6 }}>
              {JSON.stringify(status.settlements, null, 2)}
            </pre>
          </div>
        </div>

        <div className="card">
          <h4 style={{ marginTop: 0 }}>WhatsApp Templates &amp; Calling Window Config</h4>
          <pre style={{ fontSize: 12, background: "var(--bg)", padding: 8, borderRadius: 6 }}>
            {JSON.stringify({ whatsapp_templates: status.whatsapp_templates, calling_window: status.calling_window }, null, 2)}
          </pre>
        </div>
      </div>

      <div className="card">
        <h4 style={{ marginTop: 0 }}>Governance &amp; Failure Injection Controls {isAdmin ? "" : "(Admin role required)"}</h4>
        <div className="grid-3">
          <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <input
              type="checkbox"
              disabled={!isAdmin}
              checked={Boolean(s.autofix_enabled)}
              onChange={(e) => onPatchSetting({ autofix_enabled: e.target.checked })}
            />
            <span>Autonomous Fix &amp; PR Enabled</span>
          </label>

          <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <input
              type="checkbox"
              disabled={!isAdmin}
              checked={Boolean(s.fault_test_runner_crash)}
              onChange={(e) => onPatchSetting({ fault_test_runner_crash: e.target.checked })}
            />
            <span>Inject Fault: Test Runner Crash</span>
          </label>

          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <span>LLM Fault Rate:</span>
            <select
              className="select"
              style={{ width: 110 }}
              disabled={!isAdmin}
              value={String(s.fault_llm_error_rate ?? 0)}
              onChange={(e) => onPatchSetting({ fault_llm_error_rate: Number(e.target.value) })}
            >
              <option value="0">0%</option>
              <option value="0.5">50%</option>
              <option value="1">100%</option>
            </select>
          </div>
        </div>
      </div>

      <div className="card">
        <h4 style={{ marginTop: 0 }}>Recent Sandbox Warnings (app.log)</h4>
        <pre style={{ fontSize: 12, background: "#0f172a", color: "#e2e8f0", padding: 12, borderRadius: 8, overflowX: "auto" }}>
          {(status.recent_warnings || []).join("\n")}
        </pre>
      </div>
    </div>
  );
};
