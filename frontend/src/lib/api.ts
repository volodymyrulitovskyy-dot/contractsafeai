/**
 * API client for contract.AI backend.
 */

import { getValidStoredToken, recoverFromAuthFailure } from "./auth-session";

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").trim();

class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function getToken(): string | null {
  return getValidStoredToken();
}

async function request<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string>),
  };

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  // Don't set Content-Type for FormData (browser sets it with boundary)
  if (!(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers,
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: "Unknown error" }));
    const detail = error.detail || "Request failed";
    const recovered = recoverFromAuthFailure(response.status, detail);
    throw new ApiError(
      recovered ? "Session expired. Please sign in again." : detail,
      response.status
    );
  }

  return response.json();
}

// Auth
export async function signup(data: {
  email: string;
  password: string;
  full_name: string;
  organization_name: string;
}) {
  return request<{
    access_token: string;
    user_id: string;
    tenant_id: string;
    role: string;
    expires_in: number;
  }>("/api/v1/auth/signup", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

export async function login(email: string, password: string) {
  return request<{
    access_token: string;
    user_id: string;
    tenant_id: string;
    role: string;
    expires_in: number;
  }>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export async function auth0Login(idToken: string, organizationName?: string) {
  return request<{
    access_token: string;
    user_id: string;
    tenant_id: string;
    role: string;
    expires_in: number;
  }>("/api/v1/auth/auth0/login", {
    method: "POST",
    body: JSON.stringify({
      id_token: idToken,
      organization_name: organizationName,
    }),
  });
}

export type AuthProfile = {
  id: string;
  email: string;
  full_name: string;
  role: string;
  tenant_id: string;
  is_active: boolean;
};

export async function getCurrentUserProfile() {
  return request<AuthProfile>("/api/v1/auth/me");
}

export async function logoutSession() {
  return request<{ status: string }>("/api/v1/auth/logout", {
    method: "POST",
  });
}

// Contracts
export async function getContracts(params?: {
  page?: number;
  page_size?: number;
  status?: string;
  search?: string;
  processed_only?: boolean;
}) {
  const query = new URLSearchParams();
  if (params?.page) query.set("page", String(params.page));
  if (params?.page_size) query.set("page_size", String(params.page_size));
  if (params?.status) query.set("status", params.status);
  if (params?.search) query.set("search", params.search);
  if (params?.processed_only) query.set("processed_only", "true");
  return request<{
    items: any[];
    total: number;
    page: number;
    page_size: number;
    total_pages: number;
  }>(`/api/v1/contracts?${query}`);
}

export async function getContract(id: string) {
  return request<any>(`/api/v1/contracts/${id}`);
}

export async function updateContract(id: string, data: Record<string, any>) {
  return request<any>(`/api/v1/contracts/${id}`, {
    method: "PATCH",
    body: JSON.stringify(data),
  });
}

export async function getExtractedFields(contractId: string) {
  return request<any[]>(`/api/v1/contracts/${contractId}/fields`);
}

export async function rerunContractExtraction(contractId: string) {
  return request<{
    status: string;
    mode?: "queue" | "inline" | string;
    contract_id: string;
    documents_queued: number;
    documents_skipped_active?: number;
    jobs: Array<{ document_id: string; job_id: string | null }>;
  }>(`/api/v1/contracts/${contractId}/re-extract`, {
    method: "POST",
  });
}

export async function rerunAllContractsExtraction(includePendingOnly = false) {
  const query = new URLSearchParams();
  if (includePendingOnly) {
    query.set("include_pending_only", "true");
  }
  return request<{
    status: string;
    mode: "queue" | "inline" | string;
    contracts_total: number;
    contracts_queued: number;
    contracts_without_documents: number;
    contracts_all_active: number;
    documents_total: number;
    documents_queued: number;
    documents_skipped_active: number;
    jobs: Array<{ contract_id: string; document_id: string; job_id: string | null }>;
  }>(`/api/v1/contracts/re-extract-all?${query.toString()}`, {
    method: "POST",
  });
}

export async function updateExtractedField(contractId: string, fieldId: string, value: string) {
  const query = new URLSearchParams({ value });
  return request<{ status: string; field_id: string }>(
    `/api/v1/contracts/${contractId}/fields/${fieldId}?${query.toString()}`,
    { method: "PATCH" }
  );
}

export type ExtractionProfileField = {
  key: string;
  label: string;
  type: "string" | "long_text" | "number" | "date" | "boolean";
  enabled: boolean;
  description?: string;
  source?: "standard" | "custom";
};

export type ExtractionProfile = {
  fields: ExtractionProfileField[];
  tables: {
    billing_milestones: boolean;
    revenue_milestones: boolean;
    deliverables: boolean;
    obligations: boolean;
  };
  capture_notes?: string;
};

export async function getExtractionProfile() {
  return request<ExtractionProfile>("/api/v1/extraction/profile");
}

export async function updateExtractionProfile(payload: ExtractionProfile) {
  return request<ExtractionProfile>("/api/v1/extraction/profile", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

// Documents
export async function uploadDocuments(
  files: File[],
  contractId?: string
) {
  const formData = new FormData();
  files.forEach((file) => formData.append("files", file));

  const query = contractId ? `?contract_id=${contractId}` : "";
  return request<{
    uploaded: number;
    skipped_duplicates: number;
    documents: any[];
  }>(`/api/v1/documents/upload${query}`, {
    method: "POST",
    body: formData,
  });
}

export async function getDocumentStatus(documentIds?: string[]) {
  const query = documentIds ? `?document_ids=${documentIds.join(",")}` : "";
  return request<any[]>(`/api/v1/documents/status${query}`);
}

export type SourceSyncRequest = {
  source_type: "google_drive" | "desktop_path";
  source: string;
  recursive?: boolean;
  max_files?: number;
  contract_id?: string;
};

export type SourceSyncSummary = {
  discovered_files: number;
  processed_files: number;
  uploaded_files: number;
  queued_for_ingestion: number;
  skipped_duplicates: number;
  failed_files: number;
  failed_items: string[];
};

export type SourceSyncStartResponse = {
  mode: "queue" | "inline";
  status: string;
  message: string;
  job_id?: string | null;
  result?: SourceSyncSummary;
};

export type SourceSyncStatusResponse = {
  job_id: string;
  status: string;
  source_type?: "google_drive" | "desktop_path";
  source?: string;
  progress_current: number;
  progress_total: number;
  message?: string;
  error?: string;
  started_at?: string;
  updated_at?: string;
  finished_at?: string;
  result?: SourceSyncSummary;
};

export type InlineIngestionProcessResponse = {
  mode: "inline" | "queue";
  status: "processed" | "busy" | "idle" | "managed_by_worker" | string;
  message?: string;
  document_id?: string;
  processing_status?: string;
};

export async function startSourceSync(payload: SourceSyncRequest) {
  return request<SourceSyncStartResponse>("/api/v1/documents/sync", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function processNextInlineDocument() {
  return request<InlineIngestionProcessResponse>("/api/v1/documents/process-next", {
    method: "POST",
  });
}

export async function getSourceSyncStatus(jobId: string) {
  return request<SourceSyncStatusResponse>(`/api/v1/documents/sync/${jobId}`);
}

// Search
export async function searchContracts(query: string, searchType = "hybrid") {
  return request<{
    results: any[];
    total: number;
    query: string;
    search_type: string;
  }>("/api/v1/search", {
    method: "POST",
    body: JSON.stringify({ query, search_type: searchType }),
  });
}

// Chat
export async function chatWithContracts(
  message: string,
  contractId?: string,
  history: { role: string; content: string }[] = []
) {
  return request<{
    answer: string;
    citations: any[];
    retrieval_confidence: number;
    model_used: string;
  }>("/api/v1/chat", {
    method: "POST",
    body: JSON.stringify({
      message,
      contract_id: contractId,
      conversation_history: history,
    }),
  });
}

// Reviews
export async function getReviews(status = "pending", reviewType?: string) {
  const query = new URLSearchParams({ status });
  if (reviewType) query.set("review_type", reviewType);
  return request<any[]>(`/api/v1/reviews?${query}`);
}

export async function getReviewCounts() {
  return request<{ total: number; by_type: Record<string, number> }>(
    "/api/v1/reviews/counts"
  );
}

export async function updateReview(
  reviewId: string,
  status: string,
  resolution?: Record<string, any>
) {
  return request<any>(`/api/v1/reviews/${reviewId}`, {
    method: "PATCH",
    body: JSON.stringify({ status, resolution }),
  });
}

export async function bulkApproveReviews(reviewIds: string[]) {
  return request<any>("/api/v1/reviews/bulk-approve", {
    method: "POST",
    body: JSON.stringify(reviewIds),
  });
}

export type HitlPendingField = {
  id: string;
  contract_id: string;
  field_name: string;
  field_value: string | null;
  confidence: number | null;
  source_snippet: string | null;
  page_number: number | null;
};

export type HitlFailedExtraction = {
  id: string;
  contract_id: string;
  status: string;
  confidence_score: number | null;
  error_message: string | null;
  completed_at: string | null;
};

export type HitlQueueResponse = {
  pending_fields: HitlPendingField[];
  failed_extractions: HitlFailedExtraction[];
  total_pending_fields: number;
  total_failed_runs: number;
};

export async function getHitlQueue(limit = 50) {
  const query = new URLSearchParams({ limit: String(limit) });
  return request<HitlQueueResponse>(`/api/v1/hitl/queue?${query.toString()}`);
}

export async function bulkApproveFields(fieldIds: string[]) {
  const query = new URLSearchParams();
  fieldIds.forEach((id) => query.append("field_ids", id));
  return request<{ approved: number; total_requested: number }>(
    `/api/v1/fields/bulk-approve?${query.toString()}`,
    { method: "POST" }
  );
}

// Settings / User Management
export type UserSettingsRecord = {
  id: string;
  email: string;
  full_name: string;
  role: "owner" | "admin" | "editor" | "approver" | "viewer";
  is_active: boolean;
  last_login?: string | null;
  created_at?: string | null;
};

export type UserCreatePayload = {
  email: string;
  full_name: string;
  role: "admin" | "editor" | "approver" | "viewer";
  password?: string;
};

export async function getSettingsUsers() {
  return request<UserSettingsRecord[]>("/api/v1/settings/users");
}

export async function createSettingsUser(payload: UserCreatePayload) {
  return request<UserSettingsRecord>("/api/v1/settings/users", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateSettingsUser(
  userId: string,
  payload: Partial<Pick<UserSettingsRecord, "role" | "is_active" | "full_name">>
) {
  return request<UserSettingsRecord>(`/api/v1/settings/users/${userId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export type ContractAccessUserRecord = UserSettingsRecord;

export type ContractAccessContractRecord = {
  id: string;
  title: string;
  status: string;
  contract_type?: string | null;
  assigned_users: Array<{
    user_id: string;
    contract_role: "admin" | "editor" | "approver" | "viewer";
  }>;
  assigned_user_ids: string[];
  restricted: boolean;
};

export type ContractAccessOverview = {
  users: ContractAccessUserRecord[];
  contracts: ContractAccessContractRecord[];
};

export async function getSettingsContractAccess() {
  return request<ContractAccessOverview>("/api/v1/settings/contracts/access");
}

export async function updateSettingsContractAccess(
  contractId: string,
  assignments: Array<{ user_id: string; contract_role: "admin" | "editor" | "approver" | "viewer" }>
) {
  return request<{
    contract_id: string;
    assigned_users: Array<{ user_id: string; contract_role: "admin" | "editor" | "approver" | "viewer" }>;
    assigned_user_ids: string[];
    restricted: boolean;
  }>(`/api/v1/settings/contracts/${contractId}/access`, {
    method: "PUT",
    body: JSON.stringify({ assignments }),
  });
}

export type WorkflowReviewer = {
  id: string;
  full_name: string;
  email: string;
  role: "owner" | "admin" | "editor" | "approver" | "viewer";
};

export async function getWorkflowReviewers() {
  return request<WorkflowReviewer[]>("/api/v1/workflow/reviewers");
}

// Contract Approval Workflow
export type ApprovalWorkflowStep = {
  id: string;
  step_order: number;
  step_type: "review" | "final_approval";
  reviewer_id: string | null;
  reviewer_name: string | null;
  reviewer_email: string | null;
  status: "pending" | "approved" | "rejected";
  decision_note?: string | null;
  decided_by?: string | null;
  decided_by_name?: string | null;
  decided_at?: string | null;
};

export type ApprovalWorkflowComment = {
  id: string;
  author_id: string | null;
  author_name: string | null;
  author_email: string | null;
  note: string;
  created_at: string;
};

export type ApprovalWorkflowRecord = {
  id: string;
  tenant_id: string;
  contract_id: string;
  contract_title: string | null;
  status: "in_review" | "approved" | "rejected" | string;
  submitted_by: string | null;
  submitted_by_name: string | null;
  final_approver_id: string | null;
  final_approver_name: string | null;
  current_step_order: number;
  notes?: string | null;
  created_at: string;
  updated_at: string;
  completed_at?: string | null;
  steps: ApprovalWorkflowStep[];
  comments: ApprovalWorkflowComment[];
};

export type ApprovalSubmitPayload = {
  steps?: { reviewer_id: string }[];
  final_approver_id?: string;
  notes?: string;
  use_default_template?: boolean;
};

export async function listApprovalWorkflows(params?: { status?: string; contract_id?: string }) {
  const query = new URLSearchParams();
  if (params?.status) query.set("status", params.status);
  if (params?.contract_id) query.set("contract_id", params.contract_id);
  return request<ApprovalWorkflowRecord[]>(`/api/v1/workflow/contracts?${query.toString()}`);
}

export async function submitApprovalWorkflow(contractId: string, payload: ApprovalSubmitPayload) {
  return request<ApprovalWorkflowRecord>(`/api/v1/workflow/contracts/${contractId}/submit`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function getApprovalWorkflow(workflowId: string) {
  return request<ApprovalWorkflowRecord>(`/api/v1/workflow/${workflowId}`);
}

export async function decideApprovalStep(
  workflowId: string,
  stepId: string,
  decision: "approved" | "rejected",
  note?: string
) {
  return request<ApprovalWorkflowRecord>(`/api/v1/workflow/${workflowId}/steps/${stepId}/decision`, {
    method: "POST",
    body: JSON.stringify({ decision, note }),
  });
}

export async function addApprovalNote(workflowId: string, note: string) {
  return request<ApprovalWorkflowComment>(`/api/v1/workflow/${workflowId}/notes`, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}

export async function getApprovalAudit(workflowId: string) {
  return request<
    {
      id: string;
      user_id: string | null;
      action: string;
      details?: Record<string, any> | null;
      timestamp: string | null;
      ip_address?: string | null;
    }[]
  >(`/api/v1/workflow/${workflowId}/audit`);
}

export type ApprovalWorkflowTemplateStep = {
  step_order: number;
  reviewer_id: string;
  reviewer_name: string | null;
  reviewer_email: string | null;
};

export type ApprovalWorkflowTemplateRecord = {
  id: string;
  tenant_id: string;
  name: string;
  steps: ApprovalWorkflowTemplateStep[];
  final_approver_id: string;
  final_approver_name: string | null;
  final_approver_email: string | null;
  notes?: string | null;
  updated_by?: string | null;
  updated_by_name?: string | null;
  created_at: string;
  updated_at: string;
};

export type ApprovalWorkflowTemplateUpdatePayload = {
  name?: string;
  steps: { reviewer_id: string }[];
  final_approver_id: string;
  notes?: string;
};

export async function getApprovalWorkflowTemplate() {
  return request<ApprovalWorkflowTemplateRecord | null>("/api/v1/workflow/template");
}

export async function updateApprovalWorkflowTemplate(payload: ApprovalWorkflowTemplateUpdatePayload) {
  return request<ApprovalWorkflowTemplateRecord>("/api/v1/workflow/template", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}
