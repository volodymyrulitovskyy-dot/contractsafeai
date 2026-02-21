"use client";

import { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import AppShell from "@/components/layout/AppShell";
import {
  getContracts,
  uploadDocuments,
  startSourceSync,
  getSourceSyncStatus,
  type SourceSyncStatusResponse,
} from "@/lib/api";
import { formatDate, formatCurrency, statusColor } from "@/lib/utils";
import toast from "react-hot-toast";
import { useDropzone } from "react-dropzone";

const TERMINAL_SYNC_STATES = new Set(["finished", "failed", "stopped", "canceled"]);

export default function ContractsPage() {
  const [contracts, setContracts] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);

  const [sourceType, setSourceType] = useState<"google_drive" | "desktop_path">("google_drive");
  const [sourceValue, setSourceValue] = useState("");
  const [recursive, setRecursive] = useState(true);
  const [maxFiles, setMaxFiles] = useState(1000);
  const [syncStarting, setSyncStarting] = useState(false);
  const [syncJobId, setSyncJobId] = useState<string | null>(null);
  const [syncStatus, setSyncStatus] = useState<SourceSyncStatusResponse | null>(null);

  const fetchContracts = useCallback(async () => {
    try {
      const res = await getContracts({ page, search: search || undefined });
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

  const onDrop = useCallback(async (acceptedFiles: File[]) => {
    if (acceptedFiles.length === 0) return;
    setUploading(true);
    try {
      const res = await uploadDocuments(acceptedFiles);
      toast.success(
        `Uploaded ${res.uploaded} file(s)${
          res.skipped_duplicates > 0
            ? `, ${res.skipped_duplicates} duplicate(s) skipped`
            : ""
        }`
      );
      fetchContracts();
    } catch (err: any) {
      toast.error(err.message);
    } finally {
      setUploading(false);
    }
  }, [fetchContracts]);

  const onStartSourceSync = useCallback(async () => {
    const source = sourceValue.trim();
    if (!source) {
      toast.error("Enter a Google Drive folder URL/ID or desktop path.");
      return;
    }

    setSyncStarting(true);
    try {
      const response = await startSourceSync({
        source_type: sourceType,
        source,
        recursive,
        max_files: maxFiles,
      });

      if (response.mode === "inline") {
        const result = response.result;
        toast.success(
          `Sync complete. Uploaded ${result?.uploaded_files ?? 0}, duplicates ${result?.skipped_duplicates ?? 0}.`
        );
        setSyncJobId(null);
        setSyncStatus(null);
        fetchContracts();
        return;
      }

      if (!response.job_id) {
        toast.error("Sync job did not return a job ID.");
        return;
      }

      setSyncJobId(response.job_id);
      setSyncStatus({
        job_id: response.job_id,
        status: response.status,
        source_type: sourceType,
        source,
        progress_current: 0,
        progress_total: 0,
        message: response.message,
      });
      toast.success("Source sync job started.");
    } catch (err: any) {
      toast.error(err.message);
    } finally {
      setSyncStarting(false);
    }
  }, [sourceValue, sourceType, recursive, maxFiles, fetchContracts]);

  useEffect(() => {
    if (!syncJobId) return;

    let isMounted = true;
    const interval = setInterval(async () => {
      try {
        const status = await getSourceSyncStatus(syncJobId);
        if (!isMounted) return;

        setSyncStatus(status);
        if (TERMINAL_SYNC_STATES.has(status.status)) {
          clearInterval(interval);
          setSyncJobId(null);

          if (status.status === "finished") {
            const result = status.result;
            toast.success(
              `Sync finished. Uploaded ${result?.uploaded_files ?? 0}, duplicates ${result?.skipped_duplicates ?? 0}, failed ${result?.failed_files ?? 0}.`
            );
            fetchContracts();
          } else {
            toast.error(status.error || "Source sync failed.");
          }
        }
      } catch (err: any) {
        if (!isMounted) return;
        clearInterval(interval);
        setSyncJobId(null);
        toast.error(err.message || "Failed to poll source sync status.");
      }
    }, 3000);

    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, [syncJobId, fetchContracts]);

  const syncPercent = syncStatus?.progress_total
    ? Math.min(100, Math.floor((syncStatus.progress_current / syncStatus.progress_total) * 100))
    : 0;

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: { "application/pdf": [".pdf"] },
    maxFiles: 100,
  });

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-gray-900">Contracts</h1>
          <div className="flex items-center gap-4">
            <input
              type="text"
              placeholder="Search contracts..."
              value={search}
              onChange={(e) => { setSearch(e.target.value); setPage(1); }}
              className="rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
            />
          </div>
        </div>

        <div
          {...getRootProps()}
          className={`border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition-colors ${
            isDragActive
              ? "border-primary-400 bg-primary-50"
              : "border-gray-300 hover:border-gray-400"
          }`}
        >
          <input {...getInputProps()} />
          {uploading ? (
            <p className="text-gray-600">Uploading...</p>
          ) : isDragActive ? (
            <p className="text-primary-600 font-medium">Drop PDFs here</p>
          ) : (
            <div>
              <p className="text-gray-600">
                Drag & drop PDF files here, or click to select
              </p>
              <p className="text-sm text-gray-400 mt-1">
                Up to 100 files at once
              </p>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-gray-200 bg-white p-6 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold text-gray-900">Bulk Source Sync</h2>
            <span className="text-xs text-gray-500">For 1000+ files</span>
          </div>
          <p className="text-sm text-gray-600">
            Pull PDFs from a Google Drive folder URL/ID or a desktop/server folder path.
          </p>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setSourceType("google_drive")}
              className={`px-3 py-2 rounded-lg border text-sm ${
                sourceType === "google_drive"
                  ? "bg-primary-600 text-white border-primary-600"
                  : "bg-white text-gray-700 border-gray-300"
              }`}
            >
              Google Drive
            </button>
            <button
              type="button"
              onClick={() => setSourceType("desktop_path")}
              className={`px-3 py-2 rounded-lg border text-sm ${
                sourceType === "desktop_path"
                  ? "bg-primary-600 text-white border-primary-600"
                  : "bg-white text-gray-700 border-gray-300"
              }`}
            >
              Desktop Path
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div className="md:col-span-2">
              <label className="block text-sm text-gray-700 mb-1">
                {sourceType === "google_drive" ? "Google Drive Folder URL or ID" : "Desktop/Server Folder Path"}
              </label>
              <input
                type="text"
                value={sourceValue}
                onChange={(e) => setSourceValue(e.target.value)}
                placeholder={
                  sourceType === "google_drive"
                    ? "https://drive.google.com/drive/folders/<folder-id>"
                    : "C:\\Contracts\\2026"
                }
                className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
              />
            </div>
            <div>
              <label className="block text-sm text-gray-700 mb-1">Max files</label>
              <input
                type="number"
                min={1}
                max={50000}
                value={maxFiles}
                onChange={(e) => setMaxFiles(Math.max(1, Number(e.target.value) || 1))}
                className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
              />
            </div>
          </div>

          <label className="inline-flex items-center gap-2 text-sm text-gray-700">
            <input
              type="checkbox"
              checked={recursive}
              onChange={(e) => setRecursive(e.target.checked)}
              className="h-4 w-4 rounded border-gray-300 text-primary-600 focus:ring-primary-500"
            />
            Include nested folders
          </label>

          <button
            type="button"
            onClick={onStartSourceSync}
            disabled={syncStarting || !!syncJobId}
            className="inline-flex items-center rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700 disabled:opacity-50"
          >
            {syncStarting ? "Starting..." : syncJobId ? "Sync Running..." : "Start Source Sync"}
          </button>

          {syncStatus && (
            <div className="rounded-lg border border-gray-200 p-3 space-y-2">
              <div className="flex items-center justify-between text-sm">
                <span className="font-medium text-gray-900">
                  Status: {syncStatus.status}
                </span>
                <span className="text-gray-500">
                  {syncStatus.progress_current}/{syncStatus.progress_total || "?"}
                </span>
              </div>
              {syncStatus.progress_total > 0 && (
                <div className="h-2 w-full rounded bg-gray-100">
                  <div
                    className="h-2 rounded bg-primary-600 transition-all"
                    style={{ width: `${syncPercent}%` }}
                  />
                </div>
              )}
              {syncStatus.message && (
                <p className="text-xs text-gray-600">{syncStatus.message}</p>
              )}
              {syncStatus.error && (
                <p className="text-xs text-red-600">{syncStatus.error}</p>
              )}
            </div>
          )}
        </div>

        {loading ? (
          <div className="text-center py-12">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600 mx-auto" />
          </div>
        ) : contracts.length === 0 ? (
          <div className="text-center py-12 text-gray-500">
            No contracts found. Upload PDFs to get started.
          </div>
        ) : (
          <div className="bg-white rounded-xl shadow-sm overflow-hidden">
            <table className="min-w-full divide-y divide-gray-200">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Title
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Type
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Parties
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Value
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Status
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Expires
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Docs
                  </th>
                </tr>
              </thead>
              <tbody className="bg-white divide-y divide-gray-200">
                {contracts.map((c) => (
                  <tr key={c.id} className="hover:bg-gray-50 transition-colors">
                    <td className="px-6 py-4">
                      <Link
                        href={`/contracts/${c.id}`}
                        className="text-primary-600 hover:text-primary-800 font-medium"
                      >
                        {c.title}
                      </Link>
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-500">
                      {c.contract_type || "-"}
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-500">
                      {c.party_a && c.party_b
                        ? `${c.party_a} / ${c.party_b}`
                        : c.party_a || "-"}
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-500">
                      {formatCurrency(c.total_value)}
                    </td>
                    <td className="px-6 py-4">
                      <span
                        className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${statusColor(
                          c.status
                        )}`}
                      >
                        {c.status}
                      </span>
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-500">
                      {formatDate(c.expiration_date)}
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-500">
                      {c.document_count}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="bg-white px-6 py-3 flex items-center justify-between border-t border-gray-200">
              <p className="text-sm text-gray-500">
                Showing {contracts.length} of {total} contracts
              </p>
              <div className="flex gap-2">
                <button
                  onClick={() => setPage(Math.max(1, page - 1))}
                  disabled={page === 1}
                  className="px-3 py-1 text-sm border rounded-lg disabled:opacity-50"
                >
                  Previous
                </button>
                <button
                  onClick={() => setPage(page + 1)}
                  disabled={contracts.length < 20}
                  className="px-3 py-1 text-sm border rounded-lg disabled:opacity-50"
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
