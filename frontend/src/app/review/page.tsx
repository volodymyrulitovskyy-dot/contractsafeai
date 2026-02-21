"use client";

import { useState, useEffect } from "react";
import AppShell from "@/components/layout/AppShell";
import { getReviews, getReviewCounts, updateReview, bulkApproveReviews } from "@/lib/api";
import toast from "react-hot-toast";
import Link from "next/link";

export default function ReviewPage() {
  const [reviews, setReviews] = useState<any[]>([]);
  const [counts, setCounts] = useState<any>({ total: 0, by_type: {} });
  const [filter, setFilter] = useState("pending");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function load() {
      try {
        const [r, c] = await Promise.all([getReviews(filter), getReviewCounts()]);
        setReviews(r);
        setCounts(c);
      } catch (err: any) {
        toast.error(err.message);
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

  const toggleSelect = (id: string) => {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setSelected(next);
  };

  const toggleAll = () => {
    if (selected.size === reviews.length) {
      setSelected(new Set());
    } else {
      setSelected(new Set(reviews.map((r) => r.id)));
    }
  };

  const priorityColor: Record<string, string> = {
    critical: "bg-red-100 text-red-800",
    high: "bg-orange-100 text-orange-800",
    medium: "bg-yellow-100 text-yellow-800",
    low: "bg-gray-100 text-gray-600",
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">Review Queue</h1>
            <p className="text-sm text-gray-500 mt-1">
              {counts.total} pending reviews
            </p>
          </div>
          {selected.size > 0 && (
            <button
              onClick={handleBulkApprove}
              className="px-4 py-2 bg-green-600 text-white text-sm rounded-lg hover:bg-green-700"
            >
              Approve Selected ({selected.size})
            </button>
          )}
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
        ) : reviews.length === 0 ? (
          <div className="text-center py-12 text-gray-500">
            No {filter} reviews
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex items-center gap-2 px-2">
              <input
                type="checkbox"
                checked={selected.size === reviews.length}
                onChange={toggleAll}
                className="rounded"
              />
              <span className="text-xs text-gray-500">Select all</span>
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
        )}
      </div>
    </AppShell>
  );
}
