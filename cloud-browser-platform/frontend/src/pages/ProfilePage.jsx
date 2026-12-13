import React, { useEffect, useState } from 'react';
import { Archive, RotateCcw, Trash2 } from 'lucide-react';
import { apiRequest } from '../api/client';

export default function ProfilePage() {
  const [info, setInfo] = useState(null);
  const [backups, setBackups] = useState([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');

  const load = async () => {
    const [inf, bkp] = await Promise.all([
      apiRequest('/profile/info'),
      apiRequest('/profile/backups'),
    ]);
    setInfo(inf);
    setBackups(bkp);
  };

  useEffect(() => {
    load();
  }, []);

  const createBackup = async () => {
    setBusy(true);
    setMsg('');
    try {
      const b = await apiRequest('/profile/backup', { method: 'POST' });
      setMsg(`Created backup ${b.id}`);
      await load();
    } finally {
      setBusy(false);
    }
  };

  const restoreBackup = async (backupId) => {
    if (!window.confirm(`Restore profile from ${backupId}? A recovery point will be created first.`)) return;
    setBusy(true);
    try {
      await apiRequest('/profile/restore', {
        method: 'POST',
        body: JSON.stringify({ backup_id: backupId }),
      });
      setMsg(`Restored profile from ${backupId}`);
      await load();
    } finally {
      setBusy(false);
    }
  };

  const resetProfile = async () => {
    if (!window.confirm('WARNING: Resetting your profile deletes all cookies, logins, and history. Continue?')) return;
    setBusy(true);
    try {
      await apiRequest('/profile/reset', {
        method: 'POST',
        body: JSON.stringify({ confirm: true }),
      });
      setMsg('Profile reset complete.');
      await load();
    } finally {
      setBusy(false);
    }
  };

  if (!info) return <div className="text-sm text-slate-400">Loading profile...</div>;

  const usedMb = (info.storage_used_bytes / (1024 * 1024)).toFixed(2);
  const limitMb = (info.storage_limit_bytes / (1024 * 1024)).toFixed(0);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold">Persistent Profile</h1>
          <p className="text-xs text-slate-400">Profile ID: {info.profile_id}</p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={createBackup}
            disabled={busy}
            className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-medium text-white flex items-center gap-1.5"
          >
            <Archive className="w-4 h-4" /> Create Backup
          </button>
          <button
            onClick={resetProfile}
            disabled={busy}
            className="px-4 py-2 rounded-xl bg-rose-600/80 hover:bg-rose-600 disabled:opacity-50 text-xs font-medium text-white flex items-center gap-1.5"
          >
            <Trash2 className="w-4 h-4" /> Reset Profile
          </button>
        </div>
      </div>

      {msg && (
        <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs">
          {msg}
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="bg-surface border border-border rounded-xl p-4">
          <p className="text-xs text-slate-400">Storage Used</p>
          <p className="text-xl font-bold mt-1">{usedMb} / {limitMb} MB</p>
        </div>
        <div className="bg-surface border border-border rounded-xl p-4">
          <p className="text-xs text-slate-400">Profile Health</p>
          <p className="text-xl font-bold mt-1">{info.profile_health}</p>
        </div>
        <div className="bg-surface border border-border rounded-xl p-4">
          <p className="text-xs text-slate-400">Backups Stored</p>
          <p className="text-xl font-bold mt-1">{info.backup_count}</p>
        </div>
      </div>

      <div className="bg-surface border border-border rounded-xl p-5">
        <h2 className="text-sm font-semibold mb-3">Backup History</h2>
        {backups.length === 0 ? (
          <p className="text-xs text-slate-400">No backups created yet.</p>
        ) : (
          <div className="divide-y divide-border">
            {backups.map((b) => (
              <div key={b.id} className="py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
                <div>
                  <p className="font-mono font-medium">{b.filename}</p>
                  <p className="text-slate-400">
                    {(b.size_bytes / (1024 * 1024)).toFixed(2)} MB • SHA-256: {b.sha256.slice(0, 12)}...
                  </p>
                </div>
                <button
                  onClick={() => restoreBackup(b.id)}
                  disabled={busy}
                  className="px-3 py-1.5 rounded-lg bg-panel border border-border hover:bg-slate-800 flex items-center gap-1.5"
                >
                  <RotateCcw className="w-3.5 h-3.5" /> Restore
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
