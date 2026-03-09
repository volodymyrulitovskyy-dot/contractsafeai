"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { BotMessageSquare, ChevronDown, LogOut, Search, Settings2, SlidersHorizontal } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { clearStoredAuth, getValidStoredToken, hasStoredSessionMetadata } from "@/lib/auth-session";
import { getCurrentUserProfile, logoutSession, processNextInlineDocument } from "@/lib/api";
import Sidebar from "./Sidebar";
import FloatingChatbot from "@/components/chat/FloatingChatbot";

const PROFILE_CACHE_KEY = "contract_ai_profile_cache_v1";

type CachedProfile = {
  full_name: string;
  email: string;
  role: string;
};

function readCachedProfile(): CachedProfile | null {
  if (typeof window === "undefined") return null;
  const raw = sessionStorage.getItem(PROFILE_CACHE_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as CachedProfile;
    if (!parsed || typeof parsed !== "object") return null;
    return {
      full_name: String(parsed.full_name || ""),
      email: String(parsed.email || ""),
      role: String(parsed.role || ""),
    };
  } catch {
    return null;
  }
}

function writeCachedProfile(profile: CachedProfile) {
  if (typeof window === "undefined") return;
  sessionStorage.setItem(PROFILE_CACHE_KEY, JSON.stringify(profile));
}

function clearCachedProfile() {
  if (typeof window === "undefined") return;
  sessionStorage.removeItem(PROFILE_CACHE_KEY);
}

