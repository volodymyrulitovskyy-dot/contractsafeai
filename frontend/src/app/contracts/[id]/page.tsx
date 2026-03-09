"use client";

import { useEffect, useMemo, useState } from "react";
import { useParams } from "next/navigation";
import { useDropzone } from "react-dropzone";
import toast from "react-hot-toast";

import AppShell from "@/components/layout/AppShell";
import {
  ExtractionProfile,
  getContract,
  getExtractedFields,
  getExtractionProfile,
  rerunContractExtraction,
  updateContract,
  updateExtractedField,
  uploadDocuments,
} from "@/lib/api";
import {
  formatCurrency,
  formatDate,
  statusColor,
  sanitizeDisplayContractName,
  sanitizeDisplayCustomer,
  isLegacyPlaceholderDate,
  isLegacyPlaceholderPaymentTerms,
  isLegacyPlaceholderTotalValue,
} from "@/lib/utils";

const CORE_CAPTURE_KEYS = new Set([
  "customer_name",
  "contract_name",
  "effective_date",
  "expiration_date",
  "total_value",
  "payment_terms",
  "liquidated_damages",
  "key_terms",
]);

export default function ContractDetailPage() {
  const params = useParams();
  const contractId = params.id as string;
  const [contract, setContract] = useState<any>(null);
  const [fields, setFields] = useState<any[]>([]);
  const [profile, setProfile] = useState<ExtractionProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState("capture");
  const [editing, setEditing] = useState<string | null>(null);
  const [editingExtractedFieldId, setEditingExtractedFieldId] = useState<string | null>(null);
  const [extractedDraftValue, setExtractedDraftValue] = useState("");
  const [reEvaluating, setReEvaluating] = useState(false);

  useEffect(() => {
    async function load() {
      try {
        const [contractData, extractedFields, extractionProfile] = await Promise.all([
          getContract(contractId),
          getExtractedFields(contractId),
          getExtractionProfile(),
        ]);
        setContract(contractData);
        setFields(extractedFields);
        setProfile(extractionProfile);
      } catch (err: any) {
        toast.error(err.message);
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [contractId]);

  const latestFieldByName = useMemo(() => {
    const map = new Map<string, any>();
    for (const field of fields) {
      if (!map.has(field.field_name)) {
        map.set(field.field_name, field);
      }
    }
    return map;
  }, [fields]);

  const billingMilestones = useMemo(() => {
    return (contract?.milestones || []).filter((m: any) => m.milestone_type === "billing");
  }, [contract]);

  const revenueMilestones = useMemo(() => {
    return (contract?.milestones || []).filter((m: any) => m.milestone_type === "revenue");
  }, [contract]);

  const customConfiguredFields = useMemo(() => {
    return (profile?.fields || []).filter((field) => field.enabled && !CORE_CAPTURE_KEYS.has(field.key));
  }, [profile]);

  const handleFieldSave = async (fieldName: string, value: string) => {
    try {
      await updateContract(contractId, { [fieldName]: value });
      setContract({ ...contract, [fieldName]: value });
      setEditing(null);
      toast.success("Field updated");
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  const handleExtractedFieldSave = async (fieldId: string) => {
    try {
      await updateExtractedField(contractId, fieldId, extractedDraftValue);
      const refreshed = await getExtractedFields(contractId);
      setFields(refreshed);
      setEditingExtractedFieldId(null);
      setExtractedDraftValue("");
      toast.success("Extracted field updated");
    } catch (err: any) {
      toast.error(err.message || "Failed to update extracted field");
    }
  };

  const onDrop = async (acceptedFiles: File[]) => {
    try {
      await uploadDocuments(acceptedFiles, contractId);
      toast.success("Documents uploaded");
      const [contractData, extractedFields] = await Promise.all([getContract(contractId), getExtractedFields(contractId)]);
      setContract(contractData);
      setFields(extractedFields);
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  const onDropRejected = () => {
    toast.error("Only PDF files are allowed.");
  };

  const { getRootProps, getInputProps } = useDropzone({
    onDrop,
    onDropRejected,
    accept: { "application/pdf": [".pdf"] },
  });

  function getExtractedField(name: string) {
    return latestFieldByName.get(name);
  }

  function getExtractedValue(name: string, fallback?: string | null) {
    const field = getExtractedField(name);
    return field?.human_value || field?.field_value || fallback || null;
  }

  function getDisplayExtractedFieldValue(field: any): string | null {
    const value = field?.human_value || field?.field_value || null;
    if (!value) return null;
    if (field.field_name === "customer_name") {
      return sanitizeDisplayCustomer(value, contract?.party_b, contract?.party_a);
    }
    if (field.field_name === "contract_name") {
      return sanitizeDisplayContractName(value, contract?.title);
    }
    if (field.field_name === "payment_terms" && isLegacyPlaceholderPaymentTerms(value)) {
      return null;
    }
    return value;
  }

  function renderKeyTerms() {
    const raw = getExtractedValue("key_terms");
    if (!raw) return null;
    try {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        return parsed.filter(Boolean).join("\n");
      }
      if (typeof parsed === "string") return parsed;
      return raw;
    } catch {
      return raw;
    }
  }

  const tabs = [
    { id: "capture", label: "Capture Form" },
    { id: "overview", label: "Overview" },
    { id: "documents", label: `Documents (${contract?.documents?.length || 0})` },
    { id: "extraction", label: "Extracted Data" },
    { id: "milestones", label: "Milestones" },
    { id: "deliverables", label: "Deliverables" },
    { id: "obligations", label: "Obligations" },
  ];

  const extractedPaymentTerms = getExtractedValue("payment_terms");
  const displayPaymentTerms = !isLegacyPlaceholderPaymentTerms(contract.payment_terms)
    ? contract.payment_terms
    : !isLegacyPlaceholderPaymentTerms(extractedPaymentTerms)
    ? extractedPaymentTerms
    : null;

  const isPendingStatus = ((contract?.status || "").trim().toLowerCase().includes("pending"));

  const runReevaluation = async () => {
    if (!contractId || reEvaluating) return;
    setReEvaluating(true);
    try {
      const res = await rerunContractExtraction(contractId);
      const skipped = Number(res.documents_skipped_active || 0);
      toast.success(
        skipped > 0
          ? `Queued ${res.documents_queued} doc(s), skipped ${skipped} active`
          : `Queued ${res.documents_queued} document(s) for AI re-evaluation`
      );
      const [contractData, extractedFields] = await Promise.all([getContract(contractId), getExtractedFields(contractId)]);
      setContract(contractData);
      setFields(extractedFields);
    } catch (err: any) {
      toast.error(err.message || "Failed to re-evaluate with AI");
    } finally {
      setReEvaluating(false);
    }
  };

  const EditableField = ({ label, field, value, type = "text" }: any) => (
    <div className="flex justify-between items-start py-2 border-b border-gray-100">
      <span className="text-sm text-gray-500 w-40">{label}</span>
      {editing === field ? (
        <div className="flex items-center gap-2">
          <input
            type={type}
            defaultValue={value || ""}
            className="border rounded px-2 py-1 text-sm"
            onKeyDown={(e: any) => {
              if (e.key === "Enter") handleFieldSave(field, e.target.value);
              if (e.key === "Escape") setEditing(null);
            }}
            autoFocus
          />
          <button onClick={() => setEditing(null)} className="text-xs text-gray-400">
            Cancel
          </button>
        </div>
      ) : (
        <span
          className="text-sm text-gray-900 cursor-pointer hover:text-primary-600"
          onClick={() => setEditing(field)}
          title="Click to edit"
        >
          {value || "-"}
        </span>
      )}
    </div>
  );

  const CaptureRow = ({ label, value, fieldName, multiline = false }: { label: string; value: string | null; fieldName?: string; multiline?: boolean }) => {
    const extracted = fieldName ? getExtractedField(fieldName) : null;
    return (
      <div className="rounded-lg border border-slate-200 bg-white p-3">
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs uppercase tracking-[0.12em] text-slate-500">{label}</p>
          {extracted?.confidence != null && (
            <span className="text-xs text-slate-500">
              {(Number(extracted.confidence) * 100).toFixed(0)}%
            </span>
          )}
        </div>
        <p className={`mt-1 text-sm text-slate-900 ${multiline ? "whitespace-pre-wrap" : ""}`}>{value || "-"}</p>
      </div>
    );
  };

  if (loading) {
    return (
      <AppShell>
        <div className="flex justify-center py-12">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600" />
        </div>
      </AppShell>
    );
  }

  if (!contract) {
    return (
      <AppShell>
        <p className="text-gray-500">Contract not found</p>
      </AppShell>
    );
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex items-start justify-between">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">{sanitizeDisplayContractName(contract.title) || "Untitled Contract"}</h1>
            <div className="flex items-center gap-3 mt-2">
              <span className={`px-2.5 py-0.5 rounded-full text-xs font-medium ${statusColor(contract.status)}`}>
                {contract.status}
              </span>
              {contract.contract_type && <span className="text-sm text-gray-500">{contract.contract_type}</span>}
              {contract.risk_score != null && (
                <span
                  className={`text-sm ${
                    contract.risk_score > 0.6 ? "text-red-600" : contract.risk_score > 0.3 ? "text-yellow-600" : "text-green-600"
                  }`}
                >
                  Risk: {(contract.risk_score * 100).toFixed(0)}%
                </span>
              )}
            </div>
          </div>
          {isPendingStatus && (
            <button
              type="button"
              onClick={runReevaluation}
              disabled={reEvaluating}
              className="rounded-lg border border-primary-200 bg-primary-50 px-3 py-2 text-xs font-medium text-primary-700 hover:bg-primary-100 disabled:opacity-60"
            >
              {reEvaluating ? "Re-evaluating..." : "Re-evaluate with AI"}
            </button>
          )}
        </div>

        <div className="border-b border-gray-200">
          <nav className="flex -mb-px flex-wrap gap-x-6">
            {tabs.map((tab) => (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`py-4 px-1 border-b-2 font-medium text-sm ${
                  activeTab === tab.id ? "border-primary-500 text-primary-600" : "border-transparent text-gray-500 hover:text-gray-700"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </nav>
        </div>

        <div className="bg-white rounded-xl shadow-sm p-6">
          {activeTab === "capture" && (
            <div className="space-y-6">
              <div className="grid gap-3 md:grid-cols-2">
                <CaptureRow
                  label="Customer Name"
                  fieldName="customer_name"
                  value={sanitizeDisplayCustomer(getExtractedValue("customer_name"), contract.party_b, contract.party_a)}
                />
                <CaptureRow
                  label="Contract Name"
                  fieldName="contract_name"
                  value={sanitizeDisplayContractName(getExtractedValue("contract_name"), contract.title)}
                />
                <CaptureRow
                  label="Start Date"
                  fieldName="effective_date"
                  value={
                    contract.effective_date && !isLegacyPlaceholderDate(contract.effective_date)
                      ? formatDate(contract.effective_date)
                      : getExtractedValue("effective_date")
                  }
                />
                <CaptureRow
                  label="End Date"
                  fieldName="expiration_date"
                  value={
                    contract.expiration_date && !isLegacyPlaceholderDate(contract.expiration_date)
                      ? formatDate(contract.expiration_date)
                      : getExtractedValue("expiration_date")
                  }
                />
                <CaptureRow
                  label="Contract Value"
                  fieldName="total_value"
                  value={
                    contract.total_value != null && !isLegacyPlaceholderTotalValue(contract.total_value)
                      ? formatCurrency(contract.total_value, contract.currency || "USD")
                      : getExtractedValue("total_value")
                  }
                />
                <CaptureRow label="Payment Terms" fieldName="payment_terms" value={displayPaymentTerms} />
                <CaptureRow label="Liquidated Damages" fieldName="liquidated_damages" value={getExtractedValue("liquidated_damages")} multiline />
                <CaptureRow label="Key Terms" fieldName="key_terms" value={renderKeyTerms()} multiline />
              </div>

              {customConfiguredFields.length > 0 && (
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">Additional Configured Fields</h3>
                  <div className="mt-3 grid gap-3 md:grid-cols-2">
                    {customConfiguredFields.map((field) => (
                      <CaptureRow key={field.key} label={field.label} fieldName={field.key} value={getExtractedValue(field.key)} multiline={field.type === "long_text"} />
                    ))}
                  </div>
                </div>
              )}

              {(profile?.tables?.billing_milestones ?? true) && (
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">Billing Milestones</h3>
                  {billingMilestones.length === 0 ? (
                    <p className="mt-2 text-sm text-slate-500">No billing milestones extracted.</p>
                  ) : (
                    <div className="mt-2 overflow-x-auto rounded-lg border border-slate-200">
                      <table className="min-w-full text-sm">
                        <thead className="bg-slate-50">
                          <tr className="text-left text-xs uppercase tracking-[0.1em] text-slate-500">
                            <th className="px-3 py-2">Title</th>
                            <th className="px-3 py-2">Due Date</th>
                            <th className="px-3 py-2">Amount</th>
                            <th className="px-3 py-2">Status</th>
                          </tr>
                        </thead>
                        <tbody>
                          {billingMilestones.map((milestone: any) => (
                            <tr key={milestone.id} className="border-t border-slate-100">
                              <td className="px-3 py-2">{milestone.title}</td>
                              <td className="px-3 py-2">{milestone.due_date ? formatDate(milestone.due_date) : "-"}</td>
                              <td className="px-3 py-2">{milestone.amount != null ? formatCurrency(milestone.amount, milestone.currency || "USD") : "-"}</td>
                              <td className="px-3 py-2">{milestone.status}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {(profile?.tables?.revenue_milestones ?? true) && (
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">Revenue Milestones</h3>
                  {revenueMilestones.length === 0 ? (
                    <p className="mt-2 text-sm text-slate-500">No revenue milestones extracted.</p>
                  ) : (
                    <div className="mt-2 overflow-x-auto rounded-lg border border-slate-200">
                      <table className="min-w-full text-sm">
                        <thead className="bg-slate-50">
                          <tr className="text-left text-xs uppercase tracking-[0.1em] text-slate-500">
                            <th className="px-3 py-2">Title</th>
                            <th className="px-3 py-2">Due Date</th>
                            <th className="px-3 py-2">Amount</th>
                            <th className="px-3 py-2">Status</th>
                          </tr>
                        </thead>
                        <tbody>
                          {revenueMilestones.map((milestone: any) => (
                            <tr key={milestone.id} className="border-t border-slate-100">
                              <td className="px-3 py-2">{milestone.title}</td>
                              <td className="px-3 py-2">{milestone.due_date ? formatDate(milestone.due_date) : "-"}</td>
                              <td className="px-3 py-2">{milestone.amount != null ? formatCurrency(milestone.amount, milestone.currency || "USD") : "-"}</td>
                              <td className="px-3 py-2">{milestone.status}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {(profile?.tables?.deliverables ?? true) && (
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">Key Deliverables</h3>
                  {(contract.deliverables || []).length === 0 ? (
                    <p className="mt-2 text-sm text-slate-500">No deliverables extracted.</p>
                  ) : (
                    <div className="mt-2 space-y-2">
                      {contract.deliverables.map((deliverable: any) => (
                        <div key={deliverable.id} className="rounded-lg border border-slate-200 p-3">
                          <p className="text-sm font-medium text-slate-900">{deliverable.title}</p>
                          {deliverable.description && <p className="mt-1 text-sm text-slate-600">{deliverable.description}</p>}
                          <p className="mt-1 text-xs text-slate-500">
                            {deliverable.due_date ? `Due: ${formatDate(deliverable.due_date)} | ` : ""}
                            {deliverable.total_price ? `Total: ${formatCurrency(deliverable.total_price)}` : ""}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {activeTab === "overview" && (
            <div className="space-y-1">
              <EditableField label="Title" field="title" value={sanitizeDisplayContractName(contract.title)} />
              <EditableField label="Party A" field="party_a" value={sanitizeDisplayCustomer(contract.party_a)} />
              <EditableField label="Party B" field="party_b" value={sanitizeDisplayCustomer(contract.party_b)} />
              <EditableField label="Effective Date" field="effective_date" value={contract.effective_date} type="date" />
              <EditableField label="Expiration Date" field="expiration_date" value={contract.expiration_date} type="date" />
              <EditableField label="Total Value" field="total_value" value={contract.total_value} type="number" />
              <EditableField label="Currency" field="currency" value={contract.currency} />
              <EditableField label="Payment Terms" field="payment_terms" value={displayPaymentTerms} />
              <EditableField label="Auto Renew" field="auto_renew" value={contract.auto_renew ? "Yes" : "No"} />
              <EditableField label="Notice Period" field="notice_period_days" value={contract.notice_period_days ? `${contract.notice_period_days} days` : null} />
            </div>
          )}

          {activeTab === "documents" && (
            <div className="space-y-4">
              <div {...getRootProps()} className="border-2 border-dashed rounded-lg p-6 text-center cursor-pointer hover:border-gray-400">
                <input {...getInputProps()} />
                <p className="text-sm text-gray-500">Drop PDFs here to add to this contract</p>
              </div>
              {contract.documents?.map((doc: any) => (
                <div key={doc.id} className="flex items-center justify-between p-4 border rounded-lg">
                  <div>
                    <p className="font-medium text-sm">{doc.filename}</p>
                    <p className="text-xs text-gray-500">
                      {doc.document_type || "Unclassified"} - {doc.page_count || "?"} pages - {(doc.file_size / 1024).toFixed(0)}KB
                    </p>
                  </div>
                  <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${statusColor(doc.processing_status)}`}>
                    {doc.processing_status}
                  </span>
                </div>
              ))}
            </div>
          )}

          {activeTab === "extraction" && (
            <div className="space-y-2">
              {fields.length === 0 ? (
                <p className="text-gray-500 text-sm">No extracted fields yet. Upload and process documents first.</p>
              ) : (
                fields.map((field: any) => (
                  <div key={field.id} className="flex items-start justify-between p-3 border rounded-lg">
                    <div className="flex-1">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-sm">{field.field_name}</span>
                        {field.confidence != null && (
                          <span className={`text-xs ${field.confidence > 0.8 ? "text-green-600" : field.confidence > 0.5 ? "text-yellow-600" : "text-red-600"}`}>
                            {(field.confidence * 100).toFixed(0)}%
                          </span>
                        )}
                        {field.human_verified && <span className="text-xs text-green-600 bg-green-50 px-1.5 py-0.5 rounded">Verified</span>}
                        {field.needs_review && !field.human_verified && <span className="text-xs text-yellow-600 bg-yellow-50 px-1.5 py-0.5 rounded">Needs Review</span>}
                      </div>
                      {editingExtractedFieldId === field.id ? (
                        <div className="mt-2 space-y-2">
                          <textarea
                            value={extractedDraftValue}
                            onChange={(e) => setExtractedDraftValue(e.target.value)}
                            rows={3}
                            className="w-full rounded border border-gray-300 px-2 py-1 text-sm"
                          />
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => handleExtractedFieldSave(field.id)}
                              className="rounded bg-primary-600 px-2.5 py-1 text-xs text-white hover:bg-primary-700"
                            >
                              Save
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setEditingExtractedFieldId(null);
                                setExtractedDraftValue("");
                              }}
                              className="rounded border border-gray-300 px-2.5 py-1 text-xs text-gray-600 hover:bg-gray-50"
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      ) : (
                        <p className="text-sm mt-1 whitespace-pre-wrap">{getDisplayExtractedFieldValue(field) || "-"}</p>
                      )}
                      {field.source_snippet && (
                        <p className="text-xs text-gray-400 mt-1 italic">
                          Source (p.{field.page_number}): "{field.source_snippet.substring(0, 120)}..."
                        </p>
                      )}
                    </div>
                    {editingExtractedFieldId !== field.id && (
                      <button
                        type="button"
                        onClick={() => {
                          setEditingExtractedFieldId(field.id);
                          setExtractedDraftValue(getDisplayExtractedFieldValue(field) || "");
                        }}
                        className="ml-3 rounded border border-gray-300 px-2.5 py-1 text-xs text-gray-700 hover:bg-gray-50"
                      >
                        Edit
                      </button>
                    )}
                  </div>
                ))
              )}
            </div>
          )}

          {activeTab === "milestones" && (
            <div className="space-y-3">
              {(contract.milestones || []).length === 0 ? (
                <p className="text-gray-500 text-sm">No milestones extracted.</p>
              ) : (
                contract.milestones.map((milestone: any) => (
                  <div key={milestone.id} className="p-4 border rounded-lg">
                    <div className="flex justify-between">
                      <span className="font-medium">{milestone.title}</span>
                      <span className={`text-xs px-2 py-0.5 rounded-full ${statusColor(milestone.status)}`}>{milestone.status}</span>
                    </div>
                    <p className="text-sm text-gray-500 mt-1">{milestone.description}</p>
                    <div className="flex gap-4 mt-2 text-xs text-gray-400">
                      <span>Type: {milestone.milestone_type}</span>
                      {milestone.due_date && <span>Due: {formatDate(milestone.due_date)}</span>}
                      {milestone.amount && <span>Amount: {formatCurrency(milestone.amount, milestone.currency)}</span>}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {activeTab === "deliverables" && (
            <div className="space-y-3">
              {(contract.deliverables || []).length === 0 ? (
                <p className="text-gray-500 text-sm">No deliverables extracted.</p>
              ) : (
                contract.deliverables.map((deliverable: any) => (
                  <div key={deliverable.id} className="p-4 border rounded-lg">
                    <span className="font-medium">{deliverable.title}</span>
                    <p className="text-sm text-gray-500 mt-1">{deliverable.description}</p>
                    <div className="flex gap-4 mt-2 text-xs text-gray-400">
                      {deliverable.unit_type && <span>{deliverable.quantity} {deliverable.unit_type}</span>}
                      {deliverable.total_price && <span>Total: {formatCurrency(deliverable.total_price)}</span>}
                      {deliverable.due_date && <span>Due: {formatDate(deliverable.due_date)}</span>}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {activeTab === "obligations" && (
            <div className="space-y-3">
              {(contract.obligations || []).length === 0 ? (
                <p className="text-gray-500 text-sm">No obligations extracted.</p>
              ) : (
                contract.obligations.map((obligation: any) => (
                  <div key={obligation.id} className="p-4 border rounded-lg">
                    <span className="font-medium">{obligation.title}</span>
                    <p className="text-sm text-gray-500 mt-1">{obligation.description}</p>
                    <div className="flex gap-4 mt-2 text-xs text-gray-400">
                      {obligation.obligated_party && <span>Party: {obligation.obligated_party}</span>}
                      {obligation.obligation_type && <span>Type: {obligation.obligation_type}</span>}
                      {obligation.recurring && <span>Recurring: {obligation.frequency}</span>}
                      {obligation.due_date && <span>Due: {formatDate(obligation.due_date)}</span>}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
