"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import AppShell from "@/components/layout/AppShell";
import { formatCurrency } from "@/lib/utils";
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

export default function RevenuePage() {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [expandedContract, setExpandedContract] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const result = await fetchApi("/api/v1/revenue-recognition");
        setData(result);
      } catch {
        toast.error("Failed to load revenue data");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  const handleExport = async () => {
    try {
      const token = localStorage.getItem("token");
      const res = await fetch(`${API_BASE}/api/v1/revenue-recognition/export`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "revenue-recognition.csv";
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
          <h1 className="text-2xl font-bold text-gray-900">
            Revenue Recognition
          </h1>
          <button
            onClick={handleExport}
            className="px-4 py-2 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700"
          >
            Export CSV
          </button>
        </div>

        {loading ? (
          <div className="text-center py-12">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600 mx-auto" />
          </div>
        ) : !data ? (
          <p className="text-center text-gray-500 py-8">
            No revenue data available
          </p>
        ) : (
          <>
            {/* Summary Cards */}
            <div className="grid grid-cols-3 gap-4">
              <div className="bg-white border border-gray-200 rounded-xl p-4">
                <p className="text-sm text-gray-500">Total Contracts</p>
                <p className="text-2xl font-bold text-gray-900">
                  {data.summary.total_contracts}
                </p>
              </div>
              <div className="bg-green-50 border border-green-200 rounded-xl p-4">
                <p className="text-sm text-green-600">Recognized Revenue</p>
                <p className="text-2xl font-bold text-green-800">
                  {formatCurrency(data.summary.total_recognized)}
                </p>
              </div>
              <div className="bg-blue-50 border border-blue-200 rounded-xl p-4">
                <p className="text-sm text-blue-600">Deferred Revenue</p>
                <p className="text-2xl font-bold text-blue-800">
                  {formatCurrency(data.summary.total_deferred)}
                </p>
              </div>
            </div>

            {/* Contract Schedules */}
            <div className="space-y-3">
              <h2 className="text-lg font-semibold text-gray-800">
                Revenue Schedules
              </h2>

              {data.schedules.length === 0 ? (
                <p className="text-center text-gray-500 py-4">
                  No contracts with revenue data
                </p>
              ) : (
                data.schedules.map((schedule: any) => (
                  <div
                    key={schedule.contract_id}
                    className="bg-white border border-gray-200 rounded-xl overflow-hidden"
                  >
                    {/* Contract Header */}
                    <button
                      onClick={() =>
                        setExpandedContract(
                          expandedContract === schedule.contract_id
                            ? null
                            : schedule.contract_id
                        )
                      }
                      className="w-full p-4 text-left flex items-center justify-between hover:bg-gray-50"
                    >
                      <div>
                        <h3 className="font-medium text-gray-900">
                          {schedule.contract_title}
                        </h3>
                        <p className="text-sm text-gray-500">
                          {schedule.party_b} &middot;{" "}
                          {formatCurrency(schedule.total_value)}{" "}
                          {schedule.currency} &middot;{" "}
                          <span className="capitalize">{schedule.method}</span>
                        </p>
                      </div>
                      <div className="text-right">
                        <div className="flex gap-4 text-sm">
                          <span className="text-green-600">
                            Recognized: {formatCurrency(schedule.recognized)}
                          </span>
                          <span className="text-blue-600">
                            Deferred: {formatCurrency(schedule.deferred)}
                          </span>
                        </div>
                        {/* Progress bar */}
                        <div className="w-40 h-2 bg-gray-200 rounded-full mt-2">
                          <div
                            className="h-2 bg-green-500 rounded-full"
                            style={{
                              width: `${
                                schedule.total_value
                                  ? (schedule.recognized / schedule.total_value) *
                                    100
                                  : 0
                              }%`,
                            }}
                          />
                        </div>
                      </div>
                    </button>

                    {/* Expanded Schedule */}
                    {expandedContract === schedule.contract_id && (
                      <div className="border-t border-gray-100 p-4">
                        <table className="w-full text-sm">
                          <thead>
                            <tr className="text-left text-gray-500 border-b">
                              <th className="pb-2">Month</th>
                              <th className="pb-2">Description</th>
                              <th className="pb-2 text-right">Amount</th>
                              <th className="pb-2 text-center">Status</th>
                            </tr>
                          </thead>
                          <tbody>
                            {schedule.entries.map(
                              (entry: any, idx: number) => (
                                <tr
                                  key={idx}
                                  className="border-b border-gray-50"
                                >
                                  <td className="py-2 font-mono">
                                    {entry.month}
                                  </td>
                                  <td className="py-2 text-gray-600">
                                    {entry.description}
                                  </td>
                                  <td className="py-2 text-right">
                                    {formatCurrency(entry.amount)}
                                  </td>
                                  <td className="py-2 text-center">
                                    {entry.recognized ? (
                                      <span className="text-xs px-2 py-0.5 bg-green-100 text-green-700 rounded-full">
                                        Recognized
                                      </span>
                                    ) : (
                                      <span className="text-xs px-2 py-0.5 bg-gray-100 text-gray-500 rounded-full">
                                        Deferred
                                      </span>
                                    )}
                                  </td>
                                </tr>
                              )
                            )}
                          </tbody>
                        </table>
                        <div className="mt-3 text-right">
                          <Link
                            href={`/contracts/${schedule.contract_id}`}
                            className="text-sm text-primary-600 hover:underline"
                          >
                            View Contract Details
                          </Link>
                        </div>
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </>
        )}
      </div>
    </AppShell>
  );
}