export default function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { hydrate, logout, setAuth, role: currentRole } = useAuth();
  const [authChecked, setAuthChecked] = useState(() => {
    if (typeof window === "undefined") return false;
    return Boolean(getValidStoredToken() || hasStoredSessionMetadata());
  });
  const [isAuthenticated, setIsAuthenticated] = useState(() => {
    if (typeof window === "undefined") return false;
    return Boolean(getValidStoredToken() || hasStoredSessionMetadata());
  });
  const [globalQuery, setGlobalQuery] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const [userProfile, setUserProfile] = useState<{
    full_name: string;
    email: string;
    role: string;
  } | null>(() => readCachedProfile());
  const menuRef = useRef<HTMLDivElement | null>(null);
  const drainingInlineQueueRef = useRef(false);
  const disableInlineDrainerRef = useRef(false);

  useEffect(() => {
    hydrate();
    let cancelled = false;
    const token = getValidStoredToken();
    const hasMetadata = hasStoredSessionMetadata();

    if (!token && !hasMetadata) {
      clearCachedProfile();
      setUserProfile(null);
      setIsAuthenticated(false);
      setAuthChecked(true);
      return () => {
        cancelled = true;
      };
    }

    getCurrentUserProfile()
      .then((profile) => {
        if (cancelled) return;
        setAuth({
          token: getValidStoredToken(),
          userId: profile.id,
          tenantId: profile.tenant_id,
          role: profile.role || "viewer",
        });
        setUserProfile({
          full_name: profile.full_name || "",
          email: profile.email || "",
          role: profile.role || "",
        });
        writeCachedProfile({
          full_name: profile.full_name || "",
          email: profile.email || "",
          role: profile.role || "",
        });
        setIsAuthenticated(true);
      })
      .catch(() => {
        if (cancelled) return;
        clearStoredAuth();
        clearCachedProfile();
        setUserProfile(null);
        setIsAuthenticated(false);
      })
      .finally(() => {
        if (!cancelled) setAuthChecked(true);
      });

    return () => {
      cancelled = true;
    };
  }, [hydrate, setAuth]);

  useEffect(() => {
    if (!authChecked) return;
    if (!isAuthenticated) {
      router.replace("/login");
    }
  }, [authChecked, isAuthenticated, router]);

  useEffect(() => {
    if (!isAuthenticated) return;
    let cancelled = false;

    const drainOnce = async () => {
      if (cancelled) return;
      if (disableInlineDrainerRef.current) return;
      if (drainingInlineQueueRef.current) return;
      drainingInlineQueueRef.current = true;
      try {
        const result = await processNextInlineDocument();
        if (result.mode === "queue" || result.status === "managed_by_worker") {
          // Queue/worker mode does not require browser-assisted draining.
          disableInlineDrainerRef.current = true;
        }
      } catch {
        // Best effort only; avoid noisy toasts from background polling.
      } finally {
        drainingInlineQueueRef.current = false;
      }
    };

    // Kick once immediately, then continue in the background.
    drainOnce();
    const interval = setInterval(drainOnce, 4000);

    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [isAuthenticated]);

  useEffect(() => {
    if (!pathname?.startsWith("/search")) return;
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    setGlobalQuery(params.get("q") || "");
  }, [pathname]);

  useEffect(() => {
    if (!menuOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [menuOpen]);

  useEffect(() => {
    setMenuOpen(false);
  }, [pathname]);

  const onGlobalSearch = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const normalized = globalQuery.trim();
    if (!normalized) {
      router.push("/search");
      return;
    }
    const params = new URLSearchParams({
      q: normalized,
      type: "hybrid",
    });
    router.push(`/search?${params.toString()}`);
  };

  const onSignOut = async () => {
    try {
      await logoutSession();
    } catch {
      // Best-effort server logout; always clear local state.
    }
    clearCachedProfile();
    logout();
    router.push("/login");
  };

  const displayName = userProfile?.full_name?.trim() || userProfile?.email?.split("@")[0] || "User";
  const displayEmail = userProfile?.email || "";
  const displayRole = (userProfile?.role || currentRole || "viewer").toUpperCase();
  const initials = displayName
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join("") || "U";
  const contractRouteMatch = pathname?.match(/^\/contracts\/([^/?#]+)/);
  const suggestedContractId = contractRouteMatch ? decodeURIComponent(contractRouteMatch[1]) : "";

  if (!authChecked && !isAuthenticated) {
    return (
      <div className="min-h-screen bg-[var(--surface)] px-3 py-3 md:px-5 md:py-5">
        <div className="mx-auto flex w-full max-w-[1600px] items-center justify-center">
          <div className="glass-card w-full rounded-[30px] p-10 text-center text-sm text-slate-600">
            <div className="mx-auto h-2 w-40 animate-pulse rounded-full bg-slate-200" />
            <p className="mt-4">Loading workspace...</p>
          </div>
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return null;
  }

  return (
    <div className="min-h-screen bg-[var(--surface)] px-3 py-3 md:px-5 md:py-5">
      <div className="mx-auto flex w-full max-w-[1600px] flex-col gap-4 md:flex-row md:gap-5">
        <Sidebar onOpenChat={() => setChatOpen(true)} isChatOpen={chatOpen} />
        <main className="glass-card fade-up min-h-[calc(100vh-1.5rem)] flex-1 overflow-hidden rounded-[30px] md:min-h-[calc(100vh-2.5rem)]">
          <div className="h-full overflow-auto px-4 py-5 md:px-8 md:py-7">
            <div className="mb-5 flex items-start gap-3">
              <form onSubmit={onGlobalSearch} className="flex-1">
                <div className="flex items-center gap-2 rounded-2xl border border-slate-200 bg-white px-3 py-2 shadow-sm">
                  <Search className="h-4 w-4 text-slate-400" />
                  <input
                    type="text"
                    value={globalQuery}
                    onChange={(e) => setGlobalQuery(e.target.value)}
                    placeholder="Search contracts, clauses, customers, terms, or text inside documents..."
                    className="w-full bg-transparent text-sm text-slate-700 outline-none placeholder:text-slate-400"
                  />
                  <button
                    type="submit"
                    className="rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-primary-700"
                  >
                    Search
                  </button>
                </div>
              </form>

              <div ref={menuRef} className="relative shrink-0">
                <button
                  type="button"
                  onClick={() => setMenuOpen((open) => !open)}
                  className="flex items-center gap-2 rounded-2xl border border-slate-200 bg-white px-2.5 py-2 shadow-sm hover:bg-slate-50"
                  aria-label="Open user menu"
                >
                  <span className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-gradient-to-br from-primary-500 to-primary-700 text-xs font-semibold text-white">
                    {initials}
                  </span>
                  <span className="hidden text-right lg:block">
                    <span className="block max-w-[150px] truncate text-sm font-semibold text-slate-900">{displayName}</span>
                    <span className="block max-w-[150px] truncate text-[11px] text-slate-500">
                      {displayEmail || displayRole}
                    </span>
                  </span>
                  <ChevronDown className="h-4 w-4 text-slate-400" />
                </button>

                {menuOpen && (
                  <div className="absolute right-0 z-[80] mt-2 w-64 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl">
                    <div className="border-b border-slate-100 px-4 py-3">
                      <p className="truncate text-sm font-semibold text-slate-900">{displayName}</p>
                      <p className="truncate text-xs text-slate-500">{displayEmail || "No email in session"}</p>
                      <p className="mt-1 text-[11px] uppercase tracking-[0.12em] text-slate-400">{displayRole}</p>
                    </div>
                    <div className="p-2">
                      <Link
                        href="/preferences"
                        onClick={() => setMenuOpen(false)}
                        className="flex items-center gap-2 rounded-xl px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
                      >
                        <SlidersHorizontal className="h-4 w-4 text-slate-400" />
                        User Preferences
                      </Link>
                      <Link
                        href="/settings"
                        onClick={() => setMenuOpen(false)}
                        className="flex items-center gap-2 rounded-xl px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
                      >
                        <Settings2 className="h-4 w-4 text-slate-400" />
                        Settings
                      </Link>
                      <button
                        type="button"
                        onClick={onSignOut}
                        className="mt-1 flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-sm text-red-600 hover:bg-red-50"
                      >
                        <LogOut className="h-4 w-4" />
                        Sign out
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
            {children}
          </div>
        </main>
      </div>

      <button
        type="button"
        onClick={() => setChatOpen((prev) => !prev)}
        aria-label="Open AI Chatbot"
        className="fixed bottom-4 right-4 z-[70] inline-flex items-center gap-2 rounded-full border border-white/20 bg-[var(--panel-dark)] px-4 py-3 text-sm font-medium text-white shadow-[0_14px_32px_rgba(12,16,42,0.42)] transition hover:scale-[1.02] hover:bg-slate-800 md:bottom-6 md:right-6"
      >
        <BotMessageSquare className="h-4 w-4" />
        <span>{chatOpen ? "Hide Chatbot" : "AI Chatbot"}</span>
      </button>

      <FloatingChatbot
        open={chatOpen}
        onOpenChange={setChatOpen}
        suggestedContractId={suggestedContractId}
      />
    </div>
  );
}
