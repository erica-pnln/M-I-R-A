"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { supabase } from "@/lib/supabase";
import { useLanguage } from "@/components/LanguageProvider";

export default function Login() {
  const { t } = useLanguage();
  const router = useRouter();
  const [mode, setMode] = useState("in");
  const [registrationStep, setRegistrationStep] = useState("details");
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const continueAfterLogin = useCallback(async (userId) => {
    if (userId) {
      window.localStorage.removeItem(`mira_pending_onboarding:${userId}`);
    }
    router.replace("/");
  }, [router]);

  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("emailVerified") !== "1") return;
    if (!supabase) {
      setMsg(t("Supabase isn't configured. Check .env.local."));
      return;
    }

    let active = true;
    let transitioned = false;
    let fallbackTimer;
    let subscription;
    setBusy(true);

    function clearConfirmationUrl() {
      window.history.replaceState({}, "", window.location.pathname);
    }

    function continueIfConfirmed(session) {
      const user = session?.user;
      if (!active || transitioned || !user?.email_confirmed_at) return false;

      transitioned = true;
      window.clearTimeout(fallbackTimer);
      clearConfirmationUrl();
      setBusy(false);
      continueAfterLogin(user.id).catch((error) => {
        if (active) setMsg(t(error.message || "Could not finish signing in."));
      });
      return true;
    }

    async function finishEmailConfirmation() {
      try {
        const { data: listener } = supabase.auth.onAuthStateChange((event, session) => {
          if (["SIGNED_IN", "INITIAL_SESSION", "TOKEN_REFRESHED", "USER_UPDATED"].includes(event)) {
            continueIfConfirmed(session);
          }
        });
        subscription = listener.subscription;

        const { data, error } = await supabase.auth.getSession();
        if (error) throw error;
        if (!active || continueIfConfirmed(data.session)) return;

        fallbackTimer = window.setTimeout(() => {
          if (!active || transitioned) return;
          clearConfirmationUrl();
          setMode("in");
          setRegistrationStep("details");
          setMsg(t("Email confirmed. Log in to continue."));
          setBusy(false);
          subscription?.unsubscribe();
        }, 5000);
      } catch (error) {
        if (active && !transitioned) {
          clearConfirmationUrl();
          setMsg(t(error.message || "Email confirmation could not be completed."));
          setBusy(false);
          subscription?.unsubscribe();
        }
      }
    }

    finishEmailConfirmation();
    return () => {
      active = false;
      window.clearTimeout(fallbackTimer);
      subscription?.unsubscribe();
    };
  }, [continueAfterLogin, t]);

  async function resendConfirmationEmail() {
    if (!supabase) {
      setMsg(t("Supabase isn't configured. Check .env.local."));
      return;
    }

    setBusy(true);
    setMsg("");
    try {
      const { error } = await supabase.auth.resend({
        type: "signup",
        email: email.trim(),
        options: {
          emailRedirectTo: `${window.location.origin}/login?emailVerified=1`,
        },
      });
      if (error) throw error;
      setMsg(t("A new confirmation email was sent to {email}.", { email: email.trim() }));
    } catch (error) {
      setMsg(t(error.message || "The confirmation email could not be resent."));
    } finally {
      setBusy(false);
    }
  }

  async function submit(event) {
    event.preventDefault();
    if (!supabase) {
      setMsg(t("Supabase isn't configured. Check .env.local."));
      return;
    }
    if (!email.trim()) {
      setMsg(t("Email address is required."));
      return;
    }
    if (mode === "up") {
      if (!username.trim()) {
        setMsg(t("Username is required."));
        return;
      }
      if (password.length < 6) {
        setMsg(t("Password must be at least 6 characters."));
        return;
      }
      if (password !== confirm) {
        setMsg(t("Passwords do not match."));
        return;
      }
    }

    setMsg("");
    setBusy(true);
    try {
      if (mode === "up") {
        const { data, error } = await supabase.auth.signUp({
          email: email.trim(),
          password,
          options: {
            emailRedirectTo: `${window.location.origin}/login?emailVerified=1`,
            data: {
              username: username.trim(),
              display_name: username.trim(),
              mira_welcome_completed: false,
            },
          },
        });
        if (error) throw error;
        setPassword("");
        setConfirm("");
        if (data.session) {
          await continueAfterLogin(data.session.user.id);
          return;
        }
        setRegistrationStep("email-pending");
        setMsg(t("A confirmation email was sent to {email}. Open its link to verify your account.", { email: email.trim() }));
        return;
      }

      const { data, error } = await supabase.auth.signInWithPassword({
        email: email.trim(),
        password,
      });
      if (error) throw error;
      await continueAfterLogin(data.session?.user?.id);
    } catch (error) {
      setMsg(t(error.message || "Something went wrong. Please try again."));
    } finally {
      setBusy(false);
    }
  }

  function switchMode(nextMode) {
    setMode(nextMode);
    setRegistrationStep("details");
    setMsg("");
    setPassword("");
    setConfirm("");
  }

  return (
    <div className="auth-layout">
      <section className="auth-story">
        <p className="auth-hero-label">{t("AI-powered media intelligence")}</p>
        <Link href="/" className="auth-brand" aria-label={t("MIRA home")}>
          <img src="/mira-logo.png" alt="MIRA" className="mira-logo-dark auth-logo-blink aspect-square h-auto w-[230px] max-w-full object-contain" />
          <img src="/mira-logo-light.png" alt="MIRA" className="mira-logo-light auth-logo-blink aspect-square h-auto w-[230px] max-w-full object-contain" />
        </Link>
        <div className="auth-story-content">
          <div className="auth-copy">
            <h1 className="auth-copy-title font-display text-4xl font-bold leading-tight sm:text-5xl">
              {t("Go beyond")}<br />
              <span className="auth-copy-highlight">{t("the headline.")}</span>
            </h1>
            <p className="auth-copy-description mt-4 max-w-md text-sm leading-6 text-white/65">
              {t("MIRA means Media Intelligence & Research Assistant—an AI-powered guide to the news, research, and context that matter to your work.")}
            </p>
          </div>
          <div className="auth-story-note auth-story-note-enter">
            <span className="auth-pulse" />
            <span>{t("Independent thinking. Smarter discovery.")}</span>
          </div>
        </div>
      </section>

      <section className="auth-card">
        {registrationStep === "details" && (
          <div className="auth-switch" role="tablist" aria-label={t("Account options")}>
            <button type="button" role="tab" aria-selected={mode === "in"}
              className={mode === "in" ? "auth-switch-active" : ""}
              onClick={() => switchMode("in")}>
              {t("Log in")}
            </button>
            <button type="button" role="tab" aria-selected={mode === "up"}
              className={mode === "up" ? "auth-switch-active" : ""}
              onClick={() => switchMode("up")}>
              {t("Create account")}
            </button>
          </div>
        )}
        <p className="label mt-8">
          {registrationStep === "email-pending"
            ? t("EMAIL VERIFICATION")
            : mode === "in" ? t("Welcome back") : t("Start your MIRA journey")}
        </p>
        <h2 className="font-display text-3xl font-bold">
          {registrationStep === "email-pending"
            ? t("Confirm your email")
            : mode === "in" ? t("Log in") : t("Create account")}
        </h2>
        <p className="mt-2 text-sm text-white/55">
          {registrationStep === "email-pending"
            ? t("We sent a confirmation link to {email}. Open it to verify your email, then return to MIRA.", { email: email.trim() })
            : mode === "in"
              ? t("Pick up where your curiosity left off.")
              : t("Enter your details to create your MIRA account.")}
        </p>
        <form className="mt-7 space-y-4" onSubmit={registrationStep === "details" ? submit : (event) => event.preventDefault()}>
          {registrationStep === "details" && (
            <label className="auth-field">
              <span>{t("Email address")}</span>
              <input className="input" type="email" autoComplete="email" placeholder="you@example.com"
                value={email} onChange={(event) => setEmail(event.target.value)} required />
            </label>
          )}
          {registrationStep === "details" && mode === "up" && (
            <label className="auth-field">
              <span>{t("Username")}</span>
              <input className="input" type="text" autoComplete="username" placeholder={t("How should we call you?")}
                value={username} onChange={(event) => setUsername(event.target.value)} required />
            </label>
          )}
          {registrationStep === "details" && (
            <label className="auth-field">
              <span>{t("Password")}</span>
              <input className="input" type="password" autoComplete={mode === "in" ? "current-password" : "new-password"}
                placeholder={t("At least 6 characters")} value={password}
                onChange={(event) => setPassword(event.target.value)} required minLength={6} />
            </label>
          )}
          {registrationStep === "details" && mode === "up" && (
            <label className="auth-field">
              <span>{t("Confirm password")}</span>
              <input className="input" type="password" autoComplete="new-password" placeholder={t("Enter your password again")}
                value={confirm} onChange={(event) => setConfirm(event.target.value)} required minLength={6} />
            </label>
          )}
          {registrationStep === "details" && (
            <button className="btn w-full !rounded-xl !py-3.5" type="submit" disabled={busy} aria-busy={busy}>
              {busy ? t("Please wait…") : mode === "in" ? t("Log In") : t("Create account")}
            </button>
          )}
          {registrationStep === "email-pending" && (
            <div className="space-y-3">
              <button className="btn w-full !rounded-xl !py-3.5" type="button" onClick={resendConfirmationEmail} disabled={busy}>
                {busy ? t("Please wait…") : t("Resend confirmation email")}
              </button>
              <button className="auth-secondary-button" type="button" onClick={() => switchMode("in")} disabled={busy}>
                {t("Back to Log In")}
              </button>
            </div>
          )}
          {msg && <p role="status" className="auth-message">{msg}</p>}
        </form>
        {registrationStep === "details" && (
          <p className="mt-6 text-center text-xs text-white/45">
            {mode === "in" ? t("New to MIRA?") : t("Already have an account?")}{" "}
            <button type="button" className="font-semibold text-mira-blue-light hover:text-white"
              onClick={() => switchMode(mode === "in" ? "up" : "in")}>
              {mode === "in" ? t("Create account") : t("Log in")}
            </button>
          </p>
        )}
      </section>
    </div>
  );
}
