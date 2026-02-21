"use client";

import { useState, useEffect } from "react";
import { useParams, useRouter } from "next/navigation";
import AppShell from "@/components/layout/AppShell";
import { getContract, getExtractedFields, updateContract, uploadDocuments } from "@/lib/api";
import { formatDate, formatCurrency, statusColor } from "@/lib/utils";
import toast from "react-hot-toast";
import { useDropzone } from "react-dropzone";

export default function ContractDetailPage() {
  const params = useParams();
  const contractId = params.id as string;
  const [contract, setContract] = useState<any>(null);
  const [fields, setFields] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState("overview");
  const [editing, setEditing] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const [c, f] = await Promise.all([
          getContract(contractId),
          getExtractedFields(contractId),
        ]);
        setContract(c);
        setFields(f);
      } catch (err: any) {
        toast.error(err.message);
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [contractId]);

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

  const onDrop = async (acceptedFiles: File[]) => {
    try {
      await uploadDocuments(acceptedFiles, contractId);
      toast.success("Documents uploaded");
      const c = await getContract(contractId);
      setContract(c);
    } catch (err: any) {
      toast.error(err.message);
    }
  };

  const { getRootProps, getInputProps } = useDropzone({
    onDrop,
    accept: { "application/pdf": [".pdf"] },
  });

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

  const tabs = [
    { id: "overview", label: "Overview" },
    { id: "documents", label: `Documents (${contract.documents?.length || 0})` },
    { id: "extraction", label: "Extracted Data" },
    { id: "milestones", label: "Milestones" },
    { id: "deliverables", label: "Deliverables" },
    { id: "obligations", label: "Obligations" },
  ];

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
          {value || "—"}
        </span>
      )}
    </div>
  );

  return (
    <AppShell>
      <div className="space-y-6">
        {/* Header */}
        <div className="flex items-start justify-between">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">{contract.title}</h1>
            <div className="flex items-center gap-3 mt-2">
              <span className={`px-2.5 py-0.5 rounded-full text-xs font-medium ${statusColor(contract.status)}`}>
                {contract.status}
              </span>
              {contract.contract_type && (
                <span className="text-sm text-gray-500">{contract.contract_type}</span>
              )}
              {contract.risk_score != null && (
                <span className={`text-sm ${contract.risk_score > 0.6 ? "text-red-600" : contract.risk_score > 0.3 ? "text-yellow-600" : "text-green-600"}`}>
                  Risk: {(contract.risk_score * 100).toFixed(0)}%
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Tabs */}
        <div className="border-b border-gray-200">
          <nav className="flex -mb-px space-x-8">
            {tabs.map((tab) => (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`py-4 px-1 border-b-2 font-medium text-sm ${
                  activeTab === tab.id
                    ? "border-primary-500 text-primary-600"
                    : "border-transparent text-gray-500 hover:text-gray-700"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </nav>
        </div>

        {/* Tab Content */}
        <div className="bg-white rounded-xl shadow-sm p-6">
          {activeTab === "overview" && (
            <div className="space-y-1">
              <EditableField label="Title" field="title" value={contract.title} />
              <EditableField label="Party A" field="party_a" value={contract.party_a} />
              <EditableField label="Party B" field="party_b" value={contract.party_b} />
              <EditableField label="Effective Date" field="effective_date" value={contract.effective_date} type="date" />
              <EditableField label="Expiration Date" field="expiration_date" value={contract.expiration_date} type="date" />
              <EditableField label="Total Value" field="total_value" value={contract.total_value} type="number" />
              <EditableField label="Currency" field="currency" value={contract.currency} />
              <EditableField label="Payment Terms" field="payment_terms" value={contract.payment_terms} />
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
                      {doc.document_type || "Unclassified"} &middot; {doc.page_count || "?"} pages &middot;{" "}
                      {(doc.file_size / 1024).toFixed(0)}KB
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
                fields.map((f: any) => (
                  <div key={f.id} className="flex items-start justify-between p-3 border rounded-lg">
                    <div className="flex-1">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-sm">{f.field_name}</span>
                        {f.confidence != null && (
                          <span className={`text-xs ${f.confidence > 0.8 ? "text-green-600" : f.confidence > 0.5 ? "text-yellow-600" : "text-red-600"}`}>
                            {(f.confidence * 100).toFixed(0)}%
                          </span>
                        )}
                        {f.human_verified && (
                          <span className="text-xs text-green-600 bg-green-50 px-1.5 py-0.5 rounded">Verified</span>
                        )}
                        {f.needs_review && !f.human_verified && (
                          <span className="text-xs text-yellow-600 bg-yellow-50 px-1.5 py-0.5 rounded">Needs Review</span>
                        )}
                      </div>
                      <p className="text-sm mt-1">{f.human_value || f.field_value || "—"}</p>
                      {f.source_snippet && (
                        <p className="text-xs text-gray-400 mt-1 italic">
                          Source (p.{f.page_number}): &ldquo;{f.source_snippet.substring(0, 100)}...&rdquo;
                        </p>
                      )}
                    </div>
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
                contract.milestones.map((m: any) => (
                  <div key={m.id} className="p-4 border rounded-lg">
                    <div className="flex justify-between">
                      <span className="font-medium">{m.title}</span>
                      <span className={`text-xs px-2 py-0.5 rounded-full ${statusColor(m.status)}`}>{m.status}</span>
                    </div>
                    <p className="text-sm text-gray-500 mt-1">{m.description}</p>
                    <div className="flex gap-4 mt-2 text-xs text-gray-400">
                      <span>Type: {m.milestone_type}</span>
                      {m.due_date && <span>Due: {formatDate(m.due_date)}</span>}
                      {m.amount && <span>Amount: {formatCurrency(m.amount, m.currency)}</span>}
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
                contract.deliverables.map((d: any) => (
                  <div key={d.id} className="p-4 border rounded-lg">
                    <span className="font-medium">{d.title}</span>
                    <p className="text-sm text-gray-500 mt-1">{d.description}</p>
                    <div className="flex gap-4 mt-2 text-xs text-gray-400">
                      {d.unit_type && <span>{d.quantity} {d.unit_type}</span>}
                      {d.total_price && <span>Total: {formatCurrency(d.total_price)}</span>}
                      {d.due_date && <span>Due: {formatDate(d.due_date)}</span>}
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
                contract.obligations.map((o: any) => (
                  <div key={o.id} className="p-4 border rounded-lg">
                    <span className="font-medium">{o.title}</span>
                    <p className="text-sm text-gray-500 mt-1">{o.description}</p>
                    <div className="flex gap-4 mt-2 text-xs text-gray-400">
                      {o.obligated_party && <span>Party: {o.obligated_party}</span>}
                      {o.obligation_type && <span>Type: {o.obligation_type}</span>}
                      {o.recurring && <span>Recurring: {o.frequency}</span>}
                      {o.due_date && <span>Due: {formatDate(o.due_date)}</span>}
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
