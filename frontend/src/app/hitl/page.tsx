"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import AppShell from "@/components/layout/AppShell";
import toast from "react-hot-toast";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function fetchApi(path: string, options?: RequestInit) {
  const token = localStorage.getItem("token");
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      ...options?.headers,
    },
  });
  if (!res.ok) throw new Error("Failed to fetch");
  return res.json();
}

export default function HITLPage() {
  const [queue, setQueue] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [selectedFields, setSelectedFields] = useState<Set<string>>(new Set());
  const [approving, setApproving] = useState(false);

  useEffect(() => {
    loadQueue();
  }, []);

  async function loadQueue() {
    try {
      const data = await fetchApi("/api/v1/hitl/queue");
      setQueue(data);
    } catch {
      toast.error("Failed to load review queue");
    } finally {
      setLoading(false);
    }
  }

  const toggleField = (id: string) => {
    setSelectedFields((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const selectAll = () => {
    if (!queue?.pending_fields) return;
    if (selectedFields.size === queue.pending_fields.length) {
      setSelectedFields(new Set());
    } else {
      setSelectedFields(new Set(queue.pending_fields.map((f: any) => f.id)));
    }
  };

  const bulkApprove = async () => {
    if (selectedFields.size === 0) return;
    setApproving(true);
    try {
      const ids = Array.from(selectedFields);
      const params = ids.map((id) => `field_ids=${id}`).join("&");
      await fetchApi(`/api/v1/fields/bulk-approve?${params}`, { method: "POST" });
      toast.success(`Approved ${ids.length} fields`);
      setSelectedFields(new Set());
      loadQueue();
    } catch {
      toast.error("Bulk approve failed");
    } finally {
      setApproving(false);
    }
  };

  const rerunExtraction = async (contractId: string) => {
    try {
      await fetchApi(`/api/v1/contracts/${contractId}/re-extract`, {
        method: "POST",
      });
      toast.success("Re-extraction queued");
      loadQueue();
    } catch {
      toast.error("Re-extraction failed");
    }
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-gray-900">
            HITL Control Center
          </h1>
          {selectedFields.size > 0 && (
            <button
              onClick={bulkApprove}
              disabled={approving}
              className="px-4 py-2 text-sm bg-green-600 text-white rounded-lg hover:bg-green-700 disabled:opacity-50"
            >
              {approving
                ? "Approving..."
                : `Approve Selected (${selectedFields.size})`}
            </button>
          )}
        </div>

        {loading ? (
          <div className="text-center py-12">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600 mx-auto" />
          </div>
        ) : (
          <>
            {/* Stats */}
            <div className="grid grid-cols-2 gap-4">
              <div className="bg-yellow-50 border border-yellow-200 rounded-xl p-4">
                <p className="text-2xl font-bold text-yellow-800">
                  {queue?.total_pending_fields || 0}
                </p>
                <p className="text-sm text-yellow-600">Fields Needing Review</p>
              </div>
              <div className="bg-red-50 border border-red-200 rounded-xl p-4">
                <p className="text-2xl font-bold text-red-800">
                  {queue?.total_failed_runs || 0}
                </p>
                <p className="text-sm text-red-600">Failed Extractions</p>
              </div>
            </div>

            {/* Pending Fields */}
            {queue?.pending_fields?.length > 0 && (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-lg font-semibold text-gray-800">
                    Pending Fields
                  </h2>
                  <button
                    onClick={selectAll}
                    className="text-sm text-primary-600 hover:text-primary-700"
                  >
                    {selectedFields.size === queue.pending_fields.length
                      ? "Deselect All"
                      : "Select All"}
                  </button>
                </div>

                <div className="space-y-2">
                  {queue.pending_fields.map((field: any) => (
                    <div
                      key={field.id}
                      className={`rounded-lg border p-3 flex items-start gap-3 ${
                        selectedFields.has(field.id)
                          ? "border-green-300 bg-green-50"
                          : "border-gray-200 bg-white"
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={selectedFields.has(field.id)}
                        onChange={() => toggleField(field.id)}
                        className="mt-1"
                      />
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-gray-900">
                            {field.field_name}
                          </span>
                          {field.confidence && (
                            <span
                              className={`text-xs px-2 py-0.5 rounded-full ${
                                field.confidence >= 0.7
                                  ? "bg-green-100 text-green-700"
                                  : field.confidence >= 0.5
                                  ? "bg-yellow-100 text-yellow-700"
                                  : "bg-red-100 text-red-700"
                              }`}
                            >
                              {(field.confidence * 100).toFixed(0)}%
                            </span>
                          )}
                        </div>
                        <p className="text-sm text-gray-600 mt-0.5">
                          {field.field_value}
                        </p>
                        {field.source_snippet && (
                          <p className="text-xs text-gray-400 mt-1 italic truncate">
                            Source: &quot;{field.source_snippet}&quot;
                            {field.page_number && ` (p.${field.page_number})`}
                          </p>
                        )}
                        <Link
                          href={`/contracts/${field.contract_id}`}
                          className="text-xs text-primary-600 hover:underline mt-1 inline-block"
                        >
                          View Contract
                        </Link>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Failed Extractions */}
            {queue?.failed_extractions?.length > 0 && (
              <div className="space-y-3">
                <h2 className="text-lg font-semibold text-gray-800">
                  Failed Extractions
                </h2>
                <div className="space-y-2">
                  {queue.failed_extractions.map((run: any) => (
                    <div
                      key={run.id}
                      className="rounded-lg border border-red-200 bg-red-50 p-3 flex items-center justify-between"
                    >
                      <div>
                        <p className="font-medium text-red-800">
                          {run.status === "failed" ? "Failed" : "Partial"}{" "}
                          Extraction
                        </p>
                        <p className="text-sm text-red-600">
                          {run.error_message ||
                            `Confidence: ${((run.confidence_score || 0) * 100).toFixed(0)}%`}
                        </p>
                        {run.completed_at && (
                          <p className="text-xs text-red-400">
                            {new Date(run.completed_at).toLocaleDateString()}
                          </p>
                        )}
                      </div>
                      <button
                        onClick={() => rerunExtraction(run.contract_id)}
                        className="px-3 py-1.5 text-sm bg-red-600 text-white rounded-lg hover:bg-red-700"
                      >
                        Re-run
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Empty state */}
            {!queue?.pending_fields?.length &&
              !queue?.failed_extractions?.length && (
                <div className="text-center py-12 text-gray-500">
                  <p className="text-lg">All caught up!</p>
                  <p className="text-sm mt-1">
                    No fields need review and no extractions have failed.
                  </p>
                </div>
              )}
          </>
        )}
      </div>
    </AppShell>
  );
}
