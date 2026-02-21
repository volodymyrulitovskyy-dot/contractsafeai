"use client";

import { useState, useEffect } from "react";
import AppShell from "@/components/layout/AppShell";
import { formatCurrency, formatDate } from "@/lib/utils";
import toast from "react-hot-toast";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function getToken() {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("token");
}

async function fetchApi(path: string) {
  const token = getToken();
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  });
  if (!res.ok) throw new Error("Failed to fetch");
  return res.json();
}

export default function DashboardPage() {
  const [renewals, setRenewals] = useState<any>(null);
  const [spend, setSpend] = useState<any>(null);
  const [revenue, setRevenue] = useState<any>(null);
  const [metrics, setMetrics] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function load() {
      try {
        const [r, s, rev, m] = await Promise.all([
          fetchApi("/api/v1/dashboard/renewals"),
          fetchApi("/api/v1/dashboard/spend"),
          fetchApi("/api/v1/dashboard/revenue"),
          fetchApi("/api/v1/metrics/extraction"),
        ]);
        setRenewals(r);
        setSpend(s);
        setRevenue(rev);
        setMetrics(m);
      } catch (err: any) {
        toast.error("Failed to load dashboards");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  if (loading) {
    return (
      <AppShell>
        <div className="flex justify-center py-12">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell>
      <div className="space-y-8">
        <h1 className="text-2xl font-bold text-gray-900">Intelligence Dashboard</h1>

        {/* KPI Cards */}
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <div className="bg-white rounded-xl shadow-sm p-6">
            <p className="text-sm text-gray-500">Total Spend</p>
            <p className="text-2xl font-bold mt-1">{formatCurrency(spend?.total_spend)}</p>
            <p className="text-xs text-gray-400 mt-1">{spend?.total_contracts} contracts</p>
          </div>
          <div className="bg-white rounded-xl shadow-sm p-6">
            <p className="text-sm text-gray-500">Active Contracts</p>
            <p className="text-2xl font-bold mt-1">{renewals?.total_active || 0}</p>
            <p className="text-xs text-gray-400 mt-1">{renewals?.auto_renew_count || 0} auto-renew</p>
          </div>
          <div className="bg-white rounded-xl shadow-sm p-6">
            <p className="text-sm text-gray-500">Revenue Pipeline</p>
            <p className="text-2xl font-bold mt-1">{formatCurrency(revenue?.total_revenue)}</p>
            <p className="text-xs text-gray-400 mt-1">{revenue?.milestone_count || 0} milestones</p>
          </div>
          <div className="bg-white rounded-xl shadow-sm p-6">
            <p className="text-sm text-gray-500">Extraction Accuracy</p>
            <p className="text-2xl font-bold mt-1">
              {metrics?.avg_confidence ? `${(metrics.avg_confidence * 100).toFixed(0)}%` : "—"}
            </p>
            <p className="text-xs text-gray-400 mt-1">{metrics?.pending_reviews || 0} pending reviews</p>
          </div>
        </div>

        {/* Upcoming Renewals */}
        <div className="bg-white rounded-xl shadow-sm p-6">
          <h2 className="text-lg font-semibold mb-4">Upcoming Renewals (90 days)</h2>
          {renewals?.upcoming_renewals?.length === 0 ? (
            <p className="text-gray-500 text-sm">No upcoming renewals</p>
          ) : (
            <div className="space-y-3">
              {(renewals?.upcoming_renewals || []).map((r: any) => (
                <div key={r.contract_id} className="flex items-center justify-between p-3 border rounded-lg">
                  <div>
                    <span className="font-medium text-sm">{r.title}</span>
                    <p className="text-xs text-gray-500">{r.party_b}</p>
                  </div>
                  <div className="text-right">
                    <p className="text-sm">{formatDate(r.expiration_date)}</p>
                    <p className={`text-xs ${r.days_until_expiry <= 30 ? "text-red-600" : "text-yellow-600"}`}>
                      {r.days_until_expiry} days
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="text-sm">{formatCurrency(r.total_value)}</p>
                    {r.auto_renew && <span className="text-xs bg-blue-50 text-blue-700 px-2 py-0.5 rounded">Auto-renew</span>}
                    {r.alert && <span className="text-xs bg-red-50 text-red-700 px-2 py-0.5 rounded ml-1">{r.alert}</span>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Spend by Vendor */}
        <div className="bg-white rounded-xl shadow-sm p-6">
          <h2 className="text-lg font-semibold mb-4">Top Vendors by Spend</h2>
          <div className="space-y-2">
            {(spend?.by_vendor || []).slice(0, 10).map((v: any) => (
              <div key={v.vendor} className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <span className="text-sm font-medium">{v.vendor}</span>
                  <span className="text-xs text-gray-400">{v.count} contracts</span>
                </div>
                <div className="flex items-center gap-3">
                  <div className="w-32 bg-gray-100 rounded-full h-2">
                    <div
                      className="bg-primary-600 rounded-full h-2"
                      style={{ width: `${Math.min((v.total / (spend?.total_spend || 1)) * 100, 100)}%` }}
                    />
                  </div>
                  <span className="text-sm font-medium w-24 text-right">{formatCurrency(v.total)}</span>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Revenue by Month */}
        <div className="bg-white rounded-xl shadow-sm p-6">
          <h2 className="text-lg font-semibold mb-4">Revenue Timeline</h2>
          {Object.keys(revenue?.by_month || {}).length === 0 ? (
            <p className="text-gray-500 text-sm">No revenue milestones</p>
          ) : (
            <div className="flex items-end gap-1 h-40">
              {Object.entries(revenue?.by_month || {}).map(([month, amount]: any) => {
                const maxAmount = Math.max(...Object.values(revenue?.by_month || {}).map(Number));
                const height = maxAmount > 0 ? (amount / maxAmount) * 100 : 0;
                return (
                  <div key={month} className="flex flex-col items-center flex-1">
                    <div
                      className="w-full bg-green-500 rounded-t"
                      style={{ height: `${height}%`, minHeight: amount > 0 ? "4px" : "0" }}
                      title={`${month}: ${formatCurrency(amount)}`}
                    />
                    <span className="text-xs text-gray-400 mt-1 transform -rotate-45 origin-left">
                      {month.slice(5)}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
