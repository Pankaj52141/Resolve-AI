export type UserRole = "requester" | "stakeholder" | "pm" | "engineer" | "admin";

export interface User {
  id: number;
  email: string;
  name: string;
  role: UserRole;
  team: string;
}

export interface CaseSummary {
  id: number;
  title: string;
  requester_id: number;
  requester_name: string;
  status: string;
  category: string | null;
  category_confidence: number | null;
  category_rationale: string | null;
  priority: string;
  summary: string;
  awaiting: string;
  duplicate_of_id: number | null;
  fix_attempts: number;
  cost_usd: number;
  tokens: number;
  reopen_count: number;
  agent_running: boolean;
  last_run_status: string | null;
  created_at: string;
  updated_at: string;
  last_activity_at: string;
}

export interface CaseDetailData {
  case: CaseSummary & {
    facts: Record<string, { value: string; source?: string; previous?: string; updated?: string }>;
    open_questions: string[];
    investigation: {
      expected_behavior?: string;
      actual_behavior?: string;
      reproduction?: string;
      root_cause?: string;
      impact?: string;
      hypotheses?: { id: string; statement: string; status: string; evidence?: string }[];
    };
    resolution: string;
  };
  participants: { user_id: number; name: string; email: string; role: UserRole; role_in_case: string }[];
  messages: {
    id: number;
    author_type: string;
    author_id: number | null;
    author_name: string;
    content: string;
    meta: Record<string, any>;
    created_at: string;
  }[];
  classification_history: {
    id: number;
    category: string;
    confidence: number;
    rationale: string;
    evidence: string[];
    previous_category: string | null;
    change_reason: string;
    decided_by: string;
    created_at: string;
  }[];
  prd: {
    id: number;
    status: string;
    version: number;
    content: Record<string, any>;
    updated_at: string;
  } | null;
  prd_versions: {
    version: number;
    content: Record<string, any>;
    change_note: string;
    author: string;
    created_at: string;
  }[];
  decisions: {
    id: number;
    key: string;
    statement: string;
    stakeholder_name: string;
    status: string;
    rationale: string;
    created_at: string;
  }[];
  conflicts: {
    id: number;
    key: string;
    description: string;
    options: string[];
    status: string;
    resolution: string;
    resolved_by: string;
    created_at: string;
  }[];
  approvals: {
    id: number;
    subject: string;
    subject_version: number;
    approver_id: number;
    approver_name: string;
    approver_role: string;
    status: string;
    comment: string;
    requested_at: string;
    decided_at: string | null;
  }[];
  tickets: TicketItem[];
  pull_requests: {
    id: number;
    title: string;
    description: string;
    diff: string;
    files: string[];
    status: string;
    test_summary: string;
    external_url: string;
    reviewed_by: string;
    review_comment: string;
    created_at: string;
  }[];
  fix_attempts: {
    id: number;
    attempt_no: number;
    hypothesis: string;
    file_path: string;
    diff: string;
    test_result: string;
    test_output: string;
    created_at: string;
  }[];
  test_runs: {
    id: number;
    kind: string;
    passed: number;
    failed: number;
    errors: number;
    failed_tests: string[];
    infra_error: boolean;
    output: string;
    created_at: string;
  }[];
  agent_runs: {
    id: number;
    trigger: string;
    status: string;
    steps: number;
    error: string;
    cost_usd: number;
    started_at: string;
    finished_at: string | null;
  }[];
  tool_calls: {
    id: number;
    run_id: number | null;
    tool: string;
    args: Record<string, any>;
    result: string;
    ok: boolean;
    latency_ms: number;
    created_at: string;
  }[];
  feedback: {
    id: number;
    target: string;
    rating: number;
    correction: string;
    comment: string;
    message_id: number | null;
    created_at: string;
  }[];
  audit_events: {
    id: number;
    actor_type: string;
    actor: string;
    action: string;
    details: Record<string, any>;
    created_at: string;
  }[];
}

export interface TicketItem {
  id: number;
  case_id?: number;
  case_title?: string;
  title: string;
  description: string;
  type: string;
  status: string;
  priority: string;
  assignee_id: number | null;
  assignee_name: string;
  assignee_role: string;
  acceptance_criteria: string[];
  depends_on: number[];
  blocker_note: string;
  created_at: string;
  updated_at?: string;
}

export interface KnowledgeItem {
  id: number;
  kind: string;
  title: string;
  content: string;
  tags?: string[];
  source: string;
  authority: number | string;
  status: string;
  superseded_by_id?: number | null;
  effective_date: string;
  created_by?: string;
  use_count?: number;
  warning?: string;
}

export interface NotificationItem {
  id: number;
  case_id: number | null;
  kind: string;
  message: string;
  read: boolean;
  created_at: string;
}

export interface ScenarioSpec {
  id: string;
  title: string;
  badge: string;
  starter_prompt: string;
  recommended_persona: string;
  what_to_watch: string;
  follow_up_hint: string;
}
