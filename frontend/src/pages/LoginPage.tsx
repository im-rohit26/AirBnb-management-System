import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Building2, KeyRound, Mail, ShieldAlert } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { useAuth, type AuthUser } from "@/contexts/AuthContext";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";

type AuthMode = "login" | "first_otp" | "forgot" | "reset";

export function LoginPage() {
  const navigate = useNavigate();
  const { setSessionUser } = useAuth();
  const { toast } = useToast();

  const [mode, setMode] = useState<AuthMode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [otpCode, setOtpCode] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [challengeId, setChallengeId] = useState<string | undefined>();
  const [devHint, setDevHint] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await apiRequest<{
        requires_otp: boolean;
        challenge_id?: string;
        dev_otp_hint?: string;
        access_token?: string;
        refresh_token?: string;
        user?: AuthUser;
      }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });

      if (res.requires_otp) {
        setChallengeId(res.challenge_id);
        setDevHint(res.dev_otp_hint || "");
        setMode("first_otp");
        toast({ title: "Verification code sent", description: "Check your email for the 6-digit OTP." });
      } else if (res.access_token && res.user) {
        setSessionUser(res.user, res.access_token, res.refresh_token || "");
        navigate("/");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to sign in.");
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await apiRequest<{
        access_token: string;
        refresh_token: string;
        user: AuthUser;
      }>("/auth/verify-otp", {
        method: "POST",
        body: JSON.stringify({ email, otp_code: otpCode, challenge_id: challengeId }),
      });
      setSessionUser(res.user, res.access_token, res.refresh_token);
      toast({ title: "Welcome!", description: "Email verified and session started." });
      navigate("/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "OTP verification failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleResendOtp = async (purpose: "otp_first_login" | "otp_password_reset") => {
    setError("");
    try {
      const res = await apiRequest<{ challenge_id?: string; dev_otp_hint?: string }>("/auth/resend-otp", {
        method: "POST",
        body: JSON.stringify({ email, purpose }),
      });
      if (res.challenge_id) setChallengeId(res.challenge_id);
      if (res.dev_otp_hint) setDevHint(res.dev_otp_hint);
      toast({ title: "OTP Resent", description: "A fresh 6-digit verification code was sent." });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not resend OTP.");
    }
  };

  const handleForgot = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await apiRequest<{ dev_otp_hint?: string }>("/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      setDevHint(res.dev_otp_hint || "");
      setMode("reset");
      toast({ title: "Reset code sent", description: "Enter the OTP sent to your email." });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to send reset code.");
    } finally {
      setLoading(false);
    }
  };

  const handleReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await apiRequest("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ email, otp_code: otpCode, new_password: newPassword }),
      });
      toast({ title: "Password updated", description: "You can now sign in with your new password." });
      setPassword("");
      setOtpCode("");
      setMode("login");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Password reset failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-100 via-slate-50 to-teal-50/40 flex items-center justify-center p-4">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center space-y-2">
          <img
            src="/logo.jpeg"
            alt="EasyStay Namibia"
            className="mx-auto h-16 w-16 rounded-2xl object-cover bg-white p-1 shadow-md border border-slate-200"
          />
          <h1 className="text-2xl font-bold text-[#0F2942]">EasyStay Namibia</h1>
          <p className="text-sm text-slate-500">Property, Invoicing & Payments Portal</p>
        </div>

        <Card className="shadow-lg border-slate-200/80">
          <CardHeader>
            <CardTitle>
              {mode === "login" && "Sign in to your account"}
              {mode === "first_otp" && "First-Time Login Verification"}
              {mode === "forgot" && "Recover your password"}
              {mode === "reset" && "Enter OTP & New Password"}
            </CardTitle>
            <CardDescription>
              {mode === "login" && "Enter your registered email and password."}
              {mode === "first_otp" && `Enter the 6-digit code sent to ${email}`}
              {mode === "forgot" && "We will send a 6-digit OTP to your registered email."}
              {mode === "reset" && "Verify the OTP and choose a strong new password."}
            </CardDescription>
          </CardHeader>

          <CardContent>
            {error && (
              <div className="mb-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-700 flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            {devHint && (mode === "first_otp" || mode === "reset") && (
              <div className="mb-4 rounded-lg border border-teal-200 bg-teal-50 px-3 py-2 text-xs text-teal-900">
                <strong>Dev SMTP Preview:</strong> {devHint}
              </div>
            )}

            {mode === "login" && (
              <form onSubmit={handleLogin} className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="email">Email Address</Label>
                  <Input
                    id="email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="owner@hostledger.com"
                  />
                </div>
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <Label htmlFor="password">Password</Label>
                    <button
                      type="button"
                      onClick={() => {
                        setError("");
                        setMode("forgot");
                      }}
                      className="text-xs font-medium text-[#0D6E6E] hover:underline"
                    >
                      Forgot password?
                    </button>
                  </div>
                  <Input
                    id="password"
                    type="password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                  />
                </div>
                <Button type="submit" className="w-full" disabled={loading}>
                  {loading ? "Signing in..." : "Sign In"}
                </Button>

                <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-xs text-slate-600 space-y-1">
                  <div className="font-semibold text-slate-800">Demo Credentials:</div>
                  <div>Owner: <code>owner@hostledger.com</code> / <code>Owner@12345</code></div>
                  <div>Staff (OTP on 1st login): <code>staff@hostledger.com</code> / <code>Staff@12345</code></div>
                </div>
              </form>
            )}

            {mode === "first_otp" && (
              <form onSubmit={handleVerifyOtp} className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="otp">6-Digit Email OTP</Label>
                  <Input
                    id="otp"
                    required
                    maxLength={6}
                    value={otpCode}
                    onChange={(e) => setOtpCode(e.target.value)}
                    placeholder="123456"
                    className="text-center text-lg tracking-widest font-mono"
                  />
                </div>
                <Button type="submit" className="w-full" disabled={loading}>
                  <Mail className="h-4 w-4" />
                  {loading ? "Verifying..." : "Verify & Continue"}
                </Button>
                <div className="flex justify-between text-xs">
                  <button
                    type="button"
                    onClick={() => handleResendOtp("otp_first_login")}
                    className="text-[#0D6E6E] font-medium hover:underline"
                  >
                    Resend OTP
                  </button>
                  <button type="button" onClick={() => setMode("login")} className="text-slate-500 hover:underline">
                    Back to login
                  </button>
                </div>
              </form>
            )}

            {mode === "forgot" && (
              <form onSubmit={handleForgot} className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="forgot-email">Registered Email</Label>
                  <Input
                    id="forgot-email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="owner@hostledger.com"
                  />
                </div>
                <Button type="submit" className="w-full" disabled={loading}>
                  {loading ? "Sending..." : "Send Reset OTP"}
                </Button>
                <button
                  type="button"
                  onClick={() => setMode("login")}
                  className="w-full text-center text-xs text-slate-500 hover:underline"
                >
                  Back to sign in
                </button>
              </form>
            )}

            {mode === "reset" && (
              <form onSubmit={handleReset} className="space-y-4">
                <div className="space-y-1.5">
                  <Label>6-Digit Email OTP</Label>
                  <Input
                    required
                    maxLength={6}
                    value={otpCode}
                    onChange={(e) => setOtpCode(e.target.value)}
                    placeholder="123456"
                    className="text-center font-mono tracking-widest"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>New Password (min 8 chars)</Label>
                  <Input
                    type="password"
                    required
                    minLength={8}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="New strong password"
                  />
                </div>
                <Button type="submit" className="w-full" disabled={loading}>
                  <KeyRound className="h-4 w-4" />
                  {loading ? "Updating..." : "Reset Password"}
                </Button>
                <div className="flex justify-between text-xs">
                  <button
                    type="button"
                    onClick={() => handleResendOtp("otp_password_reset")}
                    className="text-[#0D6E6E] font-medium hover:underline"
                  >
                    Resend OTP
                  </button>
                  <button type="button" onClick={() => setMode("login")} className="text-slate-500 hover:underline">
                    Cancel
                  </button>
                </div>
              </form>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
