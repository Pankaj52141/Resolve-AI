import React, { useState } from "react";
import { TicketItem, User } from "../types";
import { statusBadgeClass } from "./CasesView";

interface Props {
  tickets: TicketItem[];
  user: User;
  onOpenCase: (caseId: number) => void;
  onUpdateTicket: (id: number, payload: { status?: string; blocker_note?: string }) => Promise<void>;
}

export const TicketsView: React.FC<Props> = ({ tickets, user, onOpenCase, onUpdateTicket }) => {
  const [blockerText, setBlockerText] = useState<Record<number, string>>({});
  const canEdit = ["engineer", "pm", "admin"].includes(user.role);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div>
        <h2 style={{ margin: 0 }}>Engineering &amp; Operations Tickets</h2>
        <div style={{ color: "var(--text-soft)", fontSize: 13 }}>
          Track delivery status, dependencies, and blockers across all cases.
        </div>
      </div>

      <div className="card" style={{ padding: 0, overflow: "hidden" }}>
        {tickets.length === 0 ? (
          <div style={{ padding: 28, textAlign: "center", color: "var(--text-soft)" }}>
            No tickets accessible for your current role.
          </div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Ticket</th>
                <th>Case</th>
                <th>Type</th>
                <th>Status</th>
                <th>Assignee</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {tickets.map((t) => (
                <tr key={t.id}>
                  <td>
                    <div style={{ fontWeight: 600 }}>#{t.id} {t.title}</div>
                    {t.blocker_note && (
                      <div style={{ fontSize: 12, color: "var(--danger)", marginTop: 2 }}>
                        Blocker: {t.blocker_note}
                      </div>
                    )}
                    {t.depends_on.length > 0 && (
                      <div style={{ fontSize: 11, color: "var(--text-soft)" }}>
                        Depends on: {t.depends_on.map((d) => `#${d}`).join(", ")}
                      </div>
                    )}
                  </td>
                  <td>
                    {t.case_id && (
                      <button className="btn btn-sm" onClick={() => onOpenCase(t.case_id!)}>
                        Case #{t.case_id}
                      </button>
                    )}
                  </td>
                  <td><span className="badge">{t.type}</span></td>
                  <td><span className={statusBadgeClass(t.status === "done" ? "resolved" : t.status)}>{t.status}</span></td>
                  <td style={{ fontSize: 12 }}>{t.assignee_name}</td>
                  <td>
                    {canEdit ? (
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                        <select
                          className="select"
                          style={{ width: 130, padding: "4px 6px", fontSize: 12 }}
                          value={t.status}
                          onChange={(e) =>
                            onUpdateTicket(t.id, {
                              status: e.target.value,
                              blocker_note: blockerText[t.id] ?? t.blocker_note,
                            })
                          }
                        >
                          {["open", "in_progress", "blocked", "in_review", "done", "wont_do"].map((s) => (
                            <option key={s} value={s}>{s}</option>
                          ))}
                        </select>
                        <input
                          className="input"
                          style={{ width: 150, padding: "4px 6px", fontSize: 12 }}
                          placeholder="Blocker note..."
                          value={blockerText[t.id] ?? t.blocker_note ?? ""}
                          onChange={(e) => setBlockerText({ ...blockerText, [t.id]: e.target.value })}
                        />
                        <button
                          className="btn btn-sm"
                          onClick={() =>
                            onUpdateTicket(t.id, {
                              status: "blocked",
                              blocker_note: blockerText[t.id] || "Blocked pending review",
                            })
                          }
                        >
                          Flag Blocked
                        </button>
                      </div>
                    ) : (
                      <span style={{ fontSize: 12, color: "var(--text-soft)" }}>Read-only</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};
