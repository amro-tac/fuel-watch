import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { AuthUser } from "../lib/auth";
import { isAuthenticated, setToken, setUser } from "../lib/auth";
import { useLanguage } from "../lib/LanguageContext";
import { Button, Field, inputDark } from "../components/Field";

export default function LoginPage() {
  const navigate = useNavigate();
  const { t, lang, toggle } = useLanguage();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (isAuthenticated()) return <Navigate to="/" replace />;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.post<{ access_token: string; user: AuthUser }>("/auth/login", {
        email,
        password,
      });
      setToken(res.access_token);
      setUser(res.user);
      navigate("/");
    } catch {
      setError(t.loginError);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[var(--asphalt)] px-6">
      <div className="w-full max-w-sm">
        <div className="mb-7">
          <div className="flex items-center gap-2">
            <span className="pilot-lamp pilot-lamp--live" />
            <h1 className="text-2xl font-semibold tracking-tight text-white">{t.brand}</h1>
          </div>
          <p className="mt-1 text-sm text-neutral-500">{t.loginSubtitle}</p>
        </div>

        <form
          onSubmit={submit}
          className="space-y-4 rounded-xl border border-neutral-800 bg-[var(--asphalt-soft)] p-6"
        >
          <Field label={t.emailLabel}>
            <input
              type="email"
              required
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder={t.emailPlaceholder}
              className={inputDark}
            />
          </Field>
          <Field label={t.passwordLabel}>
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={inputDark}
            />
          </Field>

          {error && (
            <p className="text-xs" style={{ color: "var(--flag-review)" }}>
              {error}
            </p>
          )}

          <Button type="submit" disabled={busy} className="w-full">
            {busy ? t.signingIn : t.signIn}
          </Button>
        </form>

        <button
          onClick={toggle}
          lang={lang === "ar" ? "en" : "ar"}
          className="mt-4 w-full text-center text-xs text-neutral-600 transition-colors hover:text-neutral-400"
        >
          {t.langToggle}
        </button>
      </div>
    </div>
  );
}
