"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import AppShell from "@/components/layout/AppShell";
import {
  formatCurrency,
  formatDate,
  sanitizeDisplayContractName,
  sanitizeDisplayCustomer,
  isLegacyPlaceholderPaymentTerms,
  isLegacyPlaceholderTotalValue,
} from "@/lib/utils";
import { recoverFromAuthFailure } from "@/lib/auth-session";
import toast from "react-hot-toast";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function buildAuthHeaders(extra?: HeadersInit): Record<string, string> {
  const headers: Record<string, string> = {
    ...(extra as Record<string, string>),
  };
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

export default function RevenuePage() {
  const [revenueData, setRevenueData] = useState<any>(null);
  const [billingData, setBillingData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function load() {
      try {
        const [revenue, billing] = await Promise.all([
          fetchApi("/api/v1/revenue-recognition"),
          fetchApi("/api/v1/billing-schedule"),
        ]);
        setRevenueData(revenue);
        setBillingData(billing);
      } catch {
        toast.error("Failed to load revenue data");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  const downloadCsv = async (path: string, filename: string) => {
    try {
      const res = await fetch(`${API_BASE}${path}`, {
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
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      toast.error("Export failed");
    }
  };

  const revenueRows = (revenueData?.schedules || []).flatMap((schedule: any) =>
    (schedule.entries || []).map((entry: any) => ({
      contract_id: schedule.contract_id,
      customer_name: sanitizeDisplayCustomer(schedule.customer_name, schedule.party_b),
      contract_name: sanitizeDisplayContractName(schedule.contract_name, schedule.contract_title),
      contract_type: schedule.contract_type || "-",
      method: schedule.method || "-",
      period: entry.period || entry.month || "-",
      description: entry.description || "-",
      amount: entry.amount,
      due_date: entry.due_date || null,
      status: entry.status || (entry.recognized ? "recognized" : "deferred"),
      recognized: Boolean(entry.recognized),
      currency: schedule.currency || "USD",
    }))
  );

  const billingRows = billingData?.rows || [];

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">Revenue & Billing Schedules</h1>
            <p className="mt-1 text-sm text-gray-500">
              All contractual schedules in table form with customer, contract, and type.
            </p>
          </div>
          <div className="flex gap-2">
            <button
              onClick={() => downloadCsv("/api/v1/revenue-recognition/export", "revenue-recognition.csv")}
              className="px-4 py-2 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700"
            >
              Export Revenue CSV
            </button>
            <button
              onClick={() => downloadCsv("/api/v1/billing-schedule/export", "billing-schedule.csv")}
              className="px-4 py-2 text-sm bg-slate-600 text-white rounded-lg hover:bg-slate-700"
            >
              Export Billing CSV
            </button>
          </div>
        </div>

        {loading ? (
          <div className="text-center py-12">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600 mx-auto" />
          </div>
        ) : !revenueData || !billingData ? (
          <p className="text-center text-gray-500 py-8">
            No schedule data available
          </p>
        ) : (
          <>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-5">
              <div className="bg-white border border-gray-200 rounded-xl p-4">
                <p className="text-sm text-gray-500">Total Contracts</p>
                <p className="text-2xl font-bold text-gray-900">
                  {revenueData.summary.total_contracts}
                </p>
              </div>
              <div className="bg-green-50 border border-green-200 rounded-xl p-4">
                <p className="text-sm text-green-600">Recognized Revenue</p>
                <p className="text-2xl font-bold text-green-800">
                  {formatCurrency(revenueData.summary.total_recognized)}
                </p>
              </div>
              <div className="bg-blue-50 border border-blue-200 rounded-xl p-4">
                <p className="text-sm text-blue-600">Deferred Revenue</p>
                <p className="text-2xl font-bold text-blue-800">
                  {formatCurrency(revenueData.summary.total_deferred)}
                </p>
              </div>
              <div className="bg-amber-50 border border-amber-200 rounded-xl p-4">
                <p className="text-sm text-amber-700">Billing Rows</p>
                <p className="text-2xl font-bold text-amber-900">
                  {billingData.summary?.total_rows || 0}
                </p>
              </div>
              <div className="bg-purple-50 border border-purple-200 rounded-xl p-4">
                <p className="text-sm text-purple-700">Billing Amount</p>
                <p className="text-2xl font-bold text-purple-900">
                  {formatCurrency(billingData.summary?.total_amount || 0)}
                </p>
              </div>
            </div>

            <div className="space-y-3">
              <h2 className="text-lg font-semibold text-gray-800">Revenue Recognition Schedule</h2>
              {revenueRows.length === 0 ? (
                <p className="rounded-xl border border-gray-200 bg-white py-8 text-center text-gray-500">
                  No revenue schedule rows yet. Upload/process contracts with value, dates, or revenue/billing milestones.
                </p>
              ) : (
                <div className="overflow-x-auto rounded-xl border border-gray-200 bg-white">
                  <table className="min-w-full text-sm">
                    <thead className="bg-gray-50">
                      <tr className="text-left text-xs uppercase tracking-[0.1em] text-gray-500">
                        <th className="px-3 py-2">Customer Name</th>
                        <th className="px-3 py-2">Contract Name</th>
                        <th className="px-3 py-2">Contract Type</th>
                        <th className="px-3 py-2">Method</th>
                        <th className="px-3 py-2">Period</th>
                        <th className="px-3 py-2">Description</th>
                        <th className="px-3 py-2">Due Date</th>
                        <th className="px-3 py-2 text-right">Amount</th>
                        <th className="px-3 py-2">Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {revenueRows.map((row: any, idx: number) => (
                        <tr key={`${row.contract_id}-${idx}`} className="border-t border-gray-100">
                          <td className="px-3 py-2">{sanitizeDisplayCustomer(row.customer_name) || "-"}</td>
                          <td className="px-3 py-2">
                            <Link href={`/contracts/${row.contract_id}`} className="text-primary-600 hover:underline">
                              {sanitizeDisplayContractName(row.contract_name) || "Untitled Contract"}
                            </Link>
                          </td>
                          <td className="px-3 py-2">{row.contract_type || "-"}</td>
                          <td className="px-3 py-2">{row.method}</td>
                          <td className="px-3 py-2">{row.period}</td>
                          <td className="px-3 py-2">{row.description}</td>
                          <td className="px-3 py-2">{row.due_date ? formatDate(row.due_date) : "-"}</td>
                          <td className="px-3 py-2 text-right">{formatCurrency(row.amount, row.currency)}</td>
                          <td className="px-3 py-2">
                            <span
                              className={`inline-flex rounded-full px-2 py-0.5 text-xs ${
                                row.recognized ? "bg-green-100 text-green-700" : "bg-gray-100 text-gray-600"
                              }`}
                            >
                              {row.status || (row.recognized ? "recognized" : "deferred")}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="space-y-3">
              <h2 className="text-lg font-semibold text-gray-800">Billing Schedule</h2>
              {billingRows.length === 0 ? (
                <p className="rounded-xl border border-gray-200 bg-white py-8 text-center text-gray-500">
                  No billing schedule rows yet. Upload/process contracts with billing milestones or payment terms.
                </p>
              ) : (
                <div className="overflow-x-auto rounded-xl border border-gray-200 bg-white">
                  <table className="min-w-full text-sm">
                    <thead className="bg-gray-50">
                      <tr className="text-left text-xs uppercase tracking-[0.1em] text-gray-500">
                        <th className="px-3 py-2">Customer Name</th>
                        <th className="px-3 py-2">Contract Name</th>
                        <th className="px-3 py-2">Contract Type</th>
                        <th className="px-3 py-2">Billing Item</th>
                        <th className="px-3 py-2">Due Date</th>
                        <th className="px-3 py-2 text-right">Amount</th>
                        <th className="px-3 py-2">Status</th>
                        <th className="px-3 py-2">Payment Terms</th>
                        <th className="px-3 py-2">Description</th>
                      </tr>
                    </thead>
                    <tbody>
                      {billingRows.map((row: any, idx: number) => (
                        <tr key={`${row.contract_id}-${row.milestone_id || idx}`} className="border-t border-gray-100">
                          <td className="px-3 py-2">{sanitizeDisplayCustomer(row.customer_name) || "-"}</td>
                          <td className="px-3 py-2">
                            <Link href={`/contracts/${row.contract_id}`} className="text-primary-600 hover:underline">
                              {sanitizeDisplayContractName(row.contract_name) || "Untitled Contract"}
                            </Link>
                          </td>
                          <td className="px-3 py-2">{row.contract_type || "-"}</td>
                          <td className="px-3 py-2">{row.billing_item || "-"}</td>
                          <td className="px-3 py-2">{row.due_date ? formatDate(row.due_date) : "-"}</td>
                          <td className="px-3 py-2 text-right">
                            {row.amount != null && !isLegacyPlaceholderTotalValue(row.amount) ? formatCurrency(row.amount, row.currency || "USD") : "-"}
                          </td>
                          <td className="px-3 py-2">{row.status || "-"}</td>
                          <td className="px-3 py-2">
                            {!isLegacyPlaceholderPaymentTerms(row.payment_terms) ? row.payment_terms || "-" : "-"}
                          </td>
                          <td className="px-3 py-2">{row.description || "-"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </AppShell>
  );
}
