"use client";

import { useEffect, useMemo, useState } from "react";
import { CheckCircle2, Clock3, FileSignature, MessageSquare, XCircle } from "lucide-react";
import toast from "react-hot-toast";

import AppShell from "@/components/layout/AppShell";
import {
  addApprovalNote,
  ApprovalWorkflowTemplateRecord,
  ApprovalWorkflowRecord,
  decideApprovalStep,
  getApprovalAudit,
  getApprovalWorkflowTemplate,
  getApprovalWorkflow,
  getContracts,
  getWorkflowReviewers,
  listApprovalWorkflows,
  submitApprovalWorkflow,
  updateApprovalWorkflowTemplate,
  WorkflowReviewer,
} from "@/lib/api";
import { formatDate, sanitizeDisplayContractName } from "@/lib/utils";
import { useAuth } from "@/lib/auth";

type ContractOption = { id: string; title: string; status: string };

function statusPill(status: string) {
  if (status === "approved") return "bg-emerald-100 text-emerald-700";
  if (status === "rejected") return "bg-rose-100 text-rose-700";
  return "bg-amber-100 text-amber-700";
}

function templateToSequence(template: ApprovalWorkflowTemplateRecord | null): string[] {
  if (!template) return [];
  return (template.steps || []).map((step) => step.reviewer_id).filter(Boolean);
}

