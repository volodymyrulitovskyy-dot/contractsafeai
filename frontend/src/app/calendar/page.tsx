"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import AppShell from "@/components/layout/AppShell";
import { formatDate } from "@/lib/utils";
import toast from "react-hot-toast";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function fetchApi(path: string) {
  const token = localStorage.getItem("token");
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) throw new Error("Failed to fetch");
  return res.json();
}

const urgencyColors: Record<string, string> = {
  overdue: "bg-red-100 text-red-800 border-red-200",
  critical: "bg-orange-100 text-orange-800 border-orange-200",
  upcoming: "bg-yellow-100 text-yellow-800 border-yellow-200",
  future: "bg-gray-100 text-gray-600 border-gray-200",
  no_date: "bg-gray-50 text-gray-500 border-gray-100",
};

export default function CalendarPage() {
  const [obligations, setObligations] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("all");

  useEffect(() => {
    async function load() {
      try {
        const data = await fetchApi("/api/v1/calendar");
        setObligations(data);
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

  const handleExport = async () => {
    try {
      const token = localStorage.getItem("token");
      const res = await fetch(`${API_BASE}/api/v1/calendar/export`, {
        headers: { Authorization: `Bearer ${token}` },
      });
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
                    <p className="text-sm mt-1 opacity-80">{o.description}</p>
                    <div className="flex gap-3 mt-2 text-xs opacity-70">
                      <Link href={`/contracts/${o.contract_id}`} className="underline">
                        {o.contract_title}
                      </Link>
                      {o.obligated_party && <span>Party: {o.obligated_party}</span>}
                      {o.obligation_type && <span>Type: {o.obligation_type}</span>}
                      {o.recurring && <span>Recurring: {o.frequency}</span>}
                    </div>
                  </div>
                  <div className="text-right">
                    <p className="font-medium">{o.due_date ? formatDate(o.due_date) : "No date"}</p>
                    <span className={`text-xs px-2 py-0.5 rounded-full ${urgencyColors[o.urgency]}`}>
                      {o.urgency}
                    </span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
