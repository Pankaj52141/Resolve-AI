import React from "react";
import {
  Activity,
  Bell,
  BookOpen,
  CheckSquare,
  FlaskConical,
  Inbox,
  LogOut,
  ShieldAlert,
} from "lucide-react";
import { NotificationItem, User } from "../types";

export type NavTab =
  | "cases"
  | "tickets"
  | "knowledge"
  | "observability"
  | "evals"
  | "sandbox";

interface Props {
  activeTab: NavTab;
  setActiveTab: (t: NavTab) => void;
  user: User;
  demoUsers: User[];
  onSwitchPersona: (email: string) => void;
  onLogout: () => void;
  notifications: NotificationItem[];
  unreadCount: number;
  onOpenNotifications: () => void;
}

export const Sidebar: React.FC<Props> = ({
  activeTab,
  setActiveTab,
  user,
  demoUsers,
  onSwitchPersona,
  onLogout,
  unreadCount,
  onOpenNotifications,
}) => {
  const canOps = ["pm", "engineer", "admin"].includes(user.role);

  const items: { id: NavTab; label: string; icon: React.ReactNode; show: boolean }[] = [
    { id: "cases", label: "Cases & Inbox", icon: <Inbox size={16} />, show: true },
    { id: "tickets", label: "Engineering Tickets", icon: <CheckSquare size={16} />, show: true },
    { id: "knowledge", label: "Knowledge Base", icon: <BookOpen size={16} />, show: true },
    { id: "observability", label: "Observability & Audit", icon: <Activity size={16} />, show: canOps },
    { id: "evals", label: "AI Evaluations", icon: <FlaskConical size={16} />, show: true },
    { id: "sandbox", label: "Sandbox & Faults", icon: <ShieldAlert size={16} />, show: true },
  ];

  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-icon">R</div>
        <div>
          <div className="brand-title">ResolveAI</div>
          <div className="brand-sub">Autonomous Product &amp; Eng</div>
        </div>
      </div>

      <nav className="nav-list">
        {items
          .filter((i) => i.show)
          .map((item) => (
            <button
              key={item.id}
              className={`nav-btn ${activeTab === item.id ? "active" : ""}`}
              onClick={() => setActiveTab(item.id)}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
        <button className="nav-btn" onClick={onOpenNotifications}>
          <Bell size={16} />
          <span>Notifications</span>
          {unreadCount > 0 && (
            <span
              className="badge badge-danger"
              style={{ marginLeft: "auto", fontSize: 10, padding: "1px 6px" }}
            >
              {unreadCount}
            </span>
          )}
        </button>
      </nav>

      <div className="sidebar-footer">
        <div className="persona-box">
          <div style={{ fontSize: 11, color: "#94a3b8", textTransform: "uppercase" }}>
            Signed in as
          </div>
          <div style={{ fontWeight: 600, color: "#fff", marginTop: 2 }}>{user.name}</div>
          <div style={{ fontSize: 12, color: "#93c5fd" }}>
            {user.role.toUpperCase()} • {user.team}
          </div>
          {demoUsers.length > 0 && (
            <select
              aria-label="Switch demo persona"
              value={user.email}
              onChange={(e) => onSwitchPersona(e.target.value)}
            >
              {demoUsers.map((du) => (
                <option key={du.email} value={du.email}>
                  Switch: {du.name} ({du.role})
                </option>
              ))}
            </select>
          )}
        </div>
        <button
          className="nav-btn"
          style={{ color: "#fca5a5" }}
          onClick={onLogout}
        >
          <LogOut size={15} />
          <span>Sign out</span>
        </button>
      </div>
    </aside>
  );
};
