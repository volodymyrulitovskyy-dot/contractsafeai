"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { logoutSession } from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  BotMessageSquare,
  CalendarClock,
  ClipboardCheck,
  FileText,
  HandCoins,
  LayoutDashboard,
  LogOut,
  PlusCircle,
  Search,
  Settings2,
  ShieldCheck,
  Sparkles,
  Workflow,
} from "lucide-react";

const navigation = [
  { name: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
  { name: "New Contract", href: "/new-contract", icon: PlusCircle },
  { name: "Contracts", href: "/contracts", icon: FileText },
  { name: "Review Queue", href: "/review", icon: ClipboardCheck },
  { name: "Human Review", href: "/hitl", icon: ShieldCheck },
  { name: "Calendar", href: "/calendar", icon: CalendarClock },
  { name: "Notices", href: "/notices", icon: Sparkles },
  { name: "Revenue", href: "/revenue", icon: HandCoins },
  { name: "Workflow", href: "/workflow", icon: Workflow },
  { name: "Search", href: "/search", icon: Search },
  { name: "AI Chatbot", action: "open_chat", icon: BotMessageSquare },
  { name: "Settings", href: "/settings", icon: Settings2 },
 ] as const;

type SidebarProps = {
  onOpenChat?: () => void;
  isChatOpen?: boolean;
};

export default function Sidebar({ onOpenChat, isChatOpen = false }: SidebarProps) {
  const pathname = usePathname();
  const router = useRouter();
  const { logout } = useAuth();

  const handleLogout = async () => {
    try {
      await logoutSession();
    } catch {
      // Always clear local state even if server logout fails.
    }
    logout();
    router.push("/login");
  };

  return (
    <aside className="w-full md:w-[280px] md:shrink-0">
      <div className="overflow-hidden rounded-[30px] bg-[var(--panel-dark)] text-white shadow-[0_28px_55px_rgba(12,16,42,0.42)] md:sticky md:top-5 md:flex md:h-[calc(100vh-2.5rem)] md:flex-col">
        <div className="border-b border-white/10 px-5 pb-5 pt-6">
          <div className="mb-4 flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br from-[var(--brand-green)] to-[var(--brand-blue)] shadow-lg">
              <Sparkles className="h-5 w-5 text-white" />
            </div>
            <div>
              <p className="font-display text-lg font-semibold">contract.AI</p>
              <p className="text-xs text-white/65">Exchange Portal</p>
            </div>
          </div>
          <div className="rounded-2xl border border-white/15 bg-white/5 p-3">
            <p className="text-xs uppercase tracking-[0.2em] text-white/55">Workspace</p>
            <p className="mt-1 text-sm font-semibold">Finance Operations</p>
          </div>
        </div>

        <nav className="px-3 py-4 md:min-h-0 md:flex-1 md:overflow-y-auto">
          <div className="grid grid-cols-2 gap-2 md:grid-cols-1">
            {navigation.map((item) => {
              const Icon = item.icon;
              const isActionItem = "action" in item;
              const isActive = isActionItem
                ? isChatOpen
                : pathname === item.href || pathname.startsWith(`${item.href}/`);

              const sharedClassName = cn(
                "group flex items-center gap-3 rounded-2xl px-3.5 py-3 text-sm font-medium transition-all",
                isActive
                  ? "bg-gradient-to-r from-[var(--brand-green)]/25 to-[var(--brand-blue)]/25 text-white shadow-[inset_0_0_0_1px_rgba(255,255,255,0.15)]"
                  : "text-white/72 hover:bg-white/8 hover:text-white"
              );

              if (isActionItem) {
                return (
                  <button
                    key={item.name}
                    type="button"
                    onClick={() => onOpenChat?.()}
                    className={sharedClassName}
                  >
                    <Icon className={cn("h-4 w-4 shrink-0", isActive ? "text-white" : "text-white/65 group-hover:text-white")} />
                    <span className="truncate">{item.name}</span>
                  </button>
                );
              }

              return (
                <Link
                  key={item.name}
                  href={item.href}
                  className={sharedClassName}
                >
                  <Icon className={cn("h-4 w-4 shrink-0", isActive ? "text-white" : "text-white/65 group-hover:text-white")} />
                  <span className="truncate">{item.name}</span>
                </Link>
              );
            })}
          </div>
        </nav>

        <div className="border-t border-white/10 px-3 py-4">
          <div className="mb-3 hidden rounded-2xl border border-white/10 bg-white/5 p-3 text-xs text-white/70 md:block">
            AI coverage is tracking revenue anomalies and risky renewals.
          </div>
          <button
            onClick={handleLogout}
            className="flex w-full items-center justify-center gap-2 rounded-2xl border border-white/15 bg-white/5 px-3 py-2.5 text-sm font-medium text-white/90 transition hover:bg-white/10"
          >
            <LogOut className="h-4 w-4" />
            Logout
          </button>
        </div>
      </div>
    </aside>
  );
}
