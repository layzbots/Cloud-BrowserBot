import React, { useEffect, useState } from 'react';
import { ExternalLink, Play, RotateCw, ShieldCheck, Square } from 'lucide-react';
import { apiRequest } from '../api/client';

export default function BrowserPage() {
  const [status, setStatus] = useState(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  const load = async () => {
    const data = await apiRequest('/browsers/status');
    setStatus(data);
  };

  useEffect(() => {
    load();
  }, []);

  const runAction = async (action, endpoint) => {
    setBusy(action);
    setError('');
    try {
      const data = await apiRequest(endpoint, { method: 'POST' });
      setStatus(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy('');
    }
  };

  const handleOpen = async () => {
    setBusy('open');
    setError('');
    try {
      const res = await apiRequest('/browsers/open', { method: 'POST' });
      window.open(res.access_url, '_blank', 'noopener,noreferrer');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy('');
    }
  };

  if (!status) return <div className="text-sm text-slate-400">Loading browser state...</div>;

  const isOnline = status.state === 'ONLINE';

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold">Browser Control</h1>
        <p className="text-xs text-slate-400">Manage your dedicated 24/7 Chromium instance on Railway</p>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">
          {error}
        </div>
      )}

      <div className="bg-surface border border-border rounded-xl p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-xs text-slate-400">Instance ID</p>
            <p className="text-lg font-bold font-mono">{status.browser_id}</p>
          </div>
          <span
            className={`px-3 py-1 rounded-full text-xs font-semibold ${
              isOnline ? 'bg-emerald-500/15 text-emerald-400' : 'bg-slate-700/40 text-slate-300'
            }`}
          >
            {status.state}
          </span>
        </div>

        <div className="flex flex-wrap gap-3">
          <button
            onClick={() => runAction('start', '/browsers/start')}
            disabled={isOnline || !!busy}
            className="px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-xs font-medium text-white flex items-center gap-2"
          >
            <Play className="w-4 h-4" /> {busy === 'start' ? 'Starting...' : 'Start Browser'}
          </button>

          <button
            onClick={() => runAction('stop', '/browsers/stop')}
            disabled={!isOnline || !!busy}
            className="px-4 py-2.5 rounded-xl bg-rose-600/80 hover:bg-rose-600 disabled:opacity-40 text-xs font-medium text-white flex items-center gap-2"
          >
            <Square className="w-4 h-4" /> {busy === 'stop' ? 'Stopping...' : 'Stop Browser'}
          </button>

          <button
            onClick={() => runAction('restart', '/browsers/restart')}
            disabled={!!busy}
            className="px-4 py-2.5 rounded-xl bg-panel border border-border hover:bg-slate-800 disabled:opacity-40 text-xs font-medium text-slate-100 flex items-center gap-2"
          >
            <RotateCw className="w-4 h-4" /> {busy === 'restart' ? 'Restarting...' : 'Restart'}
          </button>

          <button
            onClick={handleOpen}
            disabled={!isOnline || !!busy}
            className="px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-xs font-medium text-white flex items-center gap-2"
          >
            <ExternalLink className="w-4 h-4" /> Open Interactive Browser
          </button>
        </div>

        <div className="pt-4 border-t border-border grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
          <div>
            <p className="text-slate-400 mb-1">Chromium CDP Health</p>
            <p className="font-medium flex items-center gap-1.5">
              <ShieldCheck className={`w-4 h-4 ${status.chromium_healthy ? 'text-emerald-400' : 'text-slate-500'}`} />
              {status.chromium_healthy ? 'Healthy' : 'Offline'}
            </p>
          </div>
          <div>
            <p className="text-slate-400 mb-1">Remote Gateway Health</p>
            <p className="font-medium flex items-center gap-1.5">
              <ShieldCheck className={`w-4 h-4 ${status.remote_access_healthy ? 'text-emerald-400' : 'text-slate-500'}`} />
              {status.remote_access_healthy ? 'Connected' : 'Offline'}
            </p>
          </div>
          <div>
            <p className="text-slate-400 mb-1">Profile Path</p>
            <p className="font-mono text-[11px] truncate text-slate-300">{status.profile_dir}</p>
          </div>
        </div>
      </div>
    </div>
  );
}
