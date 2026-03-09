"use client";

import { useEffect, useMemo, useState } from "react";
import { Database, Plus, Shield, Trash2, UserCog, Users } from "lucide-react";
import toast from "react-hot-toast";

import AppShell from "@/components/layout/AppShell";
import {
  createSettingsUser,
  ContractAccessContractRecord,
  ContractAccessUserRecord,
  ExtractionProfile,
  ExtractionProfileField,
  getExtractionProfile,
  getSettingsContractAccess,
  getSettingsUsers,
  updateExtractionProfile,
  updateSettingsContractAccess,
  updateSettingsUser,
  UserSettingsRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, sanitizeDisplayContractName } from "@/lib/utils";

const ROLE_OPTIONS: Array<UserSettingsRecord["role"]> = ["admin", "editor", "approver", "viewer"];
const CONTRACT_ROLE_OPTIONS: Array<"admin" | "editor" | "approver" | "viewer"> = ["admin", "editor", "approver", "viewer"];
const STANDARD_FIELD_KEYS = new Set([
  "customer_name",
  "contract_name",
  "effective_date",
  "expiration_date",
  "total_value",
  "payment_terms",
  "liquidated_damages",
  "key_terms",
]);
const FIELD_TYPE_OPTIONS: Array<ExtractionProfileField["type"]> = ["string", "long_text", "number", "date", "boolean"];

function roleLabel(role: string) {
  if (!role) return "viewer";
  return role.charAt(0).toUpperCase() + role.slice(1);
}

