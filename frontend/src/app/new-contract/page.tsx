"use client";

import { useState, useEffect, useCallback, useMemo, useRef, type ChangeEvent, type DragEvent } from "react";
import Link from "next/link";
import AppShell from "@/components/layout/AppShell";
import {
  getDocumentStatus,
  uploadDocuments,
  processNextInlineDocument,
  startSourceSync,
  getSourceSyncStatus,
  rerunContractExtraction,
  type SourceSyncStatusResponse,
} from "@/lib/api";
import { statusColor } from "@/lib/utils";
import toast from "react-hot-toast";

const TERMINAL_SYNC_STATES = new Set(["finished", "failed", "stopped", "canceled"]);
const ACTIVE_INGESTION_STATES = new Set([
  "extracting_text",
  "classifying",
  "matching",
  "indexing",
  "extracting_fields",
  "processing",
]);
const QUEUED_INGESTION_STATES = new Set(["queued", "uploaded"]);
const REEVALUATION_PENDING_STATUSES = new Set([
  "queued",
  "uploaded",
  "processing",
  "extracting_text",
  "classifying",
  "matching",
  "extracting_fields",
  "indexing",
  "failed",
]);

export default function NewContractPage() {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [uploading, setUploading] = useState(false);
  const [isDragActive, setIsDragActive] = useState(false);
  const [documentStatuses, setDocumentStatuses] = useState<any[]>([]);
  const [statusLoading, setStatusLoading] = useState(false);
  const [queueDraining, setQueueDraining] = useState(false);
  const [canDrainInlineQueue, setCanDrainInlineQueue] = useState(true);
  const [reevaluatingContractIds, setReevaluatingContractIds] = useState<Set<string>>(new Set());

  const [sourceType, setSourceType] = useState<"google_drive" | "desktop_path">("google_drive");
  const [sourceValue, setSourceValue] = useState("");
  const [recursive, setRecursive] = useState(true);
  const [maxFiles, setMaxFiles] = useState(1000);
  const [syncStarting, setSyncStarting] = useState(false);
  const [syncJobId, setSyncJobId] = useState<string | null>(null);
  const [syncStatus, setSyncStatus] = useState<SourceSyncStatusResponse | null>(null);

  const fetchDocumentStatuses = useCallback(async () => {
    setStatusLoading(true);
    try {
      const statuses = await getDocumentStatus();
      setDocumentStatuses(statuses);
    } catch (err: any) {
      toast.error(err.message || "Failed to load pending contracts");
    } finally {
      setStatusLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchDocumentStatuses();
  }, [fetchDocumentStatuses]);

  const uploadSelectedFiles = useCallback(async (acceptedFiles: File[]) => {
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
      fetchDocumentStatuses();
    } catch (err: any) {
      toast.error(err.message);
    } finally {
      setUploading(false);
    }
  }, [fetchDocumentStatuses]);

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
        fetchDocumentStatuses();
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
  }, [sourceValue, sourceType, recursive, maxFiles, fetchDocumentStatuses]);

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
            fetchDocumentStatuses();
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
  }, [syncJobId, fetchDocumentStatuses]);

  useEffect(() => {
    if (documentStatuses.length === 0) return;
    if (
      !documentStatuses.some(
        (doc) =>
          ACTIVE_INGESTION_STATES.has(doc.processing_status) ||
          QUEUED_INGESTION_STATES.has(doc.processing_status)
      )
    ) {
      return;
    }

    const interval = setInterval(() => {
      fetchDocumentStatuses();
    }, 3000);

    return () => clearInterval(interval);
  }, [documentStatuses, fetchDocumentStatuses]);

  const processInlineQueue = useCallback(async () => {
    if (queueDraining) return;
    if (!canDrainInlineQueue) return;

    const hasActive = documentStatuses.some((doc) => ACTIVE_INGESTION_STATES.has(doc.processing_status));
    const hasQueued = documentStatuses.some((doc) => QUEUED_INGESTION_STATES.has(doc.processing_status));
    if (!hasQueued || hasActive) return;

    setQueueDraining(true);
    try {
      const res = await processNextInlineDocument();
      if (res.mode === "queue" || res.status === "managed_by_worker") {
        setCanDrainInlineQueue(false);
        return;
      }
      await fetchDocumentStatuses();
    } catch (err: any) {
      const msg = String(err?.message || "");
      if (!msg.toLowerCase().includes("session expired")) {
        toast.error(err.message || "Failed to process document queue");
      }
    } finally {
      setQueueDraining(false);
    }
  }, [canDrainInlineQueue, documentStatuses, fetchDocumentStatuses, queueDraining]);

  useEffect(() => {
    processInlineQueue();
  }, [processInlineQueue]);

  const syncPercent = syncStatus?.progress_total
    ? Math.min(100, Math.floor((syncStatus.progress_current / syncStatus.progress_total) * 100))
    : 0;

  const onFileInputChange = useCallback(async (event: ChangeEvent<HTMLInputElement>) => {
    const selectedFiles = event.target.files ? Array.from(event.target.files) : [];
    event.target.value = "";
    if (selectedFiles.length === 0) return;
    const pdfFiles = selectedFiles.filter(
      (file) => file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf")
    );
    if (pdfFiles.length !== selectedFiles.length) {
      toast.error("Only PDF files are allowed.");
    }
    if (pdfFiles.length > 100) {
      toast.error("Maximum 100 files per upload.");
      await uploadSelectedFiles(pdfFiles.slice(0, 100));
      return;
    }
    await uploadSelectedFiles(pdfFiles);
  }, [uploadSelectedFiles]);

  const onDropZoneDrop = useCallback(async (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    event.stopPropagation();
    setIsDragActive(false);

    const droppedFiles = Array.from(event.dataTransfer.files || []);
    if (droppedFiles.length === 0) return;

    const pdfFiles = droppedFiles.filter(
      (file) => file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf")
    );
    if (pdfFiles.length !== droppedFiles.length) {
      toast.error("Only PDF files are allowed.");
    }
    if (pdfFiles.length > 100) {
      toast.error("Maximum 100 files per upload.");
      await uploadSelectedFiles(pdfFiles.slice(0, 100));
      return;
    }

    await uploadSelectedFiles(pdfFiles);
  }, [uploadSelectedFiles]);

  const openFilePicker = useCallback(() => {
    if (uploading) return;
    fileInputRef.current?.click();
  }, [uploading]);

  const isPendingForReevaluation = useCallback((status: string | null | undefined) => {
    const normalized = (status || "").trim().toLowerCase();
    return REEVALUATION_PENDING_STATUSES.has(normalized);
  }, []);

  const reevaluateContract = useCallback(async (contractId: string) => {
    if (!contractId || reevaluatingContractIds.has(contractId)) return;
    setReevaluatingContractIds((prev) => new Set(prev).add(contractId));
    try {
      const res = await rerunContractExtraction(contractId);
      const skipped = Number(res.documents_skipped_active || 0);
      toast.success(
        skipped > 0
          ? `Queued ${res.documents_queued} docs, skipped ${skipped} active`
          : `Queued ${res.documents_queued} document(s) for AI re-evaluation`
      );
      await fetchDocumentStatuses();
    } catch (err: any) {
      toast.error(err.message || "Failed to re-evaluate contract");
    } finally {
      setReevaluatingContractIds((prev) => {
        const next = new Set(prev);
        next.delete(contractId);
        return next;
      });
    }
  }, [fetchDocumentStatuses, reevaluatingContractIds]);

  const reevaluateAllPendingContracts = useCallback(async () => {
    const pendingIds = Array.from(
      new Set(
        documentStatuses
          .filter((doc) => doc.contract_id && isPendingForReevaluation(doc.processing_status))
          .map((doc) => String(doc.contract_id))
      )
    );
    for (const contractId of pendingIds) {
      // Keep requests sequential to avoid queue spikes.
      // eslint-disable-next-line no-await-in-loop
      await reevaluateContract(contractId);
    }
  }, [documentStatuses, isPendingForReevaluation, reevaluateContract]);

  const pendingContractCount = new Set(
    documentStatuses
      .filter((doc) => doc.contract_id && isPendingForReevaluation(doc.processing_status))
      .map((doc) => String(doc.contract_id))
  ).size;

  const pendingContractsInQueue = useMemo(() => {
    const grouped = new Map<
      string,
      {
        contractId: string;
        documents: number;
        queued: number;
        active: number;
        failed: number;
      }
    >();

    for (const doc of documentStatuses) {
      const contractId = String(doc.contract_id || "").trim();
      if (!contractId) continue;

      if (!grouped.has(contractId)) {
        grouped.set(contractId, {
          contractId,
          documents: 0,
          queued: 0,
          active: 0,
          failed: 0,
        });
      }
      const entry = grouped.get(contractId)!;
      entry.documents += 1;

      const status = String(doc.processing_status || "").trim().toLowerCase();
      if (QUEUED_INGESTION_STATES.has(status)) entry.queued += 1;
      if (ACTIVE_INGESTION_STATES.has(status)) entry.active += 1;
      if (status === "failed") entry.failed += 1;
    }

    return Array.from(grouped.values()).sort((a, b) => {
      const aPriority = (a.active > 0 ? 3 : 0) + (a.queued > 0 ? 2 : 0) + (a.failed > 0 ? 1 : 0);
      const bPriority = (b.active > 0 ? 3 : 0) + (b.queued > 0 ? 2 : 0) + (b.failed > 0 ? 1 : 0);
      if (aPriority !== bPriority) return bPriority - aPriority;
      return b.documents - a.documents;
    });
  }, [documentStatuses]);

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-gray-900">New Contract</h1>
        </div>

        <div
          role="button"
          tabIndex={0}
          onClick={openFilePicker}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === " ") {
              event.preventDefault();
              openFilePicker();
            }
          }}
          onDragEnter={(event) => {
            event.preventDefault();
            event.stopPropagation();
            setIsDragActive(true);
          }}
          onDragOver={(event) => {
            event.preventDefault();
            event.stopPropagation();
            setIsDragActive(true);
          }}
          onDragLeave={(event) => {
            event.preventDefault();
            event.stopPropagation();
            setIsDragActive(false);
          }}
          onDrop={onDropZoneDrop}
          className={`relative border-2 border-dashed rounded-xl p-8 text-center transition-colors ${
            isDragActive
              ? "border-primary-400 bg-primary-50"
              : "border-gray-300 hover:border-gray-400"
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            multiple
            onChange={onFileInputChange}
            disabled={uploading}
            className="hidden"
            aria-label="Select PDF files"
          />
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
              <button
                type="button"
                onClick={(event) => {
                  event.stopPropagation();
                  openFilePicker();
                }}
                className="mt-3 inline-flex items-center rounded-lg border border-primary-300 bg-primary-50 px-3 py-1.5 text-sm font-medium text-primary-700 hover:bg-primary-100"
              >
                Select PDF Files
              </button>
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

        <div className="rounded-xl border border-gray-200 bg-white p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-lg font-semibold text-gray-900">Pending Contracts</h2>
              {queueDraining && (
                <p className="text-xs text-primary-600 mt-0.5">Queue is processing one document at a time...</p>
              )}
            </div>
            <div className="flex items-center gap-2">
              {pendingContractCount > 0 && (
                <button
                  type="button"
                  onClick={reevaluateAllPendingContracts}
                  className="rounded-lg border border-primary-200 bg-primary-50 px-3 py-1.5 text-xs font-medium text-primary-700 hover:bg-primary-100"
                >
                  Re-evaluate all pending ({pendingContractCount})
                </button>
              )}
              <button
                type="button"
                onClick={fetchDocumentStatuses}
                disabled={statusLoading}
                className="rounded-lg border border-gray-300 px-3 py-1.5 text-xs text-gray-700 hover:bg-gray-50 disabled:opacity-50"
              >
                {statusLoading ? "Refreshing..." : "Refresh"}
              </button>
            </div>
          </div>

          {documentStatuses.length === 0 ? (
            <p className="text-sm text-gray-500">No pending contracts right now.</p>
          ) : (
            <div className="space-y-4">
              {pendingContractsInQueue.length > 0 && (
                <div className="overflow-x-auto rounded-lg border border-gray-200">
                  <table className="min-w-full text-sm">
                    <thead className="bg-gray-50">
                      <tr className="text-left text-xs uppercase tracking-[0.1em] text-gray-500">
                        <th className="px-3 py-2">Contract</th>
                        <th className="px-3 py-2">Documents</th>
                        <th className="px-3 py-2">Queue State</th>
                        <th className="px-3 py-2">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {pendingContractsInQueue.map((entry) => (
                        <tr key={entry.contractId} className="border-t border-gray-100">
                          <td className="px-3 py-2 text-gray-800">
                            <Link href={`/contracts/${entry.contractId}`} className="text-primary-600 hover:underline">
                              {entry.contractId}
                            </Link>
                          </td>
                          <td className="px-3 py-2 text-gray-600">{entry.documents}</td>
                          <td className="px-3 py-2 text-gray-600">
                            <span className="text-xs">
                              {entry.queued > 0 ? `${entry.queued} queued` : ""}
                              {entry.queued > 0 && entry.active > 0 ? " • " : ""}
                              {entry.active > 0 ? `${entry.active} processing` : ""}
                              {(entry.queued > 0 || entry.active > 0) && entry.failed > 0 ? " • " : ""}
                              {entry.failed > 0 ? `${entry.failed} failed` : ""}
                              {entry.queued === 0 && entry.active === 0 && entry.failed === 0 ? "idle" : ""}
                            </span>
                          </td>
                          <td className="px-3 py-2">
                            <button
                              type="button"
                              onClick={() => reevaluateContract(entry.contractId)}
                              disabled={reevaluatingContractIds.has(entry.contractId)}
                              className="rounded-lg border border-primary-200 bg-primary-50 px-2.5 py-1 text-xs font-medium text-primary-700 hover:bg-primary-100 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                              {reevaluatingContractIds.has(entry.contractId)
                                ? "Re-evaluating..."
                                : "Re-evaluate with AI"}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <div className="overflow-x-auto">
                <table className="min-w-full text-sm">
                  <thead className="bg-gray-50">
                    <tr className="text-left text-xs uppercase tracking-[0.1em] text-gray-500">
                      <th className="px-3 py-2">File</th>
                      <th className="px-3 py-2">Status</th>
                      <th className="px-3 py-2">Type</th>
                      <th className="px-3 py-2">Contract</th>
                      <th className="px-3 py-2">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {documentStatuses.map((doc) => (
                      <tr key={doc.document_id} className="border-t border-gray-100">
                        <td className="px-3 py-2">
                          <p className="max-w-[340px] truncate text-gray-900">{doc.filename}</p>
                          {doc.processing_error && (
                            <p className="mt-0.5 text-xs text-red-600">{doc.processing_error}</p>
                          )}
                        </td>
                        <td className="px-3 py-2">
                          <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${statusColor(doc.processing_status)}`}>
                            {doc.processing_status}
                          </span>
                        </td>
                        <td className="px-3 py-2 text-gray-600">{doc.document_type || "-"}</td>
                        <td className="px-3 py-2 text-gray-600">
                          {doc.contract_id ? (
                            <Link href={`/contracts/${doc.contract_id}`} className="text-primary-600 hover:underline">
                              Open Contract
                            </Link>
                          ) : (
                            "-"
                          )}
                        </td>
                        <td className="px-3 py-2 text-gray-600">
                          {doc.contract_id && isPendingForReevaluation(doc.processing_status) ? (
                            <button
                              type="button"
                              onClick={() => reevaluateContract(doc.contract_id)}
                              disabled={reevaluatingContractIds.has(String(doc.contract_id))}
                              className="rounded-lg border border-primary-200 bg-primary-50 px-2.5 py-1 text-xs font-medium text-primary-700 hover:bg-primary-100 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                              {reevaluatingContractIds.has(String(doc.contract_id))
                                ? "Re-evaluating..."
                                : "Re-evaluate with AI"}
                            </button>
                          ) : (
                            "-"
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
