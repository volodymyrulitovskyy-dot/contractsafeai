"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import AppShell from "@/components/layout/AppShell";
import { sanitizeDisplayContractName, sanitizeDisplayCustomer, isLegacyPlaceholderDate } from "@/lib/utils";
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

async function fetchApi(path: string, options?: RequestInit) {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...buildAuthHeaders(options?.headers),
    },
    credentials: "include",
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
  critical: "bg-red-100 text-red-800 border-red-200",
  upcoming: "bg-yellow-100 text-yellow-800 border-yellow-200",
  future: "bg-gray-100 text-gray-600 border-gray-200",
};

export default function NoticesPage() {
  const [pending, setPending] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [generatedNotice, setGeneratedNotice] = useState<any>(null);
  const [generating, setGenerating] = useState<string | null>(null);

  useEffect(() => {
    loadPending();
  }, []);

  async function loadPending() {
    try {
      const data = await fetchApi("/api/v1/notices/pending?days_ahead=90");
      setPending(data);
    } catch {
      toast.error("Failed to load pending notices");
    } finally {
      setLoading(false);
    }
  }

  const generateNotice = async (contractId: string, noticeType: string) => {
    setGenerating(contractId);
    try {
      const data = await fetchApi(
        `/api/v1/contracts/${contractId}/notices?notice_type=${noticeType}`,
        { method: "POST" }
      );
      setGeneratedNotice(data);
      toast.success("Notice generated");
    } catch {
      toast.error("Failed to generate notice");
    } finally {
      setGenerating(null);
    }
  };

  const copyNotice = () => {
    if (generatedNotice?.content) {
      navigator.clipboard.writeText(generatedNotice.content);
      toast.success("Copied to clipboard");
    }
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <h1 className="text-2xl font-bold text-gray-900">Notice Generator</h1>

        {loading ? (
          <div className="text-center py-12">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600 mx-auto" />
          </div>
        ) : (
          <>
            {/* Pending Notices */}
            <div className="space-y-3">
              <h2 className="text-lg font-semibold text-gray-800">
                Contracts Needing Notices ({pending.length})
              </h2>

              {pending.length === 0 ? (
                <p className="text-center text-gray-500 py-8">
                  No contracts need notices at this time
                </p>
              ) : (
                <div className="space-y-2">
                  {pending.map((item) => (
                    <div
                      key={item.contract_id}
                      className={`rounded-xl border p-4 ${
                        urgencyColors[item.urgency] || "bg-white border-gray-200"
                      }`}
                    >
                      <div className="flex items-start justify-between">
                        <div>
                          <h3 className="font-medium">
                            <Link
                              href={`/contracts/${item.contract_id}`}
                              className="hover:underline"
                            >
                              {sanitizeDisplayContractName(item.contract_title) || "Untitled Contract"}
                            </Link>
                          </h3>
                          <p className="text-sm mt-1 opacity-80">
                            {sanitizeDisplayCustomer(item.party_b) && `Counterparty: ${sanitizeDisplayCustomer(item.party_b)}`}
                          </p>
                          <div className="flex gap-3 mt-2 text-xs opacity-70">
                            <span>Expires: {isLegacyPlaceholderDate(item.expiration_date) ? "-" : item.expiration_date}</span>
                            <span>Notice deadline: {item.notice_deadline}</span>
                            <span
                              className={`font-medium ${
                                item.days_remaining <= 7
                                  ? "text-red-700"
                                  : item.days_remaining <= 30
                                  ? "text-yellow-700"
                                  : "text-gray-600"
                              }`}
                            >
                              {item.days_remaining} days remaining
                            </span>
                          </div>
                        </div>
                        <div className="flex items-center gap-2">
                          {item.auto_renew && (
                            <span className="text-xs px-2 py-0.5 bg-blue-100 text-blue-700 rounded-full">
                              Auto-renew
                            </span>
                          )}
                          <button
                            onClick={() =>
                              generateNotice(
                                item.contract_id,
                                item.suggested_notice_type
                              )
                            }
                            disabled={generating === item.contract_id}
                            className="px-3 py-1.5 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50"
                          >
                            {generating === item.contract_id
                              ? "Generating..."
                              : `Generate ${item.suggested_notice_type === "renewal_optout" ? "Opt-out" : "Termination"}`}
                          </button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Generated Notice Preview */}
            {generatedNotice && (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-lg font-semibold text-gray-800">
                    Generated Notice
                  </h2>
                  <div className="flex gap-2">
                    <button
                      onClick={copyNotice}
                      className="px-3 py-1.5 text-sm border border-gray-300 rounded-lg hover:bg-gray-50"
                    >
                      Copy to Clipboard
                    </button>
                    <button
                      onClick={() => setGeneratedNotice(null)}
                      className="px-3 py-1.5 text-sm text-gray-500 hover:text-gray-700"
                    >
                      Close
                    </button>
                  </div>
                </div>
                <div className="bg-white border border-gray-200 rounded-xl p-6">
                  <pre className="whitespace-pre-wrap font-mono text-sm text-gray-800">
                    {generatedNotice.content}
                  </pre>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