export default function SettingsPage() {
  const { role: currentRole, userId: currentUserId } = useAuth();
  const [users, setUsers] = useState<UserSettingsRecord[]>([]);
  const [usersLoading, setUsersLoading] = useState(true);
  const [permissionError, setPermissionError] = useState<string | null>(null);
  const [savingUserId, setSavingUserId] = useState<string | null>(null);
  const [creatingUser, setCreatingUser] = useState(false);
  const [newUserEmail, setNewUserEmail] = useState("");
  const [newUserFullName, setNewUserFullName] = useState("");
  const [newUserRole, setNewUserRole] = useState<"admin" | "editor" | "approver" | "viewer">("viewer");
  const [newUserPassword, setNewUserPassword] = useState("");

  const [profile, setProfile] = useState<ExtractionProfile | null>(null);
  const [profileLoading, setProfileLoading] = useState(true);
  const [profileSaving, setProfileSaving] = useState(false);
  const [accessLoading, setAccessLoading] = useState(true);
  const [accessUsers, setAccessUsers] = useState<ContractAccessUserRecord[]>([]);
  const [accessContracts, setAccessContracts] = useState<ContractAccessContractRecord[]>([]);
  const [accessDraftByContract, setAccessDraftByContract] = useState<
    Record<string, Array<{ user_id: string; contract_role: "admin" | "editor" | "approver" | "viewer" }>>
  >({});
  const [savingAccessContractId, setSavingAccessContractId] = useState<string | null>(null);

  const canManage = currentRole === "owner" || currentRole === "admin";

  useEffect(() => {
    async function loadUsers() {
      setUsersLoading(true);
      setPermissionError(null);
      try {
        const data = await getSettingsUsers();
        setUsers(data);
      } catch (err: any) {
        if (err?.status === 403) {
          setPermissionError("Only owners/admins can manage users.");
        } else {
          toast.error(err?.message || "Failed to load users");
        }
      } finally {
        setUsersLoading(false);
      }
    }

    async function loadProfile() {
      setProfileLoading(true);
      try {
        const data = await getExtractionProfile();
        setProfile(data);
      } catch (err: any) {
        toast.error(err?.message || "Failed to load extraction profile");
      } finally {
        setProfileLoading(false);
      }
    }

    async function loadContractAccess() {
      setAccessLoading(true);
      try {
        const data = await getSettingsContractAccess();
        setAccessUsers(data.users);
        setAccessContracts(data.contracts);
        const nextDraft: Record<string, Array<{ user_id: string; contract_role: "admin" | "editor" | "approver" | "viewer" }>> = {};
        for (const contract of data.contracts) {
          const assignedUsers = (contract.assigned_users || []).filter((assignment) => assignment.user_id);
          nextDraft[contract.id] =
            assignedUsers.length > 0
              ? assignedUsers.map((assignment) => ({
                  user_id: assignment.user_id,
                  contract_role: assignment.contract_role || "viewer",
                }))
              : [];
        }
        setAccessDraftByContract(nextDraft);
      } catch (err: any) {
        if (err?.status !== 403) {
          toast.error(err?.message || "Failed to load contract access assignments");
        }
      } finally {
        setAccessLoading(false);
      }
    }

    loadUsers();
    loadProfile();
    loadContractAccess();
  }, []);

  const totals = useMemo(() => {
    return {
      total: users.length,
      active: users.filter((u) => u.is_active).length,
      admins: users.filter((u) => u.role === "owner" || u.role === "admin").length,
    };
  }, [users]);

  const standardFields = useMemo(() => {
    return (profile?.fields || []).filter((field) => STANDARD_FIELD_KEYS.has(field.key));
  }, [profile]);

  const customFields = useMemo(() => {
    return (profile?.fields || []).filter((field) => !STANDARD_FIELD_KEYS.has(field.key));
  }, [profile]);

  async function patchUser(userId: string, payload: Partial<Pick<UserSettingsRecord, "role" | "is_active">>) {
    setSavingUserId(userId);
    try {
      const updated = await updateSettingsUser(userId, payload);
      setUsers((prev) => prev.map((u) => (u.id === userId ? updated : u)));
      toast.success("User updated");
    } catch (err: any) {
      toast.error(err?.message || "Update failed");
    } finally {
      setSavingUserId(null);
    }
  }

  async function handleCreateUser() {
    if (!canManage) return;
    if (!newUserEmail.trim() || !newUserFullName.trim()) {
      toast.error("Email and full name are required.");
      return;
    }

    setCreatingUser(true);
    try {
      const created = await createSettingsUser({
        email: newUserEmail.trim(),
        full_name: newUserFullName.trim(),
        role: newUserRole,
        password: newUserPassword.trim() || undefined,
      });
      setUsers((prev) => {
        const next = [created, ...prev];
        return next.sort((a, b) => (a.created_at || "").localeCompare(b.created_at || ""));
      });
      setAccessUsers((prev) => {
        if (prev.some((u) => u.id === created.id)) return prev;
        return [...prev, created];
      });
      setNewUserEmail("");
      setNewUserFullName("");
      setNewUserRole("viewer");
      setNewUserPassword("");
      toast.success("User created");
    } catch (err: any) {
      toast.error(err?.message || "Failed to create user");
    } finally {
      setCreatingUser(false);
    }
  }

  function upsertField(fieldKey: string, patch: Partial<ExtractionProfileField>) {
    setProfile((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        fields: prev.fields.map((field) => (field.key === fieldKey ? { ...field, ...patch } : field)),
      };
    });
  }

  function addCustomField() {
    setProfile((prev) => {
      if (!prev) return prev;
      const baseKey = "custom_field";
      let next = 1;
      let key = `${baseKey}_${next}`;
      const existing = new Set(prev.fields.map((field) => field.key));
      while (existing.has(key)) {
        next += 1;
        key = `${baseKey}_${next}`;
      }
      return {
        ...prev,
        fields: [
          ...prev.fields,
          {
            key,
            label: `Custom Field ${next}`,
            type: "string",
            enabled: true,
            description: "",
            source: "custom",
          },
        ],
      };
    });
  }

  function removeCustomField(fieldKey: string) {
    setProfile((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        fields: prev.fields.filter((field) => field.key !== fieldKey),
      };
    });
  }

  async function saveProfile() {
    if (!profile) return;
    setProfileSaving(true);
    try {
      const saved = await updateExtractionProfile(profile);
      setProfile(saved);
      toast.success("Extraction profile saved");
    } catch (err: any) {
      toast.error(err?.message || "Failed to save extraction profile");
    } finally {
      setProfileSaving(false);
    }
  }

  function setContractAccessDraft(
    contractId: string,
    assignments: Array<{ user_id: string; contract_role: "admin" | "editor" | "approver" | "viewer" }>
  ) {
    setAccessDraftByContract((prev) => ({
      ...prev,
      [contractId]: assignments,
    }));
  }

  function addContractAssignment(contractId: string) {
    const current = accessDraftByContract[contractId] || [];
    if (current.length >= accessUsers.length) return;
    const selectedIds = new Set(current.map((item) => item.user_id));
    const nextUser = accessUsers.find((user) => !selectedIds.has(user.id));
    if (!nextUser) return;

    setContractAccessDraft(contractId, [...current, { user_id: nextUser.id, contract_role: "viewer" }]);
  }

  function updateContractAssignment(
    contractId: string,
    index: number,
    patch: Partial<{ user_id: string; contract_role: "admin" | "editor" | "approver" | "viewer" }>
  ) {
    const current = accessDraftByContract[contractId] || [];
    const next = current.map((assignment, i) => (i === index ? { ...assignment, ...patch } : assignment));
    setContractAccessDraft(contractId, next);
  }

  function removeContractAssignment(contractId: string, index: number) {
    const current = accessDraftByContract[contractId] || [];
    setContractAccessDraft(
      contractId,
      current.filter((_, i) => i !== index)
    );
  }

  async function saveContractAccess(contractId: string) {
    if (!canManage) return;
    const assignments = (accessDraftByContract[contractId] || [])
      .filter((assignment) => assignment.user_id)
      .map((assignment) => ({
        user_id: assignment.user_id,
        contract_role: assignment.contract_role || "viewer",
      }));
    const dedupeCheck = new Set(assignments.map((assignment) => assignment.user_id));
    if (dedupeCheck.size !== assignments.length) {
      toast.error("A user can only have one contract-level role per contract.");
      return;
    }

    setSavingAccessContractId(contractId);
    try {
      const updated = await updateSettingsContractAccess(contractId, assignments);
      setAccessContracts((prev) =>
        prev.map((contract) =>
          contract.id === contractId
            ? {
                ...contract,
                assigned_users: updated.assigned_users,
                assigned_user_ids: updated.assigned_user_ids,
                restricted: updated.restricted,
              }
            : contract
        )
      );
      setContractAccessDraft(contractId, updated.assigned_users);
      toast.success("Contract visibility updated");
    } catch (err: any) {
      toast.error(err?.message || "Failed to update contract visibility");
    } finally {
      setSavingAccessContractId(null);
    }
  }

  return (
    <AppShell>
      <div className="space-y-5">
        <header className="fade-up flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <div>
            <p className="text-xs uppercase tracking-[0.24em] text-slate-500">Workspace Admin</p>
            <h1 className="font-display mt-1 text-2xl font-semibold text-slate-900 md:text-3xl">Settings & User Access</h1>
            <p className="mt-1 text-sm text-slate-500">
              Manage users and configure what data points are extracted from contracts.
            </p>
          </div>
          <div className="rounded-2xl border border-[var(--line-soft)] bg-white px-4 py-3 text-sm text-slate-600">
            Current role: <span className="font-semibold text-slate-900">{currentRole || "unknown"}</span>
          </div>
        </header>

        <section className="grid gap-4 sm:grid-cols-3">
          <div className="fade-up rounded-2xl border border-[var(--line-soft)] bg-white p-4" style={{ animationDelay: "40ms" }}>
            <p className="text-xs uppercase tracking-[0.16em] text-slate-500">Total Users</p>
            <p className="mt-2 text-3xl font-semibold text-slate-900">{totals.total}</p>
          </div>
          <div className="fade-up rounded-2xl border border-[var(--line-soft)] bg-white p-4" style={{ animationDelay: "80ms" }}>
            <p className="text-xs uppercase tracking-[0.16em] text-slate-500">Active</p>
            <p className="mt-2 text-3xl font-semibold text-emerald-700">{totals.active}</p>
          </div>
          <div className="fade-up rounded-2xl border border-[var(--line-soft)] bg-white p-4" style={{ animationDelay: "120ms" }}>
            <p className="text-xs uppercase tracking-[0.16em] text-slate-500">Owners/Admins</p>
            <p className="mt-2 text-3xl font-semibold text-indigo-700">{totals.admins}</p>
          </div>
        </section>

        <section className="fade-up rounded-[26px] border border-[var(--line-soft)] bg-white p-5 shadow-[0_14px_36px_rgba(15,23,42,0.06)]" style={{ animationDelay: "150ms" }}>
          <div className="mb-4 flex items-center gap-2">
            <UserCog className="h-5 w-5 text-slate-700" />
            <h2 className="font-display text-lg font-semibold text-slate-900">User Management</h2>
          </div>

          <div className="mb-5 rounded-xl border border-slate-200 p-3">
            <p className="mb-2 text-xs uppercase tracking-[0.12em] text-slate-500">Add User</p>
            <div className="grid gap-2 md:grid-cols-4">
              <input
                type="email"
                value={newUserEmail}
                onChange={(e) => setNewUserEmail(e.target.value)}
                disabled={!canManage || creatingUser}
                placeholder="email@company.com"
                className="rounded-lg border border-slate-200 px-2 py-2 text-sm disabled:opacity-60"
              />
              <input
                type="text"
                value={newUserFullName}
                onChange={(e) => setNewUserFullName(e.target.value)}
                disabled={!canManage || creatingUser}
                placeholder="Full name"
                className="rounded-lg border border-slate-200 px-2 py-2 text-sm disabled:opacity-60"
              />
              <select
                value={newUserRole}
                onChange={(e) => setNewUserRole(e.target.value as "admin" | "editor" | "approver" | "viewer")}
                disabled={!canManage || creatingUser}
                className="rounded-lg border border-slate-200 px-2 py-2 text-sm disabled:opacity-60"
              >
                {ROLE_OPTIONS.map((role) => (
                  <option key={role} value={role}>
                    {roleLabel(role)}
                  </option>
                ))}
              </select>
              <input
                type="password"
                value={newUserPassword}
                onChange={(e) => setNewUserPassword(e.target.value)}
                disabled={!canManage || creatingUser}
                placeholder="Password (optional)"
                className="rounded-lg border border-slate-200 px-2 py-2 text-sm disabled:opacity-60"
              />
            </div>
            <div className="mt-2 flex items-center justify-between gap-2">
              <p className="text-xs text-slate-500">
                Default role applies tenant-wide. Contract-level role overrides are managed below.
              </p>
              <button
                type="button"
                onClick={handleCreateUser}
                disabled={!canManage || creatingUser}
                className="rounded-lg bg-[var(--brand-blue)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-60"
              >
                {creatingUser ? "Adding..." : "Add User"}
              </button>
            </div>
          </div>

          {usersLoading && (
            <div className="flex justify-center py-12">
              <div className="h-8 w-8 animate-spin rounded-full border-b-2 border-[var(--brand-blue)]" />
            </div>
          )}

          {!usersLoading && permissionError && (
            <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
              {permissionError}
            </div>
          )}

          {!usersLoading && !permissionError && users.length === 0 && (
            <p className="py-8 text-center text-sm text-slate-500">No users found for this tenant.</p>
          )}

          {!usersLoading && !permissionError && users.length > 0 && (
            <div className="overflow-x-auto">
              <table className="min-w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-100 text-left text-xs uppercase tracking-[0.12em] text-slate-500">
                    <th className="px-2 py-3">User</th>
                    <th className="px-2 py-3">Role</th>
                    <th className="px-2 py-3">Status</th>
                    <th className="px-2 py-3">Last Login</th>
                    <th className="px-2 py-3">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((user) => {
                    const isSelf = user.id === currentUserId;
                    return (
                      <tr key={user.id} className="border-b border-slate-50 align-middle">
                        <td className="px-2 py-3">
                          <div className="flex items-center gap-2">
                            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-slate-100">
                              <Users className="h-4 w-4 text-slate-600" />
                            </span>
                            <div>
                              <p className="font-medium text-slate-900">{user.full_name}</p>
                              <p className="text-xs text-slate-500">{user.email}</p>
                            </div>
                          </div>
                        </td>
                        <td className="px-2 py-3">
                          {user.role === "owner" ? (
                            <span className="rounded-full bg-slate-100 px-2 py-1 text-xs font-medium text-slate-700">Owner</span>
                          ) : (
                            <select
                              value={user.role}
                              disabled={!canManage || savingUserId === user.id}
                              onChange={(e) => patchUser(user.id, { role: e.target.value as UserSettingsRecord["role"] })}
                              className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs text-slate-700 disabled:opacity-60"
                            >
                              {ROLE_OPTIONS.map((r) => (
                                <option key={r} value={r}>
                                  {roleLabel(r)}
                                </option>
                              ))}
                            </select>
                          )}
                        </td>
                        <td className="px-2 py-3">
                          <span
                            className={`rounded-full px-2 py-1 text-xs font-medium ${
                              user.is_active ? "bg-emerald-100 text-emerald-700" : "bg-slate-100 text-slate-500"
                            }`}
                          >
                            {user.is_active ? "active" : "inactive"}
                          </span>
                        </td>
                        <td className="px-2 py-3 text-xs text-slate-600">
                          {user.last_login ? formatDate(user.last_login) : "Never"}
                        </td>
                        <td className="px-2 py-3">
                          <button
                            type="button"
                            disabled={!canManage || isSelf || savingUserId === user.id}
                            onClick={() => patchUser(user.id, { is_active: !user.is_active })}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-xs text-slate-700 disabled:opacity-50"
                          >
                            <Shield className="h-3.5 w-3.5" />
                            {user.is_active ? "Deactivate" : "Activate"}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="fade-up rounded-[26px] border border-[var(--line-soft)] bg-white p-5 shadow-[0_14px_36px_rgba(15,23,42,0.06)]" style={{ animationDelay: "165ms" }}>
          <div className="mb-4 flex items-center gap-2">
            <Shield className="h-5 w-5 text-slate-700" />
            <h2 className="font-display text-lg font-semibold text-slate-900">Contract Visibility Assignment</h2>
          </div>
          <p className="mb-4 text-sm text-slate-500">
            Assign each contract to specific users. If no users are assigned, the contract stays visible to everyone in the tenant.
          </p>

          {accessLoading && (
            <div className="flex justify-center py-10">
              <div className="h-8 w-8 animate-spin rounded-full border-b-2 border-[var(--brand-blue)]" />
            </div>
          )}

          {!accessLoading && accessContracts.length === 0 && (
            <p className="rounded-xl border border-dashed border-slate-200 p-4 text-xs text-slate-500">
              No contracts available yet.
            </p>
          )}

          {!accessLoading && accessContracts.length > 0 && (
            <div className="space-y-3">
              {accessContracts.map((contract) => {
                const draftAssignments = accessDraftByContract[contract.id] || [];
                return (
                  <div key={contract.id} className="rounded-xl border border-slate-200 p-3">
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="text-sm font-medium text-slate-900">
                          {sanitizeDisplayContractName(contract.title) || "Untitled Contract"}
                        </p>
                        <p className="text-xs text-slate-500">
                          Status: {contract.status}
                          {contract.contract_type ? ` | Type: ${contract.contract_type}` : ""}
                          {contract.restricted ? " | Restricted" : " | Tenant-wide visibility"}
                        </p>
                      </div>
                      <button
                        type="button"
                        disabled={!canManage || savingAccessContractId === contract.id}
                        onClick={() => saveContractAccess(contract.id)}
                        className="rounded-lg bg-[var(--brand-blue)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
                      >
                        {savingAccessContractId === contract.id ? "Saving..." : "Save Access"}
                      </button>
                    </div>

                    {draftAssignments.length === 0 ? (
                      <p className="rounded-lg border border-dashed border-slate-200 px-3 py-2 text-xs text-slate-500">
                        No contract-level overrides. Users keep their default profile role for this contract.
                      </p>
                    ) : (
                      <div className="space-y-2">
                        {draftAssignments.map((assignment, index) => (
                          <div key={`${contract.id}-${index}`} className="grid gap-2 md:grid-cols-[1fr,180px,auto]">
                            <select
                              disabled={!canManage}
                              value={assignment.user_id}
                              onChange={(e) => updateContractAssignment(contract.id, index, { user_id: e.target.value })}
                              className="rounded-lg border border-slate-200 px-2 py-2 text-sm"
                            >
                              {accessUsers.map((user) => (
                                <option key={user.id} value={user.id}>
                                  {user.full_name} ({user.email}) - default {roleLabel(user.role)}
                                </option>
                              ))}
                            </select>
                            <select
                              disabled={!canManage}
                              value={assignment.contract_role}
                              onChange={(e) =>
                                updateContractAssignment(contract.id, index, {
                                  contract_role: e.target.value as "admin" | "editor" | "approver" | "viewer",
                                })
                              }
                              className="rounded-lg border border-slate-200 px-2 py-2 text-sm"
                            >
                              {CONTRACT_ROLE_OPTIONS.map((role) => (
                                <option key={role} value={role}>
                                  {roleLabel(role)}
                                </option>
                              ))}
                            </select>
                            <button
                              type="button"
                              onClick={() => removeContractAssignment(contract.id, index)}
                              disabled={!canManage}
                              className="rounded-lg border border-slate-200 px-2 py-2 text-xs text-slate-700 disabled:opacity-50"
                            >
                              Remove
                            </button>
                          </div>
                        ))}
                      </div>
                    )}

                    <button
                      type="button"
                      onClick={() => addContractAssignment(contract.id)}
                      disabled={!canManage || accessUsers.length === 0}
                      className="mt-2 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700 disabled:opacity-50"
                    >
                      Add Contract Role Override
                    </button>
                    <p className="mt-1 text-[11px] text-slate-500">
                      Contract-level role overrides apply only to selected users on this contract. If no overrides are set, access remains tenant-wide and users keep their default role.
                    </p>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <section className="fade-up rounded-[26px] border border-[var(--line-soft)] bg-white p-5 shadow-[0_14px_36px_rgba(15,23,42,0.06)]" style={{ animationDelay: "180ms" }}>
          <div className="mb-4 flex items-center gap-2">
            <Database className="h-5 w-5 text-slate-700" />
            <h2 className="font-display text-lg font-semibold text-slate-900">Extraction Data Capture Template</h2>
          </div>
          <p className="mb-4 text-sm text-slate-500">
            Configure which fields the extractor should always search for and auto-populate on each contract capture form.
          </p>

          {profileLoading && (
            <div className="flex justify-center py-10">
              <div className="h-8 w-8 animate-spin rounded-full border-b-2 border-[var(--brand-blue)]" />
            </div>
          )}

          {!profileLoading && profile && (
            <div className="space-y-5">
              <div>
                <p className="mb-2 text-xs uppercase tracking-[0.12em] text-slate-500">Core Fields</p>
                <div className="grid gap-2 md:grid-cols-2">
                  {standardFields.map((field) => (
                    <label key={field.key} className="flex items-start gap-3 rounded-xl border border-slate-200 p-3 text-sm">
                      <input
                        type="checkbox"
                        checked={field.enabled}
                        disabled={!canManage}
                        onChange={(e) => upsertField(field.key, { enabled: e.target.checked })}
                        className="mt-1 h-4 w-4 rounded border-slate-300"
                      />
                      <span>
                        <span className="font-medium text-slate-900">{field.label}</span>
                        <span className="block text-xs text-slate-500">{field.description}</span>
                      </span>
                    </label>
                  ))}
                </div>
              </div>

              <div>
                <div className="mb-2 flex items-center justify-between">
                  <p className="text-xs uppercase tracking-[0.12em] text-slate-500">Custom Fields</p>
                  <button
                    type="button"
                    onClick={addCustomField}
                    disabled={!canManage}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700 disabled:opacity-50"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Add Field
                  </button>
                </div>

                {customFields.length === 0 && (
                  <p className="rounded-xl border border-dashed border-slate-200 p-4 text-xs text-slate-500">
                    No custom fields configured.
                  </p>
                )}

                <div className="space-y-2">
                  {customFields.map((field) => (
                    <div key={field.key} className="grid gap-2 rounded-xl border border-slate-200 p-3 md:grid-cols-[1fr,1fr,140px,auto]">
                      <input
                        value={field.label}
                        disabled={!canManage}
                        onChange={(e) => upsertField(field.key, { label: e.target.value })}
                        className="rounded-lg border border-slate-200 px-2 py-1.5 text-sm"
                        placeholder="Field label"
                      />
                      <input
                        value={field.key}
                        disabled={!canManage}
                        onChange={(e) => upsertField(field.key, { key: e.target.value.trim().toLowerCase().replace(/[^a-z0-9_]/g, "_") })}
                        className="rounded-lg border border-slate-200 px-2 py-1.5 text-sm"
                        placeholder="field_key"
                      />
                      <select
                        value={field.type}
                        disabled={!canManage}
                        onChange={(e) => upsertField(field.key, { type: e.target.value as ExtractionProfileField["type"] })}
                        className="rounded-lg border border-slate-200 px-2 py-1.5 text-sm"
                      >
                        {FIELD_TYPE_OPTIONS.map((type) => (
                          <option key={type} value={type}>
                            {type}
                          </option>
                        ))}
                      </select>
                      <div className="flex items-center justify-end gap-2">
                        <label className="flex items-center gap-1 text-xs text-slate-600">
                          <input
                            type="checkbox"
                            checked={field.enabled}
                            disabled={!canManage}
                            onChange={(e) => upsertField(field.key, { enabled: e.target.checked })}
                            className="h-4 w-4 rounded border-slate-300"
                          />
                          Enabled
                        </label>
                        <button
                          type="button"
                          onClick={() => removeCustomField(field.key)}
                          disabled={!canManage}
                          className="rounded-lg border border-rose-200 px-2 py-1 text-xs text-rose-600 disabled:opacity-50"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <textarea
                        value={field.description || ""}
                        disabled={!canManage}
                        onChange={(e) => upsertField(field.key, { description: e.target.value })}
                        className="md:col-span-4 rounded-lg border border-slate-200 px-2 py-1.5 text-sm"
                        rows={2}
                        placeholder="What should this field capture?"
                      />
                    </div>
                  ))}
                </div>
              </div>

              <div className="grid gap-2 md:grid-cols-2">
                <label className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={profile.tables.billing_milestones}
                    disabled={!canManage}
                    onChange={(e) => setProfile({ ...profile, tables: { ...profile.tables, billing_milestones: e.target.checked } })}
                    className="h-4 w-4 rounded border-slate-300"
                  />
                  Capture Billing Milestones Table
                </label>
                <label className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={profile.tables.revenue_milestones}
                    disabled={!canManage}
                    onChange={(e) => setProfile({ ...profile, tables: { ...profile.tables, revenue_milestones: e.target.checked } })}
                    className="h-4 w-4 rounded border-slate-300"
                  />
                  Capture Revenue Milestones Table
                </label>
                <label className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={profile.tables.deliverables}
                    disabled={!canManage}
                    onChange={(e) => setProfile({ ...profile, tables: { ...profile.tables, deliverables: e.target.checked } })}
                    className="h-4 w-4 rounded border-slate-300"
                  />
                  Capture Key Deliverables List
                </label>
                <label className="flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={profile.tables.obligations}
                    disabled={!canManage}
                    onChange={(e) => setProfile({ ...profile, tables: { ...profile.tables, obligations: e.target.checked } })}
                    className="h-4 w-4 rounded border-slate-300"
                  />
                  Capture Obligations List
                </label>
              </div>

              <div>
                <label className="mb-1 block text-xs uppercase tracking-[0.12em] text-slate-500">Extraction Notes</label>
                <textarea
                  rows={3}
                  value={profile.capture_notes || ""}
                  disabled={!canManage}
                  onChange={(e) => setProfile({ ...profile, capture_notes: e.target.value })}
                  placeholder="Optional: add extraction instructions specific to your legal/finance team."
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                />
              </div>

              {!canManage && (
                <p className="text-xs text-amber-700">Only owners/admins can edit extraction template settings.</p>
              )}

              <button
                type="button"
                disabled={!canManage || profileSaving}
                onClick={saveProfile}
                className="rounded-xl bg-[var(--brand-blue)] px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
              >
                {profileSaving ? "Saving..." : "Save Extraction Template"}
              </button>
            </div>
          )}
        </section>
      </div>
    </AppShell>
  );
}
