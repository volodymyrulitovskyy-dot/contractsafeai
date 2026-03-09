"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import AppShell from "@/components/layout/AppShell";
import { formatDate, sanitizeDisplayContractName, sanitizeDisplayCustomer } from "@/lib/utils";
import { recoverFromAuthFailure } from "@/lib/auth-session";
import toast from "react-hot-toast";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function buildAuthHeaders(extra?: Record<string, string>) {
  const headers: Record<string, string> = { ...(extra || {}) };
  if (typeof window !== "undefined") {
    const token = localStorage.getItem("token");
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }
  return headers;
}

async function fetchApi(path: string, options: RequestInit = {}) {
  const headers: Record<string, string> = buildAuthHeaders(options.headers as Record<string, string>);
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers,
  });
  if (!res.ok) {
    const error = await res.json().catch(() => ({ detail: "Failed to fetch" }));
    const detail = error.detail || "Failed to fetch";
    if (recoverFromAuthFailure(res.status, detail)) {
      throw new Error("Session expired. Please sign in again.");
    }
    throw new Error(detail);
  }
  return res.json();
}

const urgencyColors: Record<string, string> = {
  overdue: "bg-red-100 text-red-800 border-red-200",
  critical: "bg-orange-100 text-orange-800 border-orange-200",
  upcoming: "bg-yellow-100 text-yellow-800 border-yellow-200",
  future: "bg-gray-100 text-gray-600 border-gray-200",
  no_date: "bg-gray-50 text-gray-500 border-gray-100",
};

const STATUS_OPTIONS = ["active", "pending", "completed", "overdue", "escalated", "paused"];

type Reviewer = {
  id: string;
  full_name: string;
  email: string;
};

type ObligationDraft = {
  title: string;
  description: string;
  obligated_party: string;
  obligation_type: string;
  due_date: string;
  recurring: boolean;
  frequency: string;
  status: string;
  responsible_user_id: string;
  reminder_date: string;
  notes: string;
};

