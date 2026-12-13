import React, { useEffect, useState } from 'react';
import { Activity, Cpu, ExternalLink, HardDrive, Layers, Puzzle, RefreshCw } from 'lucide-react';
import { apiRequest } from '../api/client';

function formatUptime(sec) {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export default function OverviewPage() {
  const [status, setStatus] = useState(null);
  const [resources, setResources] = useState(null);
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    try {
      const [st, res, lg] = await Promise.all([
        apiRequest('/browsers/status'),
        apiRequest('/browsers/resources'),
        apiRequest('/browsers/logs?limit=8'),
      ]);
      setStatus(st);
      setResources(res);
      setLogs(lg);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    const id = setInterval(load, 8000);
    return () => clearInterval(id);
  }, []);

  const handleOpen = async () => {
    const res = await apiRequest('/browsers/open', { method: 'POST' });
    window.open(res.access_url, '_blank', 'noopener,noreferrer');
  };

  if (loading) return <div className="text-sm text-slate-400">Loading overview...</div>;

  const isOnline = status?.state === 'ONLINE';

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold">Overview</h1>
          <p className="text-xs text-slate-400">
            Browser ID: <span className="text-slate-200 font-mono">{status?.browser_id}</span>
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={load}
            className="px-3 py-2 rounded-lg bg-panel border border-border text-xs text-slate-200 hover:bg-slate-800 flex items-center gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Refresh
          </button>
          {isOnline && (
            <button
              onClick={handleOpen}
              className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white flex items-center gap-1.5"
            >
              <ExternalLink className="w-3.5 h-3.5" /> Open Browser
            </button>
          )}
        </div>
      </div>

      {/* KPI Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-surface border border-border rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400 mb-2">
            <span>Status</span>
            <span
              className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                isOnline ? 'bg-emerald-500/15 text-emerald-400' : 'bg-slate-700/40 text-slate-300'
              }`}
            >
              {status?.state}
            </span>
          </div>
          <p className="text-2xl font-bold font-mono">{formatUptime(status?.uptime_seconds || 0)}</p>
          <p className="text-[11px] text-slate-400 mt-1">Session Uptime</p>
        </div>

        <div className="bg-surface border border-border rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400 mb-2">
            <span>Tabs &amp; Extensions</span>
            <Layers className="w-4 h-4 text-indigo-400" />
          </div>
          <p className="text-2xl font-bold">
            {status?.open_tabs_count || 0}{' '}
            <span className="text-sm font-normal text-slate-400">tabs</span>
          </p>
          <p className="text-[11px] text-slate-400 mt-1 flex items-center gap-1">
            <Puzzle className="w-3 h-3" /> {status?.extensions_count || 0} extensions installed
          </p>
        </div>

        <div className="bg-surface border border-border rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400 mb-2">
            <span>CPU &amp; RAM</span>
            <Cpu className="w-4 h-4 text-sky-400" />
          </div>
          <p className="text-2xl font-bold">{resources?.ram_mb || 0} MB</p>
          <p className="text-[11px] text-slate-400 mt-1">
            CPU: {resources?.cpu_percent || 0}% • Limit: {resources?.ram_limit_mb} MB
          </p>
        </div>

        <div className="bg-surface border border-border rounded-xl p-4">
          <div className="flex items-center justify-between text-xs text-slate-400 mb-2">
            <span>Profile Storage</span>
            <HardDrive className="w-4 h-4 text-amber-400" />
          </div>
          <p className="text-2xl font-bold">
            {((resources?.profile_storage_mb || 0) + (resources?.extension_storage_mb || 0)).toFixed(1)} MB
          </p>
          <p className="text-[11px] text-slate-400 mt-1">
            Volume usage: {resources?.volume_used_percent || 0}%
          </p>
        </div>
      </div>

      {/* Recent Activity */}
      <div className="bg-surface border border-border rounded-xl p-5">
        <div className="flex items-center gap-2 mb-4">
          <Activity className="w-4 h-4 text-indigo-400" />
          <h2 className="text-sm font-semibold">Recent Browser Activity</h2>
        </div>
        {logs.length === 0 ? (
          <p className="text-xs text-slate-400">No activity recorded yet.</p>
        ) : (
          <div className="divide-y divide-border">
            {logs.map((l) => (
              <div key={l.id} className="py-2.5 flex items-center justify-between gap-4 text-xs">
                <div className="min-w-0">
                  <span className="font-mono text-[11px] px-1.5 py-0.5 rounded bg-panel text-indigo-300 mr-2">
                    {l.event_type}
                  </span>
                  <span className="text-slate-200">{l.message}</span>
                </div>
                <span className="text-slate-500 shrink-0 text-[11px]">
                  {new Date(l.created_at).toLocaleTimeString()}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
