import React, { useState } from "react";
import { Plus, Search } from "lucide-react";
import { KnowledgeItem, User } from "../types";

interface Props {
  items: KnowledgeItem[];
  user: User;
  query: string;
  setQuery: (q: string) => void;
  kindFilter: string;
  setKindFilter: (k: string) => void;
  onCreate: (payload: Record<string, any>) => Promise<void>;
  onMarkOutdated: (id: number) => Promise<void>;
}

export const KnowledgeView: React.FC<Props> = ({
  items,
  user,
  query,
  setQuery,
  kindFilter,
  setKindFilter,
  onCreate,
  onMarkOutdated,
}) => {
  const [showAdd, setShowAdd] = useState(false);
  const [kind, setKind] = useState("business_rule");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [authority, setAuthority] = useState(2);

  const canManage = ["pm", "engineer", "admin"].includes(user.role);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onCreate({ kind, title, content, authority });
    setTitle("");
    setContent("");
    setShowAdd(false);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
        <div>
          <h2 style={{ margin: 0 }}>Organisational Knowledge &amp; Continuous Learning</h2>
          <div style={{ color: "var(--text-soft)", fontSize: 13 }}>
            Business rules, compliance policies, runbooks, historical PRDs, resolved bugs, and AI lessons from feedback.
          </div>
        </div>
        {canManage && (
          <button className="btn btn-primary" onClick={() => setShowAdd(true)}>
            <Plus size={15} /> Add Knowledge Item
          </button>
        )}
      </div>

      <div className="card" style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
        <div style={{ position: "relative", flex: "1 1 240px" }}>
          <Search size={14} style={{ position: "absolute", left: 10, top: 11, color: "var(--text-soft)" }} />
          <input
            className="input"
            style={{ paddingLeft: 30 }}
            placeholder="Search BM25 knowledge index..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        <select className="select" style={{ width: 200 }} value={kindFilter} onChange={(e) => setKindFilter(e.target.value)}>
          <option value="">All Kinds</option>
          {["compliance", "business_rule", "doc", "runbook", "prd", "resolved_bug", "lesson"].map((k) => (
            <option key={k} value={k}>{k}</option>
          ))}
        </select>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {items.map((item) => (
          <div key={item.id} className="card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <strong>#{item.id} {item.title}</strong>
                <span className="badge badge-primary">{item.kind}</span>
                <span className={`badge ${item.status === "active" ? "badge-success" : "badge-warn"}`}>
                  {item.status}
                </span>
                <span className="badge">authority: {item.authority}</span>
              </div>
              {canManage && item.status === "active" && (
                <button className="btn btn-sm" onClick={() => onMarkOutdated(item.id)}>
                  Mark Outdated
                </button>
              )}
            </div>
            {item.warning && (
              <div className="alert alert-warn" style={{ marginTop: 8, padding: "6px 10px" }}>
                {item.warning}
              </div>
            )}
            <div style={{ marginTop: 8, whiteSpace: "pre-wrap", color: "var(--text-muted)" }}>{item.content}</div>
            <div style={{ marginTop: 8, fontSize: 11, color: "var(--text-soft)" }}>
              Source: {item.source || "-"} • Effective: {item.effective_date || "-"}
            </div>
          </div>
        ))}
      </div>

      {showAdd && (
        <div className="modal-backdrop" onClick={() => setShowAdd(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3 style={{ marginTop: 0 }}>Add Knowledge Item</h3>
            <form onSubmit={submit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <select className="select" value={kind} onChange={(e) => setKind(e.target.value)}>
                {["business_rule", "compliance", "doc", "runbook", "prd", "resolved_bug", "lesson"].map((k) => (
                  <option key={k} value={k}>{k}</option>
                ))}
              </select>
              <input className="input" required placeholder="Title" value={title} onChange={(e) => setTitle(e.target.value)} />
              <textarea className="textarea" rows={5} required placeholder="Content..." value={content} onChange={(e) => setContent(e.target.value)} />
              <select className="select" value={authority} onChange={(e) => setAuthority(Number(e.target.value))}>
                <option value={3}>3 - Official / Legal</option>
                <option value={2}>2 - Team Verified</option>
                <option value={1}>1 - Informal / AI</option>
              </select>
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
                <button type="button" className="btn" onClick={() => setShowAdd(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Save</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