export default function WorkflowPage() {
  const { userId: currentUserId, role: currentRole } = useAuth();
  const [contracts, setContracts] = useState<ContractOption[]>([]);
  const [reviewers, setReviewers] = useState<WorkflowReviewer[]>([]);
  const [workflows, setWorkflows] = useState<ApprovalWorkflowRecord[]>([]);
  const [selectedWorkflow, setSelectedWorkflow] = useState<ApprovalWorkflowRecord | null>(null);
  const [selectedWorkflowId, setSelectedWorkflowId] = useState<string>("");
  const [auditTrail, setAuditTrail] = useState<any[]>([]);

  const [contractId, setContractId] = useState("");
  const [sequence, setSequence] = useState<string[]>([""]);
  const [finalApproverId, setFinalApproverId] = useState("");
  const [submissionNote, setSubmissionNote] = useState("");
  const [submissionCustomized, setSubmissionCustomized] = useState(false);
  const [decisionNote, setDecisionNote] = useState("");
  const [commentNote, setCommentNote] = useState("");

  const [defaultTemplate, setDefaultTemplate] = useState<ApprovalWorkflowTemplateRecord | null>(null);
  const [templateName, setTemplateName] = useState("Default approval template");
  const [templateSequence, setTemplateSequence] = useState<string[]>([""]);
  const [templateFinalApproverId, setTemplateFinalApproverId] = useState("");
  const [templateNotes, setTemplateNotes] = useState("");
  const [templateSaving, setTemplateSaving] = useState(false);

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [acting, setActing] = useState(false);

  useEffect(() => {
    async function load() {
      setLoading(true);
      try {
        const [contractPage, reviewerList, workflowList, template] = await Promise.all([
          getContracts({ page: 1, page_size: 100 }),
          getWorkflowReviewers(),
          listApprovalWorkflows(),
          getApprovalWorkflowTemplate(),
        ]);
        setContracts(
          (contractPage.items || []).map((c: any) => ({
            id: c.id,
            title: c.title,
            status: c.status,
          }))
        );
        setReviewers(reviewerList);
        setWorkflows(workflowList);
        setDefaultTemplate(template);
        if (template) {
          const seq = templateToSequence(template);
          setSequence(seq.length > 0 ? seq : [""]);
          setFinalApproverId(template.final_approver_id || "");
          setSubmissionNote(template.notes || "");
          setTemplateName(template.name || "Default approval template");
          setTemplateSequence(seq.length > 0 ? seq : [""]);
          setTemplateFinalApproverId(template.final_approver_id || "");
          setTemplateNotes(template.notes || "");
          setSubmissionCustomized(false);
        }
        if (workflowList.length > 0) {
          setSelectedWorkflowId(workflowList[0].id);
        }
      } catch (err: any) {
        toast.error(err?.message || "Failed to load workflow data");
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  useEffect(() => {
    async function loadDetail() {
      if (!selectedWorkflowId) {
        setSelectedWorkflow(null);
        setAuditTrail([]);
        return;
      }
      try {
        const [workflow, audit] = await Promise.all([
          getApprovalWorkflow(selectedWorkflowId),
          getApprovalAudit(selectedWorkflowId),
        ]);
        setSelectedWorkflow(workflow);
        setAuditTrail(audit);
      } catch (err: any) {
        toast.error(err?.message || "Failed to load workflow detail");
      }
    }
    loadDetail();
  }, [selectedWorkflowId]);

  const pendingStep = useMemo(() => {
    if (!selectedWorkflow) return null;
    return selectedWorkflow.steps.find((s) => s.status === "pending") || null;
  }, [selectedWorkflow]);

  const canActOnCurrentStep = useMemo(() => {
    if (!pendingStep || !currentUserId) return false;
    return pendingStep.reviewer_id === currentUserId || currentRole === "owner" || currentRole === "admin";
  }, [pendingStep, currentRole, currentUserId]);
  const canManageTemplate = currentRole === "owner" || currentRole === "admin";

  function updateSequence(index: number, value: string) {
    setSubmissionCustomized(true);
    setSequence((prev) => prev.map((item, idx) => (idx === index ? value : item)));
  }

  function addStep() {
    setSubmissionCustomized(true);
    setSequence((prev) => [...prev, ""]);
  }

  function removeStep(index: number) {
    setSubmissionCustomized(true);
    setSequence((prev) => prev.filter((_, idx) => idx !== index));
  }

  function updateTemplateSequence(index: number, value: string) {
    setTemplateSequence((prev) => prev.map((item, idx) => (idx === index ? value : item)));
  }

  function addTemplateStep() {
    setTemplateSequence((prev) => [...prev, ""]);
  }

  function removeTemplateStep(index: number) {
    setTemplateSequence((prev) => prev.filter((_, idx) => idx !== index));
  }

  function applyTemplateToSubmission(template: ApprovalWorkflowTemplateRecord | null) {
    if (!template) return;
    const seq = templateToSequence(template);
    setSequence(seq.length > 0 ? seq : [""]);
    setFinalApproverId(template.final_approver_id || "");
    setSubmissionNote(template.notes || "");
    setSubmissionCustomized(false);
  }

  async function refreshWorkflowList(selectId?: string) {
    const workflowList = await listApprovalWorkflows();
    setWorkflows(workflowList);
    if (selectId) {
      setSelectedWorkflowId(selectId);
      return;
    }
    if (workflowList.length > 0 && !workflowList.find((w) => w.id === selectedWorkflowId)) {
      setSelectedWorkflowId(workflowList[0].id);
    }
  }

  async function handleSaveDefaultTemplate() {
    const normalizedSequence = templateSequence.map((id) => id.trim()).filter(Boolean);
    if (normalizedSequence.length === 0 || !templateFinalApproverId) {
      toast.error("Template requires at least one reviewer and a final approver.");
      return;
    }
    if (normalizedSequence.includes(templateFinalApproverId)) {
      toast.error("Final approver cannot also appear in the review sequence.");
      return;
    }

    setTemplateSaving(true);
    try {
      const saved = await updateApprovalWorkflowTemplate({
        name: templateName.trim() || "Default approval template",
        steps: normalizedSequence.map((reviewer_id) => ({ reviewer_id })),
        final_approver_id: templateFinalApproverId,
        notes: templateNotes || undefined,
      });
      setDefaultTemplate(saved);
      setTemplateName(saved.name || "Default approval template");
      setTemplateSequence(templateToSequence(saved));
      setTemplateFinalApproverId(saved.final_approver_id || "");
      setTemplateNotes(saved.notes || "");
      applyTemplateToSubmission(saved);
      toast.success("Default template saved and applied to new submissions.");
    } catch (err: any) {
      toast.error(err?.message || "Failed to save default template");
    } finally {
      setTemplateSaving(false);
    }
  }

  async function handleSubmitWorkflow() {
    if (!contractId) {
      toast.error("Select a contract to submit.");
      return;
    }

    const normalizedSequence = sequence.map((id) => id.trim()).filter(Boolean);
    const hasCustomRouting = normalizedSequence.length > 0 || Boolean(finalApproverId);

    let payload: {
      steps?: { reviewer_id: string }[];
      final_approver_id?: string;
      notes?: string;
      use_default_template?: boolean;
    };

    if (hasCustomRouting) {
      if (normalizedSequence.length === 0 || !finalApproverId) {
        toast.error("Select at least one reviewer and a final approver.");
        return;
      }
      if (new Set(normalizedSequence).size !== normalizedSequence.length) {
        toast.error("Review sequence cannot contain duplicate reviewers.");
        return;
      }
      if (normalizedSequence.includes(finalApproverId)) {
        toast.error("Final approver cannot also appear in the review sequence.");
        return;
      }
      payload = {
        steps: normalizedSequence.map((reviewer_id) => ({ reviewer_id })),
        final_approver_id: finalApproverId,
        notes: submissionNote || undefined,
        use_default_template: false,
      };
    } else {
      payload = {
        notes: submissionNote || undefined,
        use_default_template: true,
      };
    }

    setSubmitting(true);
    try {
      const workflow = await submitApprovalWorkflow(contractId, payload);
      toast.success("Workflow started");
      if (defaultTemplate) {
        applyTemplateToSubmission(defaultTemplate);
      } else {
        setSequence([""]);
        setFinalApproverId("");
        setSubmissionNote("");
      }
      setContractId("");
      setSubmissionCustomized(false);
      await refreshWorkflowList(workflow.id);
    } catch (err: any) {
      toast.error(err?.message || "Workflow submission failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDecision(decision: "approved" | "rejected") {
    if (!selectedWorkflow || !pendingStep) return;
    setActing(true);
    try {
      const workflow = await decideApprovalStep(selectedWorkflow.id, pendingStep.id, decision, decisionNote || undefined);
      toast.success(`Step ${decision}`);
      setDecisionNote("");
      setSelectedWorkflow(workflow);
      await refreshWorkflowList(workflow.id);
      const audit = await getApprovalAudit(workflow.id);
      setAuditTrail(audit);
    } catch (err: any) {
      toast.error(err?.message || "Failed to record decision");
    } finally {
      setActing(false);
    }
  }

  async function handleAddNote() {
    if (!selectedWorkflow || !commentNote.trim()) return;
    setActing(true);
    try {
      await addApprovalNote(selectedWorkflow.id, commentNote.trim());
      setCommentNote("");
      const [workflow, audit] = await Promise.all([
        getApprovalWorkflow(selectedWorkflow.id),
        getApprovalAudit(selectedWorkflow.id),
      ]);
      setSelectedWorkflow(workflow);
      setAuditTrail(audit);
      toast.success("Note added");
    } catch (err: any) {
      toast.error(err?.message || "Failed to add note");
    } finally {
      setActing(false);
    }
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <header className="fade-up">
          <p className="text-xs uppercase tracking-[0.22em] text-slate-500">Contract Governance</p>
          <h1 className="font-display mt-1 text-2xl font-semibold text-slate-900 md:text-3xl">
            Approval Workflow
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Define who submits, who reviews in sequence, who final-approves, and keep a full audit trail with notes.
          </p>
        </header>

        {loading ? (
          <div className="flex justify-center py-16">
            <div className="h-8 w-8 animate-spin rounded-full border-b-2 border-[var(--brand-blue)]" />
          </div>
        ) : (
          <>
            <section className="grid gap-5 xl:grid-cols-2">
              <article className="fade-up rounded-[26px] border border-[var(--line-soft)] bg-white p-5 shadow-[0_14px_36px_rgba(15,23,42,0.06)]">
                <h2 className="font-display text-lg font-semibold text-slate-900">Start New Approval</h2>
                <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50 p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs uppercase tracking-[0.12em] text-slate-500">Default Routing</p>
                    {defaultTemplate ? (
                      <button
                        type="button"
                        onClick={() => applyTemplateToSubmission(defaultTemplate)}
                        className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs text-slate-700"
                      >
                        Use Template
                      </button>
                    ) : (
                      <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-700">
                        No template configured
                      </span>
                    )}
                  </div>
                  {defaultTemplate ? (
                    <div className="mt-2 space-y-1 text-xs text-slate-600">
                      <p className="font-medium text-slate-900">{defaultTemplate.name}</p>
                      <p>
                        Sequence:{" "}
                        {defaultTemplate.steps
                          .map((step) => step.reviewer_name || step.reviewer_email || step.reviewer_id)
                          .join(" -> ")}
                      </p>
                      <p>
                        Final approver:{" "}
                        {defaultTemplate.final_approver_name || defaultTemplate.final_approver_email || defaultTemplate.final_approver_id}
                      </p>
                      <p className="text-[11px] text-slate-500">
                        Routing mode: {submissionCustomized ? "Custom override for this submission" : "Default template"}
                      </p>
                    </div>
                  ) : (
                    <p className="mt-2 text-xs text-slate-600">
                      Save a default template below (admin/owner), or define custom routing for each submission.
                    </p>
                  )}
                </div>
                <div className="mt-4 space-y-3">
                  <div>
                    <label className="mb-1 block text-xs uppercase tracking-[0.12em] text-slate-500">Contract</label>
                    <select
                      value={contractId}
                      onChange={(e) => setContractId(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                    >
                      <option value="">Select contract</option>
                      {contracts.map((contract) => (
                        <option key={contract.id} value={contract.id}>
                          {sanitizeDisplayContractName(contract.title) || "Untitled Contract"} ({contract.status})
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs uppercase tracking-[0.12em] text-slate-500">Review Sequence</label>
                    <div className="space-y-2">
                      {sequence.map((reviewerId, index) => (
                        <div key={index} className="flex items-center gap-2">
                          <span className="w-6 text-xs text-slate-500">#{index + 1}</span>
                          <select
                            value={reviewerId}
                            onChange={(e) => updateSequence(index, e.target.value)}
                            className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-sm"
                          >
                            <option value="">Select reviewer</option>
                            {reviewers.map((user) => (
                              <option key={user.id} value={user.id}>
                                {user.full_name} ({user.role})
                              </option>
                            ))}
                          </select>
                          {sequence.length > 1 && (
                            <button
                              type="button"
                              onClick={() => removeStep(index)}
                              className="rounded-lg border border-slate-200 px-2 py-1 text-xs text-slate-600"
                            >
                              Remove
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                    <button
                      type="button"
                      onClick={addStep}
                      className="mt-2 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700"
                    >
                      Add Step
                    </button>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs uppercase tracking-[0.12em] text-slate-500">Final Approver</label>
                    <select
                      value={finalApproverId}
                      onChange={(e) => {
                        setSubmissionCustomized(true);
                        setFinalApproverId(e.target.value);
                      }}
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                    >
                      <option value="">Select final approver</option>
                      {reviewers.map((user) => (
                        <option key={user.id} value={user.id}>
                          {user.full_name} ({user.role})
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs uppercase tracking-[0.12em] text-slate-500">Submission Note</label>
                    <textarea
                      value={submissionNote}
                      onChange={(e) => {
                        setSubmissionCustomized(true);
                        setSubmissionNote(e.target.value);
                      }}
                      rows={3}
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                      placeholder="Context for reviewers"
                    />
                  </div>

                  <button
                    type="button"
                    onClick={handleSubmitWorkflow}
                    disabled={submitting}
                    className="inline-flex items-center gap-2 rounded-xl bg-[var(--brand-blue)] px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
                  >
                    <FileSignature className="h-4 w-4" />
                    {submitting ? "Submitting..." : "Submit for Approval"}
                  </button>
                </div>
              </article>

              <article className="fade-up rounded-[26px] border border-[var(--line-soft)] bg-white p-5 shadow-[0_14px_36px_rgba(15,23,42,0.06)]" style={{ animationDelay: "80ms" }}>
                <h2 className="font-display text-lg font-semibold text-slate-900">Workflow Queue</h2>
                <p className="mt-1 text-sm text-slate-500">{workflows.length} workflows</p>
                <div className="mt-4 max-h-[360px] space-y-2 overflow-auto pr-1">
                  {workflows.length === 0 && <p className="text-sm text-slate-500">No workflows yet.</p>}
                  {workflows.map((workflow) => (
                    <button
                      key={workflow.id}
                      type="button"
                      onClick={() => setSelectedWorkflowId(workflow.id)}
                      className={`w-full rounded-xl border px-3 py-2 text-left transition ${
                        selectedWorkflowId === workflow.id
                          ? "border-[var(--brand-blue)] bg-indigo-50/60"
                          : "border-slate-200 bg-white hover:bg-slate-50"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <p className="truncate text-sm font-medium text-slate-900">
                          {sanitizeDisplayContractName(workflow.contract_title) || workflow.contract_id}
                        </p>
                        <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${statusPill(workflow.status)}`}>
                          {workflow.status}
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-slate-500">Current step: {workflow.current_step_order}</p>
                    </button>
                  ))}
                </div>
              </article>
            </section>

            <section className="fade-up rounded-[26px] border border-[var(--line-soft)] bg-white p-5 shadow-[0_14px_36px_rgba(15,23,42,0.06)]" style={{ animationDelay: "120ms" }}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="font-display text-lg font-semibold text-slate-900">Default Approval Template</h2>
                  <p className="mt-1 text-sm text-slate-500">
                    This template is applied for new approvals by default, then can be custom-routed per contract.
                  </p>
                </div>
                {!canManageTemplate && (
                  <span className="rounded-full bg-slate-100 px-2 py-1 text-xs text-slate-600">
                    Owner/Admin can edit
                  </span>
                )}
              </div>

              <div className="mt-4 grid gap-3 xl:grid-cols-[1fr,1fr]">
                <div>
                  <label className="mb-1 block text-xs uppercase tracking-[0.12em] text-slate-500">Template Name</label>
                  <input
                    value={templateName}
                    onChange={(e) => setTemplateName(e.target.value)}
                    disabled={!canManageTemplate}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm disabled:opacity-60"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs uppercase tracking-[0.12em] text-slate-500">Final Approver</label>
                  <select
                    value={templateFinalApproverId}
                    onChange={(e) => setTemplateFinalApproverId(e.target.value)}
                    disabled={!canManageTemplate}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm disabled:opacity-60"
                  >
                    <option value="">Select final approver</option>
                    {reviewers.map((user) => (
                      <option key={user.id} value={user.id}>
                        {user.full_name} ({user.role})
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="mt-4">
                <label className="mb-1 block text-xs uppercase tracking-[0.12em] text-slate-500">Review Sequence</label>
                <div className="space-y-2">
                  {templateSequence.map((reviewerId, index) => (
                    <div key={index} className="flex items-center gap-2">
                      <span className="w-6 text-xs text-slate-500">#{index + 1}</span>
                      <select
                        value={reviewerId}
                        onChange={(e) => updateTemplateSequence(index, e.target.value)}
                        disabled={!canManageTemplate}
                        className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-sm disabled:opacity-60"
                      >
                        <option value="">Select reviewer</option>
                        {reviewers.map((user) => (
                          <option key={user.id} value={user.id}>
                            {user.full_name} ({user.role})
                          </option>
                        ))}
                      </select>
                      {templateSequence.length > 1 && (
                        <button
                          type="button"
                          onClick={() => removeTemplateStep(index)}
                          disabled={!canManageTemplate}
                          className="rounded-lg border border-slate-200 px-2 py-1 text-xs text-slate-600 disabled:opacity-60"
                        >
                          Remove
                        </button>
                      )}
                    </div>
                  ))}
                </div>
                <button
                  type="button"
                  onClick={addTemplateStep}
                  disabled={!canManageTemplate}
                  className="mt-2 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700 disabled:opacity-60"
                >
                  Add Template Step
                </button>
              </div>

              <div className="mt-4">
                <label className="mb-1 block text-xs uppercase tracking-[0.12em] text-slate-500">Template Notes</label>
                <textarea
                  value={templateNotes}
                  onChange={(e) => setTemplateNotes(e.target.value)}
                  disabled={!canManageTemplate}
                  rows={3}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm disabled:opacity-60"
                  placeholder="Optional default note included on workflow submissions."
                />
              </div>

              <div className="mt-4 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={!canManageTemplate || templateSaving}
                  onClick={handleSaveDefaultTemplate}
                  className="rounded-xl bg-[var(--brand-blue)] px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
                >
                  {templateSaving ? "Saving..." : "Save Default Template"}
                </button>
                {defaultTemplate && (
                  <button
                    type="button"
                    onClick={() => applyTemplateToSubmission(defaultTemplate)}
                    className="rounded-xl border border-slate-200 px-4 py-2 text-sm font-medium text-slate-700"
                  >
                    Apply Template to Submission Form
                  </button>
                )}
              </div>
            </section>

            {selectedWorkflow && (
              <section className="grid gap-5 xl:grid-cols-3">
                <article className="fade-up rounded-[26px] border border-[var(--line-soft)] bg-white p-5 shadow-[0_14px_36px_rgba(15,23,42,0.06)] xl:col-span-2">
                  <div className="flex items-center justify-between">
                    <h2 className="font-display text-lg font-semibold text-slate-900">Sequence & Decisions</h2>
                    <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${statusPill(selectedWorkflow.status)}`}>
                      {selectedWorkflow.status}
                    </span>
                  </div>
                  <div className="mt-4 space-y-2">
                    {selectedWorkflow.steps.map((step) => (
                      <div key={step.id} className="rounded-xl border border-slate-100 bg-slate-50/70 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-sm font-medium text-slate-900">
                            Step {step.step_order} - {step.step_type === "final_approval" ? "Final Approval" : "Review"}
                          </p>
                          <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${statusPill(step.status)}`}>
                            {step.status}
                          </span>
                        </div>
                        <p className="mt-1 text-xs text-slate-600">
                          Assigned to: {step.reviewer_name || step.reviewer_email || step.reviewer_id}
                        </p>
                        {step.decision_note && <p className="mt-1 text-xs text-slate-500">Note: {step.decision_note}</p>}
                        {step.decided_at && (
                          <p className="mt-1 text-xs text-slate-400">
                            Decided {formatDate(step.decided_at)} by {step.decided_by_name || step.decided_by}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>

                  {pendingStep && selectedWorkflow.status === "in_review" && (
                    <div className="mt-5 rounded-2xl border border-slate-200 bg-slate-50 p-4">
                      <p className="text-sm font-medium text-slate-900">
                        Current step owner: {pendingStep.reviewer_name || pendingStep.reviewer_email || pendingStep.reviewer_id}
                      </p>
                      <textarea
                        value={decisionNote}
                        onChange={(e) => setDecisionNote(e.target.value)}
                        rows={2}
                        placeholder="Decision note"
                        className="mt-2 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                      />
                      <div className="mt-3 flex gap-2">
                        <button
                          type="button"
                          disabled={!canActOnCurrentStep || acting}
                          onClick={() => handleDecision("approved")}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Approve Step
                        </button>
                        <button
                          type="button"
                          disabled={!canActOnCurrentStep || acting}
                          onClick={() => handleDecision("rejected")}
                          className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Reject Workflow
                        </button>
                      </div>
                      {!canActOnCurrentStep && (
                        <p className="mt-2 text-xs text-slate-500">
                          You can add notes, but only the assigned reviewer (or owner/admin) can decide this step.
                        </p>
                      )}
                    </div>
                  )}
                </article>

                <article className="fade-up space-y-5 rounded-[26px] border border-[var(--line-soft)] bg-white p-5 shadow-[0_14px_36px_rgba(15,23,42,0.06)]">
                  <div>
                    <h2 className="font-display text-lg font-semibold text-slate-900">Notes</h2>
                    <div className="mt-3 max-h-48 space-y-2 overflow-auto pr-1">
                      {selectedWorkflow.comments.length === 0 && <p className="text-xs text-slate-500">No notes yet.</p>}
                      {selectedWorkflow.comments.map((comment) => (
                        <div key={comment.id} className="rounded-lg border border-slate-100 bg-slate-50 p-2">
                          <p className="text-xs text-slate-800">{comment.note}</p>
                          <p className="mt-1 text-[11px] text-slate-500">
                            {comment.author_name || comment.author_email || comment.author_id} - {formatDate(comment.created_at)}
                          </p>
                        </div>
                      ))}
                    </div>
                    <div className="mt-2">
                      <textarea
                        value={commentNote}
                        onChange={(e) => setCommentNote(e.target.value)}
                        rows={2}
                        className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                        placeholder="Add note for audit trail"
                      />
                      <button
                        type="button"
                        onClick={handleAddNote}
                        disabled={acting || !commentNote.trim()}
                        className="mt-2 inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 disabled:opacity-50"
                      >
                        <MessageSquare className="h-3.5 w-3.5" />
                        Add Note
                      </button>
                    </div>
                  </div>

                  <div>
                    <h3 className="font-display text-base font-semibold text-slate-900">Audit Log</h3>
                    <div className="mt-2 max-h-52 space-y-2 overflow-auto pr-1">
                      {auditTrail.length === 0 && <p className="text-xs text-slate-500">No audit events yet.</p>}
                      {auditTrail.map((item) => (
                        <div key={item.id} className="rounded-lg border border-slate-100 bg-slate-50 p-2">
                          <div className="flex items-center justify-between gap-2">
                            <p className="text-xs font-medium text-slate-800">{item.action}</p>
                            <Clock3 className="h-3.5 w-3.5 text-slate-400" />
                          </div>
                          <p className="mt-1 text-[11px] text-slate-500">{formatDate(item.timestamp)}</p>
                        </div>
                      ))}
                    </div>
                  </div>
                </article>
              </section>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
