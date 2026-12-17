import { useState, type FormEvent } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { Activity, AlertTriangle, Loader2, LogIn } from 'lucide-react';
import { LoadingState } from '../components/ui/Badges';
import { useAuth } from '../hooks/useAuth';

export function LoginPage() {
  const { session, loading, isConfigured, authError, signIn, clearAuthError } =
    useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [localError, setLocalError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (loading) {
    return (
      <div className="min-h-screen bg-[#070d1a] flex items-center justify-center p-6">
        <div className="w-full max-w-md">
          <LoadingState message="Checking authentication session..." />
        </div>
      </div>
    );
  }

  if (session) {
    const target =
      (location.state as { from?: { pathname?: string } } | null)?.from
        ?.pathname || '/';
    return <Navigate to={target} replace />;
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setLocalError(null);
    clearAuthError();

    if (!email.trim() || !password) {
      setLocalError('Please enter both email and password.');
      return;
    }

    setSubmitting(true);
    const { error } = await signIn(email.trim(), password);
    setSubmitting(false);

    if (!error) {
      const target =
        (location.state as { from?: { pathname?: string } } | null)?.from
          ?.pathname || '/';
      navigate(target, { replace: true });
    }
  };

  const displayError = localError || authError;

  return (
    <div className="min-h-screen bg-[#070d1a] text-slate-100 flex items-center justify-center p-4">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center space-y-2">
          <div className="h-11 w-11 rounded-xl bg-blue-500/15 border border-blue-400/30 flex items-center justify-center text-blue-400 mx-auto">
            <Activity className="h-6 w-6" />
          </div>
          <h1 className="text-xl font-bold text-white tracking-tight">
            IncidentMind AI
          </h1>
          <p className="text-xs text-slate-400">
            Sign in with Supabase Auth to access the Enterprise SRE Console
          </p>
        </div>

        {!isConfigured && (
          <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-amber-200 flex items-start gap-3">
            <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold">Supabase Auth Not Configured</p>
              <p className="mt-1 text-amber-200/85">
                Set <code>VITE_SUPABASE_URL</code> and{' '}
                <code>VITE_SUPABASE_ANON_KEY</code> in <code>frontend/.env</code>{' '}
                (or Vercel build env) to enable authentication.
              </p>
            </div>
          </div>
        )}

        {displayError && (
          <div className="rounded-xl border border-red-500/40 bg-red-500/10 p-3.5 text-xs text-red-200 flex items-start gap-2.5">
            <AlertTriangle className="h-4 w-4 text-red-400 shrink-0 mt-0.5" />
            <span>{displayError}</span>
          </div>
        )}

        <form
          onSubmit={(e) => void handleSubmit(e)}
          className="rounded-xl border border-slate-800 bg-[#0b1324] p-6 shadow-2xl shadow-black/40 space-y-4"
        >
          <div>
            <label
              htmlFor="login-email"
              className="block text-xs font-medium text-slate-300 mb-1.5"
            >
              Work Email
            </label>
            <input
              id="login-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="sre@company.com"
              className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-blue-500"
            />
          </div>

          <div>
            <label
              htmlFor="login-password"
              className="block text-xs font-medium text-slate-300 mb-1.5"
            >
              Password
            </label>
            <input
              id="login-password"
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-blue-500"
            />
          </div>

          <button
            type="submit"
            disabled={submitting || !isConfigured}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-semibold bg-blue-600 hover:bg-blue-500 text-white disabled:opacity-50 transition-colors cursor-pointer"
          >
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Signing in...
              </>
            ) : (
              <>
                <LogIn className="h-4 w-4" />
                Sign In
              </>
            )}
          </button>

          <p className="text-center text-xs text-slate-400 pt-1">
            Need an account?{' '}
            <Link to="/register" className="text-blue-400 hover:text-blue-300 font-medium">
              Create account
            </Link>
          </p>
        </form>
      </div>
    </div>
  );
}
