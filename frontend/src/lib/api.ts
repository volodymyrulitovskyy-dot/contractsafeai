/**
 * API client for ContractSaveAI backend.
 */

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").trim();

class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("token");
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
    headers,
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: "Unknown error" }));
    throw new ApiError(error.detail || "Request failed", response.status);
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

// Contracts
export async function getContracts(params?: {
  page?: number;
  page_size?: number;
  status?: string;
  search?: string;
}) {
  const query = new URLSearchParams();
  if (params?.page) query.set("page", String(params.page));
  if (params?.page_size) query.set("page_size", String(params.page_size));
  if (params?.status) query.set("status", params.status);
  if (params?.search) query.set("search", params.search);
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

export async function startSourceSync(payload: SourceSyncRequest) {
  return request<SourceSyncStartResponse>("/api/v1/documents/sync", {
    method: "POST",
    body: JSON.stringify(payload),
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
