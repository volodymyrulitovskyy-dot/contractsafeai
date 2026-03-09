"use client";

import { useEffect, useState } from "react";
import AppShell from "@/components/layout/AppShell";
import { getCurrentUserProfile } from "@/lib/api";
import toast from "react-hot-toast";

const PREFS_KEY = "contractsaveai:user-preferences";

type UserPreferences = {
  default_search_type: "hybrid" | "keyword" | "semantic";
  search_page_size: number;
  compact_tables: boolean;
  show_citations: boolean;
};

const DEFAULT_PREFS: UserPreferences = {
  default_search_type: "hybrid",
  search_page_size: 20,
  compact_tables: false,
  show_citations: true,
};

function loadPreferences(): UserPreferences {
  if (typeof window === "undefined") return DEFAULT_PREFS;
  try {
    const raw = localStorage.getItem(PREFS_KEY);
    if (!raw) return DEFAULT_PREFS;
    const parsed = JSON.parse(raw);
    return {
      default_search_type:
        parsed.default_search_type === "keyword" || parsed.default_search_type === "semantic"
          ? parsed.default_search_type
          : "hybrid",
      search_page_size: Math.min(100, Math.max(10, Number(parsed.search_page_size) || 20)),
      compact_tables: Boolean(parsed.compact_tables),
      show_citations: parsed.show_citations !== false,
    };
  } catch {
    return DEFAULT_PREFS;
  }
}

export default function PreferencesPage() {
  const [profile, setProfile] = useState<{ full_name: string; email: string; role: string } | null>(null);
  const [prefs, setPrefs] = useState<UserPreferences>(DEFAULT_PREFS);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setPrefs(loadPreferences());
    getCurrentUserProfile()
      .then((me) => {
        setProfile({
          full_name: me.full_name || "",
          email: me.email || "",
          role: me.role || "",
        });
      })
      .catch(() => {
        setProfile(null);
      });
  }, []);

  const save = () => {
    setSaving(true);
    try {
      localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
      toast.success("Preferences saved");
    } catch {
      toast.error("Failed to save preferences");
    } finally {
      setSaving(false);
    }
  };

  const reset = () => {
    setPrefs(DEFAULT_PREFS);
    localStorage.setItem(PREFS_KEY, JSON.stringify(DEFAULT_PREFS));
    toast.success("Preferences reset to defaults");
  };

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">User Preferences</h1>
          <p className="mt-1 text-sm text-gray-500">Manage your personal defaults for search and workspace behavior.</p>
        </div>

        <section className="rounded-xl border border-gray-200 bg-white p-5">
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-gray-500">Account</h2>
          <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-3">
            <div>
              <p className="text-xs text-gray-500">Full Name</p>
              <p className="text-sm font-medium text-gray-900">{profile?.full_name || "Unavailable"}</p>
            </div>
            <div>
              <p className="text-xs text-gray-500">Email</p>
              <p className="text-sm font-medium text-gray-900">{profile?.email || "Unavailable"}</p>
            </div>
            <div>
              <p className="text-xs text-gray-500">Role</p>
              <p className="text-sm font-medium text-gray-900">{profile?.role || "viewer"}</p>
            </div>
          </div>
        </section>

        <section className="rounded-xl border border-gray-200 bg-white p-5">
          <h2 className="text-sm font-semibold uppercase tracking-[0.1em] text-gray-500">Workspace Defaults</h2>
          <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
            <label className="text-sm text-gray-700">
              Default Search Mode
              <select
                value={prefs.default_search_type}
                onChange={(e) =>
                  setPrefs({
                    ...prefs,
                    default_search_type: e.target.value as "hybrid" | "keyword" | "semantic",
                  })
                }
                className="mt-1 w-full rounded-lg border border-gray-300 px-3 py-2"
              >
                <option value="hybrid">Hybrid (recommended)</option>
                <option value="keyword">Keyword</option>
                <option value="semantic">Semantic</option>
              </select>
            </label>

            <label className="text-sm text-gray-700">
              Search Results Per Page
              <input
                type="number"
                min={10}
                max={100}
                value={prefs.search_page_size}
                onChange={(e) => setPrefs({ ...prefs, search_page_size: Math.min(100, Math.max(10, Number(e.target.value) || 20)) })}
                className="mt-1 w-full rounded-lg border border-gray-300 px-3 py-2"
              />
            </label>
          </div>

          <div className="mt-4 space-y-2">
            <label className="inline-flex items-center gap-2 text-sm text-gray-700">
              <input
                type="checkbox"
                checked={prefs.compact_tables}
                onChange={(e) => setPrefs({ ...prefs, compact_tables: e.target.checked })}
                className="h-4 w-4 rounded border-gray-300"
              />
              Use compact table spacing when available
            </label>
            <label className="inline-flex items-center gap-2 text-sm text-gray-700">
              <input
                type="checkbox"
                checked={prefs.show_citations}
                onChange={(e) => setPrefs({ ...prefs, show_citations: e.target.checked })}
                className="h-4 w-4 rounded border-gray-300"
              />
              Show citations by default in AI answers
            </label>
          </div>

          <div className="mt-5 flex items-center gap-2">
            <button
              type="button"
              onClick={save}
              disabled={saving}
              className="rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700 disabled:opacity-60"
            >
              {saving ? "Saving..." : "Save Preferences"}
            </button>
            <button
              type="button"
              onClick={reset}
              className="rounded-lg border border-gray-300 bg-white px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50"
            >
              Reset to Defaults
            </button>
          </div>
        </section>
      </div>
    </AppShell>
  );
}
