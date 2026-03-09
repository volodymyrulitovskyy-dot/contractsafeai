"use client";

import { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import AppShell from "@/components/layout/AppShell";
import { getContracts, rerunAllContractsExtraction, rerunContractExtraction } from "@/lib/api";
import {
  formatDate,
  formatCurrency,
  statusColor,
  sanitizeDisplayContractName,
  sanitizeDisplayCustomer,
  isLegacyPlaceholderDate,
} from "@/lib/utils";
import toast from "react-hot-toast";

export default function ContractsPage() {
  const [contracts, setContracts] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [reevaluatingIds, setReevaluatingIds] = useState<Set<string>>(new Set());
  const [reEvaluatingAll, setReEvaluatingAll] = useState(false);

  const fetchContracts = useCallback(async () => {
    try {
      const res = await getContracts({ page, search: search || undefined, processed_only: true });
      setContracts(res.items);
      setTotal(res.total);
    } catch (err: any) {
      toast.error(err.message);
    } finally {
      setLoading(false);
    }
  }, [page, search]);

  useEffect(() => {
    fetchContracts();
  }, [fetchContracts]);

  const isPendingContract = (status?: string) => {
    const normalized = (status || "").trim().toLowerCase();
    return normalized.includes("pending");
  };

  const pendingContracts = contracts.filter((c) => isPendingContract(c.status));

  const runReevaluation = async (contractId: string) => {
    if (reevaluatingIds.has(contractId)) return;
    setReevaluatingIds((prev) => new Set(prev).add(contractId));
    try {
      const res = await rerunContractExtraction(contractId);
      const skipped = Number(res.documents_skipped_active || 0);
      const message =
        skipped > 0
          ? `Queued ${res.documents_queued} document(s), skipped ${skipped}. Contract is temporarily in Pending Contracts.`
          : `Queued ${res.documents_queued} document(s) for AI re-evaluation. Contract is temporarily in Pending Contracts.`;
      toast.success(message);
      fetchContracts();
    } catch (err: any) {
      toast.error(err.message || "Failed to re-evaluate contract");
    } finally {
      setReevaluatingIds((prev) => {
        const next = new Set(prev);
        next.delete(contractId);
        return next;
      });
    }
  };

  const runReevaluationForAllPending = async () => {
    if (pendingContracts.length === 0) return;
    for (const contract of pendingContracts) {
      // Process sequentially to avoid overwhelming the queue.
      // eslint-disable-next-line no-await-in-loop
      await runReevaluation(contract.id);
    }
  };

  const runReevaluationForAllContracts = async () => {
    if (reEvaluatingAll) return;
    setReEvaluatingAll(true);
    try {
      const res = await rerunAllContractsExtraction(false);
      toast.success(
        `Queued ${res.documents_queued} docs across ${res.contracts_queued}/${res.contracts_total} contracts. They appear under Pending Contracts while processing.`
      );
      fetchContracts();
    } catch (err: any) {
      toast.error(err.message || "Failed to re-evaluate all contracts");
    } finally {
      setReEvaluatingAll(false);
    }
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">Contracts</h1>
            <p className="mt-1 text-sm text-gray-500">
              Upload new files and track processing from the{" "}
              <Link href="/new-contract" className="text-primary-600 hover:underline">
                New Contract
              </Link>{" "}
              tab.
            </p>
          </div>
          <div className="flex w-full max-w-[540px] items-center justify-end gap-2">
            <button
              type="button"
              onClick={runReevaluationForAllContracts}
              disabled={reEvaluatingAll}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {reEvaluatingAll ? "Queuing all..." : "Re-evaluate all contracts"}
            </button>
            {pendingContracts.length > 0 && (
              <button
                type="button"
                onClick={runReevaluationForAllPending}
                className="rounded-lg border border-primary-200 bg-primary-50 px-3 py-2 text-xs font-medium text-primary-700 hover:bg-primary-100"
              >
                Re-evaluate all pending ({pendingContracts.length})
              </button>
            )}
            <input
              type="text"
              placeholder="Search contracts..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              className="w-full max-w-[260px] rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
            />
          </div>
        </div>

        {loading ? (
          <div className="py-12 text-center">
            <div className="mx-auto h-8 w-8 animate-spin rounded-full border-b-2 border-primary-600" />
          </div>
        ) : contracts.length === 0 ? (
          <div className="py-12 text-center text-gray-500">
            No contracts found. Go to{" "}
            <Link href="/new-contract" className="text-primary-600 hover:underline">
              New Contract
            </Link>{" "}
            to upload PDFs.
          </div>
        ) : (
          <div className="overflow-hidden rounded-xl bg-white shadow-sm">
            <table className="min-w-full divide-y divide-gray-200">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                    Customer
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                    Contract Name
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                    Contract Type
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                    Value
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                    Status
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                    Expires
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                    Docs
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-200 bg-white">
                {contracts.map((c) => (
                  <tr key={c.id} className="transition-colors hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm text-gray-700">
                      {sanitizeDisplayCustomer(c.customer_name, c.party_b, c.party_a) || "-"}
                    </td>
                    <td className="px-6 py-4">
                      <Link
                        href={`/contracts/${c.id}`}
                        className="font-medium text-primary-600 hover:text-primary-800"
                      >
                        {sanitizeDisplayContractName(c.contract_name, c.title) || "-"}
                      </Link>
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-500">{c.contract_type || "-"}</td>
                    <td className="px-6 py-4 text-sm text-gray-500">
                      {formatCurrency(c.total_value)}
                    </td>
                    <td className="px-6 py-4">
                      <span
                        className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${statusColor(
                          c.status
                        )}`}
                      >
                        {c.status}
                      </span>
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-500">
                      {isLegacyPlaceholderDate(c.expiration_date) ? "-" : formatDate(c.expiration_date)}
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-500">{c.document_count}</td>
                    <td className="px-6 py-4 text-sm text-gray-500">
                      {isPendingContract(c.status) ? (
                        <button
                          type="button"
                          onClick={() => runReevaluation(c.id)}
                          disabled={reevaluatingIds.has(c.id)}
                          className="rounded-lg border border-primary-200 bg-primary-50 px-2.5 py-1 text-xs font-medium text-primary-700 hover:bg-primary-100 disabled:cursor-not-allowed disabled:opacity-60"
                        >
                          {reevaluatingIds.has(c.id) ? "Re-evaluating..." : "Re-evaluate with AI"}
                        </button>
                      ) : (
                        "-"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div className="flex items-center justify-between border-t border-gray-200 bg-white px-6 py-3">
              <p className="text-sm text-gray-500">Showing {contracts.length} of {total} contracts</p>
              <div className="flex gap-2">
                <button
                  onClick={() => setPage(Math.max(1, page - 1))}
                  disabled={page === 1}
                  className="rounded-lg border px-3 py-1 text-sm disabled:opacity-50"
                >
                  Previous
                </button>
                <button
                  onClick={() => setPage(page + 1)}
                  disabled={contracts.length < 20}
                  className="rounded-lg border px-3 py-1 text-sm disabled:opacity-50"
                >
                  Next
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