export default function CalendarPage() {
  const [obligations, setObligations] = useState<any[]>([]);
  const [reviewers, setReviewers] = useState<Reviewer[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("all");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [savingId, setSavingId] = useState<string | null>(null);
  const [draft, setDraft] = useState<ObligationDraft | null>(null);

  const loadCalendar = async () => {
    const data = await fetchApi("/api/v1/calendar");
    setObligations(data);
  };

  useEffect(() => {
    async function load() {
      try {
        const [calendarData, reviewerData] = await Promise.all([
          fetchApi("/api/v1/calendar"),
          fetchApi("/api/v1/workflow/reviewers").catch(() => []),
        ]);
        setObligations(calendarData);
        setReviewers(reviewerData || []);
      } catch (err: any) {
        toast.error("Failed to load calendar");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  const filtered = filter === "all"
    ? obligations
    : obligations.filter((o) => o.urgency === filter);

  const startEdit = (obligation: any) => {
    setEditingId(obligation.id);
    setDraft({
      title: obligation.title || "",
      description: obligation.description || "",
      obligated_party: obligation.obligated_party || "",
      obligation_type: obligation.obligation_type || "",
      due_date: obligation.due_date || "",
      recurring: Boolean(obligation.recurring),
      frequency: obligation.frequency || "",
      status: obligation.status || "active",
      responsible_user_id: obligation.responsible_user_id || "",
      reminder_date: obligation.reminder_date || "",
      notes: obligation.notes || "",
    });
  };

  const cancelEdit = () => {
    setEditingId(null);
    setDraft(null);
  };

  const saveEdit = async (obligationId: string) => {
    if (!draft) return;
    if (!draft.title.trim()) {
      toast.error("Title is required.");
      return;
    }

    setSavingId(obligationId);
    try {
      const payload = {
        title: draft.title.trim(),
        description: draft.description.trim() || null,
        obligated_party: draft.obligated_party.trim() || null,
        obligation_type: draft.obligation_type.trim() || null,
        due_date: draft.due_date || null,
        recurring: draft.recurring,
        frequency: draft.frequency.trim() || null,
        status: draft.status,
        responsible_user_id: draft.responsible_user_id || null,
        reminder_date: draft.reminder_date || null,
        notes: draft.notes.trim() || null,
      };

      const updated = await fetchApi(`/api/v1/calendar/obligations/${obligationId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });

      setObligations((prev) => prev.map((o) => (o.id === obligationId ? { ...o, ...updated } : o)));
      cancelEdit();
      toast.success("Obligation updated");
    } catch (err: any) {
      toast.error(err?.message || "Failed to update obligation");
      await loadCalendar().catch(() => null);
    } finally {
      setSavingId(null);
    }
  };

  const handleExport = async () => {
    try {
      const res = await fetch(`${API_BASE}/api/v1/calendar/export`, {
        credentials: "include",
        headers: buildAuthHeaders(),
      });
      if (!res.ok) {
        const error = await res.json().catch(() => ({ detail: "Export failed" }));
        const detail = error.detail || "Export failed";
        if (recoverFromAuthFailure(res.status, detail)) {
          throw new Error("Session expired. Please sign in again.");
        }
        throw new Error(detail);
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "obligations.csv";
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      toast.error("Export failed");
    }
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-gray-900">Obligation Calendar</h1>
          <button
            onClick={handleExport}
            className="px-4 py-2 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700"
          >
            Export CSV
          </button>
        </div>

        {/* Filters */}
        <div className="flex gap-2">
          {["all", "overdue", "critical", "upcoming", "future"].map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={`px-3 py-1.5 text-sm rounded-lg ${
                filter === f
                  ? "bg-primary-100 text-primary-700"
                  : "bg-gray-100 text-gray-600 hover:bg-gray-200"
              }`}
            >
              {f.charAt(0).toUpperCase() + f.slice(1)}
              {f !== "all" && (
                <span className="ml-1 text-xs">
                  ({obligations.filter((o) => o.urgency === f).length})
                </span>
              )}
            </button>
          ))}
        </div>

        {loading ? (
          <div className="text-center py-12">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600 mx-auto" />
          </div>
        ) : filtered.length === 0 ? (
          <p className="text-center text-gray-500 py-8">No obligations found</p>
        ) : (
          <div className="space-y-3">
            {filtered.map((o: any) => (
              <div
                key={o.id}
                className={`rounded-xl border p-4 ${urgencyColors[o.urgency] || "bg-white border-gray-200"}`}
              >
                <div className="flex items-start justify-between">
                  <div>
                    <h3 className="font-medium">{o.title}</h3>
                    <p className="text-sm mt-1 opacity-80">{o.description || "No description"}</p>
                    <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs opacity-80">
                      <Link href={`/contracts/${o.contract_id}`} className="underline">
                        {sanitizeDisplayContractName(o.contract_title) || "Untitled Contract"}
                      </Link>
                      {o.responsible_name && (
                        <span>
                          Responsible: {o.responsible_name}
                          {o.responsible_email ? ` (${o.responsible_email})` : ""}
                        </span>
                      )}
                      {sanitizeDisplayCustomer(o.obligated_party) && <span>Party: {sanitizeDisplayCustomer(o.obligated_party)}</span>}
                      {o.obligation_type && <span>Type: {o.obligation_type}</span>}
                      {o.recurring && <span>Recurring: {o.frequency || "yes"}</span>}
                      {o.reminder_date && <span>Reminder: {formatDate(o.reminder_date)}</span>}
                    </div>
                    {o.notes && <p className="mt-2 text-xs opacity-80">Notes: {o.notes}</p>}
                  </div>
                  <div className="text-right">
                    <p className="font-medium">{o.due_date ? formatDate(o.due_date) : "No date"}</p>
                    <span className={`text-xs px-2 py-0.5 rounded-full ${urgencyColors[o.urgency]}`}>
                      {o.urgency}
                    </span>
                    <button
                      type="button"
                      onClick={() => startEdit(o)}
                      className="mt-2 block w-full rounded-lg border border-gray-300 bg-white px-2 py-1 text-xs text-gray-700 hover:bg-gray-50"
                    >
                      Edit
                    </button>
                  </div>
                </div>

                {editingId === o.id && draft && (
                  <div className="mt-4 rounded-lg border border-gray-200 bg-white p-4">
                    <p className="mb-3 text-sm font-semibold text-gray-900">Edit Obligation</p>
                    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                      <label className="text-xs text-gray-700">
                        Title
                        <input
                          type="text"
                          value={draft.title}
                          onChange={(e) => setDraft({ ...draft, title: e.target.value })}
                          className="mt-1 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        />
                      </label>

                      <label className="text-xs text-gray-700">
                        Responsible Person
                        <select
                          value={draft.responsible_user_id}
                          onChange={(e) => setDraft({ ...draft, responsible_user_id: e.target.value })}
                          className="mt-1 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        >
                          <option value="">Unassigned</option>
                          {reviewers.map((u) => (
                            <option key={u.id} value={u.id}>
                              {u.full_name} ({u.email})
                            </option>
                          ))}
                        </select>
                      </label>

                      <label className="text-xs text-gray-700">
                        Due Date
                        <input
                          type="date"
                          value={draft.due_date || ""}
                          onChange={(e) => setDraft({ ...draft, due_date: e.target.value })}
                          className="mt-1 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        />
                      </label>

                      <label className="text-xs text-gray-700">
                        Reminder Date
                        <input
                          type="date"
                          value={draft.reminder_date || ""}
                          onChange={(e) => setDraft({ ...draft, reminder_date: e.target.value })}
                          className="mt-1 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        />
                      </label>

                      <label className="text-xs text-gray-700">
                        Status
                        <select
                          value={draft.status}
                          onChange={(e) => setDraft({ ...draft, status: e.target.value })}
                          className="mt-1 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        >
                          {STATUS_OPTIONS.map((value) => (
                            <option key={value} value={value}>
                              {value}
                            </option>
                          ))}
                        </select>
                      </label>

                      <label className="text-xs text-gray-700">
                        Obligation Type
                        <input
                          type="text"
                          value={draft.obligation_type}
                          onChange={(e) => setDraft({ ...draft, obligation_type: e.target.value })}
                          className="mt-1 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        />
                      </label>

                      <label className="text-xs text-gray-700">
                        Counterparty / Obligated Party
                        <input
                          type="text"
                          value={draft.obligated_party}
                          onChange={(e) => setDraft({ ...draft, obligated_party: e.target.value })}
                          className="mt-1 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        />
                      </label>

                      <label className="text-xs text-gray-700">
                        Frequency
                        <input
                          type="text"
                          value={draft.frequency}
                          onChange={(e) => setDraft({ ...draft, frequency: e.target.value })}
                          placeholder="monthly, quarterly, annually"
                          className="mt-1 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        />
                      </label>

                      <label className="mt-6 inline-flex items-center gap-2 text-xs text-gray-700">
                        <input
                          type="checkbox"
                          checked={draft.recurring}
                          onChange={(e) => setDraft({ ...draft, recurring: e.target.checked })}
                          className="h-4 w-4 rounded border-gray-300"
                        />
                        Recurring Obligation
                      </label>
                    </div>

                    <label className="mt-3 block text-xs text-gray-700">
                      Description
                      <textarea
                        value={draft.description}
                        onChange={(e) => setDraft({ ...draft, description: e.target.value })}
                        rows={2}
                        className="mt-1 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                      />
                    </label>

                    <label className="mt-3 block text-xs text-gray-700">
                      Notes
                      <textarea
                        value={draft.notes}
                        onChange={(e) => setDraft({ ...draft, notes: e.target.value })}
                        rows={3}
                        placeholder="Add internal notes, owner instructions, escalation context..."
                        className="mt-1 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                      />
                    </label>

                    <div className="mt-4 flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => saveEdit(o.id)}
                        disabled={savingId === o.id}
                        className="rounded-lg bg-primary-600 px-4 py-2 text-sm text-white hover:bg-primary-700 disabled:opacity-60"
                      >
                        {savingId === o.id ? "Saving..." : "Save Changes"}
                      </button>
                      <button
                        type="button"
                        onClick={cancelEdit}
                        className="rounded-lg border border-gray-300 bg-white px-4 py-2 text-sm text-gray-700 hover:bg-gray-50"
                      >
                        Cancel
                      </button>
                    </div>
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
