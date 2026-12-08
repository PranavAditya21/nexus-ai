import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  BarChart3,
  BookOpen,
  BrainCircuit,
  FolderKanban,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  Moon,
  Sun,
  X,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { useWorkspace } from "../context/WorkspaceContext";
import { BackendWarmupBanner } from "../components/BackendWarmupBanner";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/library", label: "Workspaces & Library", icon: FolderKanban },
  { to: "/chat", label: "Research Chat", icon: MessageSquareText },
  { to: "/analytics", label: "Analytics", icon: BarChart3 },
];

export function AppLayout() {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const { workspaces, activeWorkspaceId, setActiveWorkspaceId } = useWorkspace();
  const [mobileOpen, setMobileOpen] = useState(false);
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between p-4">
      <div className="space-y-6">
        <div className="flex items-center justify-between px-1.5">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-400 via-indigo-500 to-fuchsia-500 text-white shadow-[0_6px_18px_-4px_rgba(34,211,238,0.5)]">
              <BrainCircuit className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm font-bold tracking-tight">NEXUS AI</p>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Spatial Research OS
              </p>
            </div>
          </div>
          <button
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation"
            className="lg:hidden rounded-lg p-1.5 text-slate-500 hover:bg-white/60 dark:hover:bg-white/10 cursor-pointer"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="space-y-1.5">
          <label className="px-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Active Workspace
          </label>
          <select
            aria-label="Active Workspace"
            value={activeWorkspaceId || ""}
            onChange={(e) => setActiveWorkspaceId(e.target.value || null)}
            className="glass-input w-full rounded-xl px-3 py-2 text-sm text-slate-800 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-cyan-400/50"
          >
            {workspaces.length === 0 && <option value="">No workspaces yet</option>}
            {workspaces.map((ws) => (
              <option key={ws.id} value={ws.id} className="bg-white dark:bg-slate-900">
                {ws.name} ({ws.document_count})
              </option>
            ))}
          </select>
        </div>

        <nav className="space-y-1.5">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-all duration-200 ${
                  isActive
                    ? "bg-gradient-to-r from-cyan-500/20 via-indigo-500/20 to-fuchsia-500/15 text-cyan-800 dark:text-cyan-200 border border-cyan-500/35 dark:border-cyan-400/35 shadow-[inset_0_1px_0_rgba(255,255,255,0.28)]"
                    : "text-slate-600 hover:bg-white/55 dark:text-slate-300 dark:hover:bg-white/10 border border-transparent"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              {label}
            </NavLink>
          ))}
        </nav>
      </div>

      <div className="space-y-3 border-t border-slate-200/70 dark:border-white/10 pt-4">
        <button
          onClick={toggleTheme}
          className="glass-pill flex w-full items-center justify-between rounded-xl px-3 py-2 text-xs font-medium text-slate-700 hover:bg-white/80 dark:text-slate-200 dark:hover:bg-white/14 transition-all cursor-pointer"
        >
          <span className="flex items-center gap-2">
            {theme === "dark" ? (
              <Sun className="h-4 w-4 text-amber-300" />
            ) : (
              <Moon className="h-4 w-4 text-indigo-600" />
            )}
            {theme === "dark" ? "Light Frosted" : "Dark Aurora"}
          </span>
          <span className="rounded-full bg-cyan-500/15 px-2 py-0.5 text-[10px] font-semibold text-cyan-700 dark:text-cyan-300">
            Glass
          </span>
        </button>

        <div className="glass-pill flex items-center justify-between rounded-xl px-3 py-2.5">
          <div className="min-w-0">
            <p className="truncate text-xs font-semibold">{user?.full_name || "Researcher"}</p>
            <p className="truncate text-[11px] text-slate-500 dark:text-slate-400">{user?.email}</p>
          </div>
          <button
            onClick={handleLogout}
            title="Sign out"
            className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-500/15 hover:text-rose-500 dark:text-slate-400 cursor-pointer transition-colors"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="nexus-aurora-canvas flex h-screen overflow-hidden">
      {/* Desktop floating spatial sidebar */}
      <aside className="hidden lg:block w-64 shrink-0 p-3 pr-0">
        <div className="glass-surface-strong h-full rounded-2xl overflow-hidden">
          {sidebarContent}
        </div>
      </aside>

      {/* Mobile overlay drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-950/55 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="glass-surface-strong relative z-50 m-2 w-68 rounded-2xl overflow-hidden">
            {sidebarContent}
          </aside>
        </div>
      )}

      <div className="flex flex-1 flex-col min-w-0 overflow-hidden">
        <header className="glass-surface-strong mx-3 mt-3 flex h-13 items-center justify-between rounded-2xl px-4 lg:hidden">
          <button
            onClick={() => setMobileOpen(true)}
            aria-label="Open navigation"
            className="rounded-lg p-2 text-slate-700 dark:text-slate-200 hover:bg-white/50 dark:hover:bg-white/10 cursor-pointer"
          >
            <Menu className="h-5 w-5" />
          </button>
          <span className="flex items-center gap-2 text-sm font-bold tracking-tight">
            <BookOpen className="h-4 w-4 text-cyan-500" />
            NEXUS AI
          </span>
          <button
            onClick={toggleTheme}
            aria-label="Toggle theme"
            className="rounded-lg p-2 text-slate-600 dark:text-slate-300 cursor-pointer"
          >
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </header>

        <main className="flex-1 overflow-y-auto">
          <div className="px-4 pt-2 empty:hidden">
            <BackendWarmupBanner compact />
          </div>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
