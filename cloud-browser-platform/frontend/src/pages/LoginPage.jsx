import React, { useState } from 'react';
import { Chrome, ShieldCheck } from 'lucide-react';
import { apiRequest } from '../api/client';

export default function LoginPage() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const handleDiscordLogin = async () => {
    setLoading(true);
    setError('');
    try {
      const data = await apiRequest('/auth/discord/login');
      window.location.href = data.url;
    } catch (err) {
      setError(err.message);
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-canvas flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-surface border border-border rounded-2xl p-8 shadow-2xl">
        <div className="w-12 h-12 rounded-xl bg-indigo-500/20 border border-indigo-500/40 flex items-center justify-center text-indigo-400 mb-6">
          <Chrome className="w-7 h-7" />
        </div>
        <h1 className="text-2xl font-bold tracking-tight mb-2">Cloud Browser Platform</h1>
        <p className="text-sm text-slate-400 mb-6">
          Sign in with Discord to manage your dedicated 24/7 Chromium instance, persistent profile,
          tabs, and extensions.
        </p>

        {error && (
          <div className="mb-4 p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">
            {error}
          </div>
        )}

        <button
          onClick={handleDiscordLogin}
          disabled={loading}
          className="w-full py-3 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 font-medium text-sm text-white transition flex items-center justify-center gap-2"
        >
          {loading ? 'Redirecting to Discord...' : 'Continue with Discord'}
        </button>

        <div className="mt-6 pt-5 border-t border-border flex items-center gap-2 text-xs text-slate-400">
          <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
          <span>Isolated per-user Chromium &amp; authenticated WebSocket streaming</span>
        </div>
      </div>
    </div>
  );
}
