import React, { useEffect, useState } from 'react';
import { apiRequest } from '../api/client';

export default function MonitoringPage() {
  const [metrics, setMetrics] = useState(null);
  const [logs, setLogs] = useState([]);
  const [level, setLevel] = useState('');

  const load = async () => {
    const q = level ? `?level=${level}&limit=50` : '?limit=50';
    const [m, l] = await Promise.all([
      apiRequest('/browsers/resources'),
      apiRequest(`/browsers/logs${q}`),
    ]);
    setMetrics(m);
    setLogs(l);
  };

  useEffect(() => {
    load();
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, [level]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold">Live Monitoring</h1>
          <p className="text-xs text-slate-400">Real-time OS process metrics, gateway health, and structured logs</p>
        </div>
        <select
          value={level}
          onChange={(e) => setLevel(e.target.value)}
          className="bg-surface border border-border rounded-lg px-3 py-2 text-xs text-slate-200"
        >
          <option value="">All Levels</option>
          <option value="INFO">INFO</option>
          <option value="WARNING">WARNING</option>
          <option value="ERROR">ERROR</option>
          <option value="CRITICAL">CRITICAL</option>
        </select>
      </div>

      {metrics && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
          <div className="bg-surface border border-border rounded-xl p-4">
            <p className="text-slate-400">CPU Usage</p>
            <p className="text-xl font-bold mt-1">{metrics.cpu_percent}%</p>
          </div>
          <div className="bg-surface border border-border rounded-xl p-4">
            <p className="text-slate-400">RAM Usage</p>
            <p className="text-xl font-bold mt-1">{metrics.ram_mb} / {metrics.ram_limit_mb} MB</p>
          </div>
          <div className="bg-surface border border-border rounded-xl p-4">
            <p className="text-slate-400">Chromium / Gateway</p>
            <p className="text-sm font-semibold mt-2">
              {metrics.chromium_healthy ? 'CDP OK' : 'CDP Down'} •{' '}
              {metrics.remote_gateway_healthy ? 'VNC OK' : 'VNC Down'}
            </p>
          </div>
          <div className="bg-surface border border-border rounded-xl p-4">
            <p className="text-slate-400">Active Viewers</p>
            <p className="text-xl font-bold mt-1">{metrics.active_connections}</p>
          </div>
        </div>
      )}

      <div className="bg-surface border border-border rounded-xl p-5">
        <h2 className="text-sm font-semibold mb-3">Event &amp; Recovery Logs</h2>
        <div className="space-y-2 max-h-[460px] overflow-y-auto font-mono text-xs">
          {logs.map((l) => (
            <div key={l.id} className="p-2.5 rounded-lg bg-canvas border border-border flex items-start justify-between gap-3">
              <div>
                <span
                  className={`inline-block px-1.5 py-0.5 rounded text-[10px] mr-2 ${
                    l.level === 'CRITICAL' || l.level === 'ERROR'
                      ? 'bg-rose-500/20 text-rose-300'
                      : l.level === 'WARNING'
                      ? 'bg-amber-500/20 text-amber-300'
                      : 'bg-indigo-500/20 text-indigo-300'
                  }`}
                >
                  {l.level}
                </span>
                <span className="text-slate-300 font-semibold mr-2">{l.event_type}</span>
                <span className="text-slate-400">{l.message}</span>
              </div>
              <span className="text-slate-500 text-[10px] shrink-0">
                {new Date(l.created_at).toLocaleString()}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
