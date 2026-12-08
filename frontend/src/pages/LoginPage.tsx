import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { BrainCircuit, Moon, PlayCircle, ShieldCheck, Sparkles, Sun } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { ApiError } from "../services/apiClient";
import { BackendWarmupBanner } from "../components/BackendWarmupBanner";
import { Button } from "../components/ui/Button";

export function LoginPage() {
  const { login, demoLogin } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(email, password);
      navigate("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to sign in");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDemo = async () => {
    setError(null);
    setDemoLoading(true);
    try {
      await demoLogin();
      navigate("/chat");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to start demo session");
    } finally {
      setDemoLoading(false);
    }
  };

  return (
    <div className="nexus-aurora-canvas relative flex min-h-screen flex-col items-center justify-center gap-4 px-4 py-10">
      <BackendWarmupBanner />
      <button
        type="button"
        onClick={toggleTheme}
        className="glass-pill fixed right-4 top-4 inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-white/80 dark:hover:bg-white/15 cursor-pointer"
      >
        {theme === "dark" ? <Sun className="h-3.5 w-3.5 text-amber-300" /> : <Moon className="h-3.5 w-3.5 text-indigo-600" />}
        {theme === "dark" ? "Light Frosted" : "Dark Aurora"}
      </button>

      <div className="glass-surface-strong w-full max-w-md rounded-3xl p-8 space-y-6">
        <div className="flex flex-col items-center text-center space-y-2.5">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-br from-cyan-400 via-indigo-500 to-fuchsia-500 text-white shadow-[0_8px_24px_-4px_rgba(34,211,238,0.5)]">
            <BrainCircuit className="h-6 w-6" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight">Sign in to NEXUS AI</h1>
          <p className="text-sm text-slate-600 dark:text-slate-300">
            Enterprise AI Research & Knowledge Intelligence Platform
          </p>
          <div className="flex flex-wrap justify-center gap-2 pt-1">
            <span className="glass-pill inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-medium text-cyan-800 dark:text-cyan-200">
              <ShieldCheck className="h-3 w-3" /> Verified Citations
            </span>
            <span className="glass-pill inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-medium text-indigo-800 dark:text-indigo-200">
              <Sparkles className="h-3 w-3" /> Hybrid Agentic RAG
            </span>
          </div>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-400/40 bg-rose-500/15 backdrop-blur-md px-3.5 py-2.5 text-sm text-rose-700 dark:text-rose-200">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <label htmlFor="email" className="text-sm font-medium">
              Email
            </label>
            <input
              id="email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="researcher@company.com"
              className="glass-input w-full rounded-xl px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-cyan-400/50"
            />
          </div>

          <div className="space-y-1.5">
            <label htmlFor="password" className="text-sm font-medium">
              Password
            </label>
            <input
              id="password"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="glass-input w-full rounded-xl px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-cyan-400/50"
            />
          </div>

          <Button type="submit" className="w-full py-2.5" disabled={submitting || demoLoading}>
            {submitting ? "Signing in..." : "Sign In"}
          </Button>
        </form>

        <div className="space-y-2 pt-1 border-t border-slate-200/70 dark:border-white/10">
          <Button
            type="button"
            variant="secondary"
            className="w-full py-2.5 border-cyan-500/40 text-cyan-800 dark:text-cyan-200"
            disabled={submitting || demoLoading}
            onClick={() => void handleDemo()}
          >
            <PlayCircle className="h-4 w-4 text-cyan-500" />
            {demoLoading ? "Preparing Live Demo Workspace..." : "Try Live Demo (No Sign-Up)"}
          </Button>
          <p className="text-center text-[11px] text-slate-500 dark:text-slate-400">
            Opens pre-indexed research PDFs, citation highlights & evaluation benchmarks
          </p>
        </div>

        <p className="text-center text-sm text-slate-600 dark:text-slate-300">
          Need an account?{" "}
          <Link to="/register" className="font-semibold text-cyan-600 dark:text-cyan-300 hover:underline">
            Create one
          </Link>
        </p>
      </div>
    </div>
  );
}
