"use client";

import { useState, useEffect } from "react";
import AppShell from "@/components/layout/AppShell";
import {
  getReviews,
  getReviewCounts,
  updateReview,
  bulkApproveReviews,
  getHitlQueue,
  bulkApproveFields,
  rerunContractExtraction,
  type HitlQueueResponse,
} from "@/lib/api";
import toast from "react-hot-toast";
import Link from "next/link";
import { sanitizeDisplayContractName, sanitizeDisplayCustomer } from "@/lib/utils";

export default function ReviewPage() {
  const [reviews, setReviews] = useState<any[]>([]);
  const [counts, setCounts] = useState<any>({ total: 0, by_type: {} });
  const [hitlQueue, setHitlQueue] = useState<HitlQueueResponse>({
    pending_fields: [],
    failed_extractions: [],
    total_pending_fields: 0,
    total_failed_runs: 0,
  });
  const [filter, setFilter] = useState("pending");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [selectedFields, setSelectedFields] = useState<Set<string>>(new Set());
  const [reevaluatingContracts, setReevaluatingContracts] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function load() {
      setLoading(true);
      try {
        const [r, c, h] = await Promise.all([
          getReviews(filter),
          getReviewCounts(),
          getHitlQueue(100),
        ]);
        setReviews(r);
        setCounts(c);
        setHitlQueue(h);
      } catch (err: any) {
        toast.error(err.message || "Failed to load review queue");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [filter]);

  const handleAction = async (id: string, status: string) => {
    try {
      await updateReview(id, status);
      setReviews(reviews.filter((r) => r.id !== id));
      setCounts({ ...counts, total: counts.total - 1 });
      toast.success(`Review ${status}`);
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  const handleBulkApprove = async () => {
    const ids = Array.from(selected);
    if (ids.length === 0) return;
    try {
      await bulkApproveReviews(ids);
      setReviews(reviews.filter((r) => !selected.has(r.id)));
      setSelected(new Set());
      toast.success(`Approved ${ids.length} items`);
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  const handleBulkApproveFields = async () => {
    const ids = Array.from(selectedFields);
    if (ids.length === 0) return;
    try {
      await bulkApproveFields(ids);
      setSelectedFields(new Set());
      const refreshed = await getHitlQueue(100);
      setHitlQueue(refreshed);
      toast.success(`Approved ${ids.length} extracted field(s)`);
    } catch (err: any) {
      toast.error(err.message || "Failed to approve fields");
    }
  };

  const toggleSelect = (id: string) => {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setSelected(next);
  };

  const toggleFieldSelect = (id: string) => {
    const next = new Set(selectedFields);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setSelectedFields(next);
  };

  const toggleAll = () => {
    if (selected.size === reviews.length) {
      setSelected(new Set());
    } else {
      setSelected(new Set(reviews.map((r) => r.id)));
    }
  };

  const toggleAllFields = () => {
    if (selectedFields.size === hitlQueue.pending_fields.length) {
      setSelectedFields(new Set());
    } else {
      setSelectedFields(new Set(hitlQueue.pending_fields.map((f) => f.id)));
    }
  };

  const rerunWithAi = async (contractId: string) => {
    if (!contractId || reevaluatingContracts.has(contractId)) return;
    setReevaluatingContracts((prev) => new Set(prev).add(contractId));
    try {
      const res = await rerunContractExtraction(contractId);
      const skipped = Number(res.documents_skipped_active || 0);
      toast.success(
        skipped > 0
          ? `Queued ${res.documents_queued} doc(s), skipped ${skipped} active`
          : `Queued ${res.documents_queued} document(s) for AI re-evaluation`
      );
      const refreshed = await getHitlQueue(100);
      setHitlQueue(refreshed);
    } catch (err: any) {
      toast.error(err.message || "Failed to re-evaluate with AI");
    } finally {
      setReevaluatingContracts((prev) => {
        const next = new Set(prev);
        next.delete(contractId);
        return next;
      });
    }
  };

  const priorityColor: Record<string, string> = {
    critical: "bg-red-100 text-red-800",
    high: "bg-orange-100 text-orange-800",
    medium: "bg-yellow-100 text-yellow-800",
    low: "bg-gray-100 text-gray-600",
  };

  const renderFieldValue = (field: any) => {
    if (field.field_name === "customer_name") {
      return sanitizeDisplayCustomer(field.field_value) || "-";
    }
    if (field.field_name === "contract_name") {
      return sanitizeDisplayContractName(field.field_value) || "Untitled Contract";
    }
    return field.field_value || "-";
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">Review Queue</h1>
            <p className="text-sm text-gray-500 mt-1">
              {counts.total} pending review task(s)
            </p>
          </div>
          <div className="flex items-center gap-2">
            {selectedFields.size > 0 && filter === "pending" && (
              <button
                onClick={handleBulkApproveFields}
                className="px-4 py-2 bg-green-600 text-white text-sm rounded-lg hover:bg-green-700"
              >
                Approve Selected Fields ({selectedFields.size})
              </button>
            )}
            {selected.size > 0 && (
              <button
                onClick={handleBulkApprove}
                className="px-4 py-2 bg-green-600 text-white text-sm rounded-lg hover:bg-green-700"
              >
                Approve Selected Reviews ({selected.size})
              </button>
            )}
          </div>
        </div>

        {/* Filter tabs */}
        <div className="flex gap-2">
          {["pending", "approved", "rejected"].map((s) => (
            <button
              key={s}
              onClick={() => setFilter(s)}
              className={`px-3 py-1.5 text-sm rounded-lg ${
                filter === s
                  ? "bg-primary-100 text-primary-700"
                  : "bg-gray-100 text-gray-600 hover:bg-gray-200"
              }`}
            >
              {s.charAt(0).toUpperCase() + s.slice(1)}
            </button>
          ))}
        </div>

        {filter === "pending" && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-yellow-200 bg-yellow-50 p-3">
              <p className="text-xl font-semibold text-yellow-900">{hitlQueue.total_pending_fields}</p>
              <p className="text-xs text-yellow-700">Extracted fields needing review</p>
            </div>
            <div className="rounded-xl border border-red-200 bg-red-50 p-3">
              <p className="text-xl font-semibold text-red-900">{hitlQueue.total_failed_runs}</p>
              <p className="text-xs text-red-700">Failed/partial extraction runs</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <p className="text-xl font-semibold text-slate-900">{counts.total}</p>
              <p className="text-xs text-slate-600">Review tasks in queue</p>
            </div>
          </div>
        )}

        {/* Type counts */}
        <div className="flex gap-3">
          {Object.entries(counts.by_type || {}).map(([type, count]: any) => (
            <span key={type} className="text-xs bg-gray-100 px-2 py-1 rounded">
              {type}: {count}
            </span>
          ))}
        </div>

        {loading ? (
          <div className="text-center py-12">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600 mx-auto" />
          </div>
        ) : (
          <div className="space-y-6">
            {filter === "pending" && hitlQueue.pending_fields.length > 0 && (
              <div className="rounded-xl border border-gray-200 bg-white p-4">
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-gray-900">Field Verification Queue</h2>
                  <button
                    type="button"
                    onClick={toggleAllFields}
                    className="text-xs text-primary-600 hover:underline"
                  >
                    {selectedFields.size === hitlQueue.pending_fields.length ? "Deselect all" : "Select all"}
                  </button>
                </div>
                <div className="space-y-2">
                  {hitlQueue.pending_fields.map((field) => (
                    <div key={field.id} className="flex items-start gap-3 rounded-lg border border-gray-100 bg-gray-50 p-3">
                      <input
                        type="checkbox"
                        checked={selectedFields.has(field.id)}
                        onChange={() => toggleFieldSelect(field.id)}
                        className="mt-1 rounded"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <p className="text-sm font-medium text-gray-900">{field.field_name}</p>
                          {typeof field.confidence === "number" && (
                            <span className="rounded-full bg-yellow-100 px-2 py-0.5 text-xs text-yellow-800">
                              {(field.confidence * 100).toFixed(0)}%
                            </span>
                          )}
                        </div>
                        <p className="mt-0.5 text-sm text-gray-600">{renderFieldValue(field)}</p>
                        {field.source_snippet && (
                          <p className="mt-0.5 truncate text-xs text-gray-500">
                            Source: {field.source_snippet}
                            {field.page_number ? ` (p.${field.page_number})` : ""}
                          </p>
                        )}
                        <Link href={`/contracts/${field.contract_id}`} className="mt-1 inline-block text-xs text-primary-600 hover:underline">
                          Open contract
                        </Link>
                        <button
                          type="button"
                          onClick={() => rerunWithAi(field.contract_id)}
                          disabled={reevaluatingContracts.has(field.contract_id)}
                          className="ml-3 mt-1 inline-flex rounded-md border border-primary-200 bg-primary-50 px-2 py-1 text-xs font-medium text-primary-700 hover:bg-primary-100 disabled:opacity-60"
                        >
                          {reevaluatingContracts.has(field.contract_id) ? "Re-evaluating..." : "Re-evaluate with AI"}
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {filter === "pending" && hitlQueue.failed_extractions.length > 0 && (
              <div className="rounded-xl border border-red-200 bg-red-50 p-4">
                <div className="mb-2 flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-red-900">Failed/Partial Extractions</h2>
                  <Link href="/hitl" className="text-xs text-red-700 hover:underline">
                    Open Human Review Center
                  </Link>
                </div>
                <div className="space-y-2">
                  {hitlQueue.failed_extractions.map((run) => (
                    <div key={run.id} className="rounded-lg border border-red-100 bg-white p-3">
                      <p className="text-sm font-medium text-red-900">
                        {run.status === "failed" ? "Failed extraction" : "Partial extraction"}
                      </p>
                      <p className="mt-0.5 text-xs text-red-700">
                        {run.error_message || `Confidence ${(Number(run.confidence_score || 0) * 100).toFixed(0)}%`}
                      </p>
                      <div className="mt-1 flex items-center gap-3">
                        <Link href={`/contracts/${run.contract_id}`} className="inline-block text-xs text-red-700 hover:underline">
                          Open contract
                        </Link>
                        <button
                          type="button"
                          onClick={() => rerunWithAi(run.contract_id)}
                          disabled={reevaluatingContracts.has(run.contract_id)}
                          className="inline-flex rounded-md border border-red-300 bg-white px-2 py-1 text-xs font-medium text-red-700 hover:bg-red-100 disabled:opacity-60"
                        >
                          {reevaluatingContracts.has(run.contract_id) ? "Re-evaluating..." : "Re-evaluate with AI"}
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {reviews.length > 0 ? (
              <div className="space-y-3">
                <div className="flex items-center gap-2 px-2">
                  <input
                    type="checkbox"
                    checked={selected.size === reviews.length}
                    onChange={toggleAll}
                    className="rounded"
                  />
                  <span className="text-xs text-gray-500">Select all review tasks</span>
                </div>
                {reviews.map((r) => (
                  <div key={r.id} className="bg-white rounded-xl shadow-sm p-4 flex items-start gap-4">
                    <input
                      type="checkbox"
                      checked={selected.has(r.id)}
                      onChange={() => toggleSelect(r.id)}
                      className="mt-1 rounded"
                    />
                    <div className="flex-1">
                      <div className="flex items-center gap-2">
                        <span className={`text-xs px-2 py-0.5 rounded-full ${priorityColor[r.priority] || ""}`}>
                          {r.priority}
                        </span>
                        <span className="text-xs text-gray-400">{r.review_type}</span>
                      </div>
                      <h3 className="font-medium text-sm mt-1">{r.title}</h3>
                      {r.description && (
                        <p className="text-xs text-gray-500 mt-1">{r.description}</p>
                      )}
                      {r.contract_id && (
                        <Link href={`/contracts/${r.contract_id}`} className="text-xs text-primary-600 hover:underline mt-1 inline-block">
                          View contract
                        </Link>
                      )}
                    </div>
                    {filter === "pending" && (
                      <div className="flex gap-2">
                        <button
                          onClick={() => handleAction(r.id, "approved")}
                          className="px-3 py-1.5 text-xs bg-green-50 text-green-700 rounded-lg hover:bg-green-100"
                        >
                          Approve
                        </button>
                        <button
                          onClick={() => handleAction(r.id, "rejected")}
                          className="px-3 py-1.5 text-xs bg-red-50 text-red-700 rounded-lg hover:bg-red-100"
                        >
                          Reject
                        </button>
                        <button
                          onClick={() => handleAction(r.id, "skipped")}
                          className="px-3 py-1.5 text-xs bg-gray-50 text-gray-700 rounded-lg hover:bg-gray-100"
                        >
                          Skip
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            ) : filter === "pending" && (hitlQueue.pending_fields.length > 0 || hitlQueue.failed_extractions.length > 0) ? (
              <div className="rounded-xl border border-gray-200 bg-white p-5 text-sm text-gray-600">
                No classic review tasks right now. Use the field and extraction queues above.
              </div>
            ) : (
              <div className="text-center py-12 text-gray-500">
                No {filter} reviews
              </div>
            )}
          </div>
        )}

        {!loading && filter !== "pending" && reviews.length === 0 && (
          <div className="text-center py-2 text-xs text-gray-400">
            Pending field verification items are available under the Pending tab.
          </div>
        )}
      </div>
    </AppShell>
  );
}
