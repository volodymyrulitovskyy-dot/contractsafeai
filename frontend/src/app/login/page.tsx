"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { login } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import {
  getAuth0ConfigurationWarning,
  isAuth0Enabled,
  startAuth0GoogleLogin,
} from "@/lib/auth0";
import GoogleAuthButton from "@/components/auth/GoogleAuthButton";
import toast from "react-hot-toast";

export default function LoginPage() {
  const router = useRouter();
  const { setAuth } = useAuth();
  const authMode = (process.env.NEXT_PUBLIC_AUTH_MODE || "local").trim().toLowerCase();
  const localAuthEnabled = authMode === "local" || authMode === "hybrid";
  const auth0Enabled = isAuth0Enabled();
  const auth0Warning = getAuth0ConfigurationWarning();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const reason = new URLSearchParams(window.location.search).get("reason");
      if (reason === "session_expired") {
        toast.error("Session expired. Please sign in again.");
      }
    }
  }, []);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const reason = new URLSearchParams(window.location.search).get("reason");
      if (reason === "session_expired") {
        window.history.replaceState({}, "", "/login");
      }
    }
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await login(email, password);
      setAuth({
        token: res.access_token,
        userId: res.user_id,
        tenantId: res.tenant_id,
        role: res.role,
      });
      router.push("/contracts");
    } catch (err: any) {
      toast.error(err.message || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  const handleGoogleLogin = async () => {
    setLoading(true);
    try {
      await startAuth0GoogleLogin("login");
    } catch (err: any) {
      toast.error(err.message || "Google login failed");
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50">
      <div className="max-w-md w-full space-y-8">
        <div className="text-center">
          <h1 className="text-3xl font-bold text-gray-900">contract.AI</h1>
          <p className="mt-2 text-gray-600">Sign in to your account</p>
        </div>
        <div className="mt-8 space-y-6 bg-white p-8 rounded-xl shadow-sm">
          {auth0Warning && (
            <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              {auth0Warning}
            </p>
          )}

          {auth0Enabled && (
            <GoogleAuthButton
              onClick={handleGoogleLogin}
              disabled={loading}
            />
          )}

          {auth0Enabled && localAuthEnabled && (
            <div className="relative">
              <div className="absolute inset-0 flex items-center">
                <div className="w-full border-t border-gray-200" />
              </div>
              <div className="relative flex justify-center text-xs uppercase">
                <span className="bg-white px-2 text-gray-500">or use email</span>
              </div>
            </div>
          )}

          {!localAuthEnabled && (
            <p className="text-sm text-center text-gray-600">
              {auth0Enabled
                ? "Email/password login is disabled. Use Google sign-in above."
                : "Email/password login is disabled and Auth0 is not configured."}
            </p>
          )}

          {localAuthEnabled && (
            <form className="space-y-6" onSubmit={handleSubmit}>
          <div className="space-y-4">
            <div>
              <label htmlFor="email" className="block text-sm font-medium text-gray-700">
                Email
              </label>
              <input
                id="email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2 shadow-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
              />
            </div>
            <div>
              <label htmlFor="password" className="block text-sm font-medium text-gray-700">
                Password
              </label>
              <input
                id="password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2 shadow-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
              />
            </div>
          </div>
          <button
            type="submit"
            disabled={loading}
            className="w-full flex justify-center py-2.5 px-4 border border-transparent rounded-lg shadow-sm text-sm font-medium text-white bg-primary-600 hover:bg-primary-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary-500 disabled:opacity-50"
          >
            {loading ? "Signing in..." : "Sign in"}
          </button>
            </form>
          )}

          <p className="text-center text-sm text-gray-600">
            Don&apos;t have an account?{" "}
            <Link href="/signup" className="text-primary-600 hover:text-primary-500 font-medium">
              Sign up
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
