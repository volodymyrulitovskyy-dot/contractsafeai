"use client";

import { useEffect, useMemo, useState } from "react";
import { ArrowUpRight, CalendarDays, CircleAlert, Search } from "lucide-react";
import Link from "next/link";
import AppShell from "@/components/layout/AppShell";
import {
  formatCurrency,
  formatDate,
  sanitizeDisplayContractName,
  sanitizeDisplayCustomer,
  isLegacyPlaceholderTotalValue,
  isLegacyPlaceholderDate,
} from "@/lib/utils";
import { recoverFromAuthFailure } from "@/lib/auth-session";
import toast from "react-hot-toast";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function buildAuthHeaders(extra?: Record<string, string>) {
  const headers: Record<string, string> = { "Content-Type": "application/json", ...(extra || {}) };
  if (typeof window !== "undefined") {
    const token = localStorage.getItem("token");
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }
  return headers;
}

async function fetchApi(path: string) {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
    headers: buildAuthHeaders(),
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

function monthLabel(key: string) {
  const [year, month] = key.split("-");
  const yearNum = Number(year);
  const monthNum = Number(month);
  if (!yearNum || !monthNum) return key;
  return new Date(yearNum, monthNum - 1, 1).toLocaleDateString("en-US", { month: "short" });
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
      } catch (err) {
        toast.error("Failed to load dashboards");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  const revenueSeries = useMemo(() => {
    const entries = Object.entries((revenue?.by_month || {}) as Record<string, number>)
      .map(([month, amount]) => [month, Number(amount) || 0] as const)
      .sort(([a], [b]) => a.localeCompare(b));
    return entries.slice(-8);
  }, [revenue]);

  const maxRevenueValue = useMemo(() => {
    if (revenueSeries.length === 0) return 1;
    return Math.max(...revenueSeries.map(([, amount]) => amount), 1);
  }, [revenueSeries]);

  const vendors = ((spend?.by_vendor || []) as any[]).slice(0, 8);
  const upcomingRenewals = (renewals?.upcoming_renewals || []) as any[];
  const confidencePct = metrics?.avg_confidence ? Math.round(metrics.avg_confidence * 100) : null;
  const nowLabel = new Date().toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    year: "numeric",
  });

  if (loading) {
    return (
      <AppShell>
        <div className="flex justify-center py-12">
          <div className="h-9 w-9 animate-spin rounded-full border-b-2 border-[var(--brand-blue)]" />
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <header className="fade-up flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <p className="text-xs uppercase tracking-[0.24em] text-slate-500">Financial Control Room</p>
            <h1 className="font-display mt-1 text-2xl font-semibold text-slate-900 md:text-3xl">
              Business Exchange Dashboard
            </h1>
            <p className="mt-1 text-sm text-slate-500">
              Track contract value, renewal risk, and extraction confidence in one view.
            </p>
          </div>

          <div className="flex flex-col gap-3 sm:flex-row">
            <div className="flex min-w-[230px] items-center gap-2 rounded-2xl border border-[var(--line-soft)] bg-white px-3 py-2 text-sm text-slate-500">
              <Search className="h-4 w-4 text-slate-400" />
              Search counterparty or contract
            </div>
            <div className="flex items-center gap-2 rounded-2xl border border-[var(--line-soft)] bg-white px-3 py-2 text-sm text-slate-600">
              <CalendarDays className="h-4 w-4 text-slate-500" />
              {nowLabel}
            </div>
          </div>
        </header>

        <section className="grid gap-3 sm:grid-cols-3">
          <Link
            href="/chat"
            className="fade-up rounded-2xl border border-[var(--line-soft)] bg-white px-4 py-3 text-sm font-medium text-slate-800 hover:bg-slate-50"
            style={{ animationDelay: "30ms" }}
          >
            Open AI Chatbot
          </Link>
          <Link
            href="/workflow"
            className="fade-up rounded-2xl border border-[var(--line-soft)] bg-white px-4 py-3 text-sm font-medium text-slate-800 hover:bg-slate-50"
            style={{ animationDelay: "60ms" }}
          >
            Manage Approval Workflow
          </Link>
          <Link
            href="/settings"
            className="fade-up rounded-2xl border border-[var(--line-soft)] bg-white px-4 py-3 text-sm font-medium text-slate-800 hover:bg-slate-50"
            style={{ animationDelay: "90ms" }}
          >
            Manage Users & Roles
          </Link>
        </section>

        <section className="grid gap-5 xl:grid-cols-3">
          <article
            className="fade-up relative overflow-hidden rounded-[28px] bg-gradient-to-br from-[var(--brand-green)] to-[var(--brand-green-deep)] p-6 text-white shadow-[0_24px_48px_rgba(18,133,93,0.28)] xl:col-span-2"
            style={{ animationDelay: "80ms" }}
          >
            <div className="pointer-events-none absolute -right-14 -top-16 h-52 w-52 rounded-full bg-white/15" />
            <div className="pointer-events-none absolute -bottom-20 right-20 h-44 w-44 rounded-full bg-black/10" />

            <p className="text-sm font-medium text-white/85">Net Contract Value</p>
            <div className="mt-3 flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
              <div>
                <h2 className="font-display text-3xl font-semibold md:text-4xl">{formatCurrency(spend?.total_spend)}</h2>
                <p className="mt-2 text-sm text-white/80">{spend?.total_contracts || 0} contracts in portfolio</p>
              </div>
              <div className="inline-flex items-center gap-1 rounded-full border border-white/30 bg-white/15 px-3 py-1 text-sm">
                <ArrowUpRight className="h-4 w-4" />
                {renewals?.total_active || 0} active portfolios
              </div>
            </div>

            <div className="mt-6 grid gap-3 sm:grid-cols-3">
              <div className="rounded-2xl border border-white/20 bg-white/10 p-3">
                <p className="text-xs uppercase tracking-[0.16em] text-white/70">Revenue</p>
                <p className="mt-1 text-base font-semibold">{formatCurrency(revenue?.total_revenue)}</p>
              </div>
              <div className="rounded-2xl border border-white/20 bg-white/10 p-3">
                <p className="text-xs uppercase tracking-[0.16em] text-white/70">Auto-Renew</p>
                <p className="mt-1 text-base font-semibold">{renewals?.auto_renew_count || 0}</p>
              </div>
              <div className="rounded-2xl border border-white/20 bg-white/10 p-3">
                <p className="text-xs uppercase tracking-[0.16em] text-white/70">Pending Review</p>
                <p className="mt-1 text-base font-semibold">{metrics?.pending_reviews || 0}</p>
              </div>
            </div>
          </article>

          <article
            className="fade-up rounded-[28px] border border-[var(--line-soft)] bg-[var(--surface-card)] p-5 shadow-[0_18px_40px_rgba(15,23,42,0.07)]"
            style={{ animationDelay: "120ms" }}
          >
            <h3 className="font-display text-lg font-semibold text-slate-900">Renewal Radar</h3>
            <p className="mt-1 text-sm text-slate-500">Next contracts requiring action</p>

            {upcomingRenewals.length === 0 ? (
              <p className="mt-6 text-sm text-slate-500">No upcoming renewals in the next 90 days.</p>
            ) : (
              <div className="mt-4 space-y-3">
                {upcomingRenewals.slice(0, 4).map((item: any) => (
                  <div key={item.contract_id} className="rounded-2xl border border-slate-100 bg-slate-50/80 p-3">
                    <p className="truncate text-sm font-semibold text-slate-900">
                      {sanitizeDisplayContractName(item.title) || "Untitled Contract"}
                    </p>
                    <div className="mt-1 flex items-center justify-between text-xs text-slate-500">
                      <span>{sanitizeDisplayCustomer(item.party_b) || "-"}</span>
                      <span className={item.days_until_expiry <= 30 ? "text-rose-600" : "text-amber-600"}>
                        {item.days_until_expiry} days
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </article>
        </section>

        <section className="grid gap-5 lg:grid-cols-3">
          <article
            className="fade-up rounded-[28px] border border-[var(--line-soft)] bg-white p-5 shadow-[0_18px_40px_rgba(15,23,42,0.07)] lg:col-span-2"
            style={{ animationDelay: "150ms" }}
          >
            <div className="flex items-center justify-between">
              <h3 className="font-display text-lg font-semibold text-slate-900">Revenue Timeline</h3>
              <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700">Last 8 months</span>
            </div>

            {revenueSeries.length === 0 ? (
              <p className="mt-6 text-sm text-slate-500">No revenue milestones available yet.</p>
            ) : (
              <div className="mt-5 flex h-56 items-end gap-3">
                {revenueSeries.map(([month, amount]) => {
                  const height = Math.max(8, (amount / maxRevenueValue) * 100);
                  return (
                    <div key={month} className="group flex flex-1 flex-col items-center">
                      <div className="mb-2 text-[11px] text-slate-500 opacity-0 transition group-hover:opacity-100">
                        {formatCurrency(amount)}
                      </div>
                      <div
                        className="w-full rounded-t-2xl bg-gradient-to-t from-[var(--brand-blue)] to-[var(--brand-green)]"
                        style={{ height: `${height}%` }}
                      />
                      <span className="mt-2 text-xs text-slate-500">{monthLabel(month)}</span>
                    </div>
                  );
                })}
              </div>
            )}
          </article>

          <article
            className="fade-up rounded-[28px] border border-[var(--line-soft)] bg-white p-5 shadow-[0_18px_40px_rgba(15,23,42,0.07)]"
            style={{ animationDelay: "190ms" }}
          >
            <h3 className="font-display text-lg font-semibold text-slate-900">Extraction Health</h3>
            <p className="mt-1 text-sm text-slate-500">Automated contract understanding quality</p>

            <div className="mt-5 flex items-center gap-4">
              <div
                className="relative flex h-28 w-28 items-center justify-center rounded-full"
                style={{
                  background: `conic-gradient(var(--brand-green) ${confidencePct || 0}%, #e2e8f0 0)`,
                }}
              >
                <div className="flex h-[86px] w-[86px] items-center justify-center rounded-full bg-white text-lg font-semibold text-slate-900">
                  {confidencePct != null ? `${confidencePct}%` : "--"}
                </div>
              </div>
              <div className="space-y-2 text-sm text-slate-600">
                <p>Pending reviews: <span className="font-semibold text-slate-900">{metrics?.pending_reviews || 0}</span></p>
                <p>Coverage: <span className="font-semibold text-slate-900">{metrics?.total_extractions || 0} fields</span></p>
              </div>
            </div>

            {(metrics?.pending_reviews || 0) > 0 && (
              <div className="mt-4 flex items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" />
                Human review queue has unresolved items that can delay downstream approvals.
              </div>
            )}
          </article>
        </section>

        <section className="grid gap-5 lg:grid-cols-2">
          <article
            className="fade-up rounded-[28px] border border-[var(--line-soft)] bg-white p-5 shadow-[0_18px_40px_rgba(15,23,42,0.07)]"
            style={{ animationDelay: "220ms" }}
          >
            <h3 className="font-display text-lg font-semibold text-slate-900">Top Vendors by Spend</h3>
            <p className="mt-1 text-sm text-slate-500">Concentration and exposure overview</p>

            <div className="mt-4 space-y-3">
              {vendors.length === 0 && <p className="text-sm text-slate-500">No vendor spend data available.</p>}
              {vendors.map((vendor: any) => {
                const widthPct = Math.min(((vendor.total || 0) / Math.max(spend?.total_spend || 1, 1)) * 100, 100);
                const vendorName = sanitizeDisplayCustomer(vendor.vendor) || "Unknown";
                return (
                  <div key={vendor.vendor} className="rounded-2xl border border-slate-100 bg-slate-50/70 p-3">
                    <div className="flex items-center justify-between text-sm">
                      <span className="font-semibold text-slate-900">{vendorName}</span>
                      <span className="text-slate-600">{formatCurrency(vendor.total)}</span>
                    </div>
                    <div className="mt-2 h-2 rounded-full bg-slate-200">
                      <div
                        className="h-2 rounded-full bg-gradient-to-r from-[var(--brand-blue)] to-[var(--brand-green)]"
                        style={{ width: `${widthPct}%` }}
                      />
                    </div>
                    <p className="mt-1 text-xs text-slate-500">{vendor.count} contracts</p>
                  </div>
                );
              })}
            </div>
          </article>

          <article
            className="fade-up rounded-[28px] border border-[var(--line-soft)] bg-white p-5 shadow-[0_18px_40px_rgba(15,23,42,0.07)]"
            style={{ animationDelay: "260ms" }}
          >
            <h3 className="font-display text-lg font-semibold text-slate-900">Upcoming Renewals</h3>
            <p className="mt-1 text-sm text-slate-500">Actionable contracts in the next 90 days</p>

            {upcomingRenewals.length === 0 ? (
              <p className="mt-4 text-sm text-slate-500">No upcoming renewals.</p>
            ) : (
              <div className="mt-4 space-y-2">
                {upcomingRenewals.slice(0, 6).map((item: any) => (
                  <div key={item.contract_id} className="grid grid-cols-[1fr_auto] gap-3 rounded-2xl border border-slate-100 p-3">
                    <div>
                      <p className="truncate text-sm font-semibold text-slate-900">
                        {sanitizeDisplayContractName(item.title) || "Untitled Contract"}
                      </p>
                      <p className="mt-0.5 text-xs text-slate-500">{sanitizeDisplayCustomer(item.party_b) || "-"}</p>
                      <p className="mt-1 text-xs text-slate-500">
                        {isLegacyPlaceholderDate(item.expiration_date) ? "-" : formatDate(item.expiration_date)}
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="text-sm font-semibold text-slate-900">
                        {isLegacyPlaceholderTotalValue(item.total_value) ? "-" : formatCurrency(item.total_value)}
                      </p>
                      <p className={item.days_until_expiry <= 30 ? "text-xs text-rose-600" : "text-xs text-amber-600"}>
                        {item.days_until_expiry} days
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </article>
        </section>
      </div>
    </AppShell>
  );
}
