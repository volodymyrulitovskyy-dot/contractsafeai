"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { signup } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import {
  getAuth0ConfigurationWarning,
  isAuth0Enabled,
  startAuth0GoogleLogin,
} from "@/lib/auth0";
import GoogleAuthButton from "@/components/auth/GoogleAuthButton";
import toast from "react-hot-toast";

export default function SignupPage() {
  const router = useRouter();
  const { setAuth } = useAuth();
  const authMode = (process.env.NEXT_PUBLIC_AUTH_MODE || "local").trim().toLowerCase();
  const localAuthEnabled = authMode === "local" || authMode === "hybrid";
  const auth0Enabled = isAuth0Enabled();
  const auth0Warning = getAuth0ConfigurationWarning();
  const [form, setForm] = useState({
    email: "",
    password: "",
    full_name: "",
    organization_name: "",
  });
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await signup(form);
      setAuth({
        token: res.access_token,
        userId: res.user_id,
        tenantId: res.tenant_id,
        role: res.role,
      });
      toast.success("Account created!");
      router.push("/contracts");
    } catch (err: any) {
      toast.error(err.message || "Signup failed");
    } finally {
      setLoading(false);
    }
  };

  const handleGoogleSignup = async () => {
    setLoading(true);
    try {
      if (form.organization_name.trim()) {
        localStorage.setItem("pendingOrganizationName", form.organization_name.trim());
      } else {
        localStorage.removeItem("pendingOrganizationName");
      }
      await startAuth0GoogleLogin("signup");
    } catch (err: any) {
      toast.error(err.message || "Google sign-up failed");
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50">
      <div className="max-w-md w-full space-y-8">
        <div className="text-center">
          <h1 className="text-3xl font-bold text-gray-900">contract.AI</h1>
          <p className="mt-2 text-gray-600">Create your account</p>
        </div>
        <div className="mt-8 space-y-6 bg-white p-8 rounded-xl shadow-sm">
          {auth0Warning && (
            <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
              {auth0Warning}
            </p>
          )}

          {auth0Enabled && (
            <div>
              <label className="block text-sm font-medium text-gray-700">Organization (used on first login)</label>
              <input
                type="text"
                value={form.organization_name}
                onChange={(e) => setForm({ ...form, organization_name: e.target.value })}
                className="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2 shadow-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
              />
            </div>
          )}

          {auth0Enabled && (
            <GoogleAuthButton
              onClick={handleGoogleSignup}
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
                ? "Email/password signup is disabled. Use Google sign-in above."
                : "Email/password signup is disabled and Auth0 is not configured."}
            </p>
          )}

          {localAuthEnabled && (
            <form className="space-y-6" onSubmit={handleSubmit}>
              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700">Full Name</label>
                  <input
                    type="text"
                    required
                    value={form.full_name}
                    onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                    className="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2 shadow-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700">Organization</label>
                  <input
                    type="text"
                    required
                    value={form.organization_name}
                    onChange={(e) => setForm({ ...form, organization_name: e.target.value })}
                    className="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2 shadow-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700">Email</label>
                  <input
                    type="email"
                    required
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                    className="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2 shadow-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700">Password</label>
                  <input
                    type="password"
                    required
                    minLength={12}
                    value={form.password}
                    onChange={(e) => setForm({ ...form, password: e.target.value })}
                    className="mt-1 block w-full rounded-lg border border-gray-300 px-3 py-2 shadow-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
                  />
                  <p className="mt-1 text-xs text-gray-500">
                    Min 12 chars, uppercase, lowercase, digit, special character
                  </p>
                </div>
              </div>
              <button
                type="submit"
                disabled={loading}
                className="w-full flex justify-center py-2.5 px-4 border border-transparent rounded-lg shadow-sm text-sm font-medium text-white bg-primary-600 hover:bg-primary-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-primary-500 disabled:opacity-50"
              >
                {loading ? "Creating account..." : "Create account"}
              </button>
            </form>
          )}

          <p className="text-center text-sm text-gray-600">
            Already have an account?{" "}
            <Link href="/login" className="text-primary-600 hover:text-primary-500 font-medium">
              Sign in
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
