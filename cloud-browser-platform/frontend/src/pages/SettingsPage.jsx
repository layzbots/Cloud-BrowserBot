import React, { useEffect, useState } from 'react';
import { ShieldOff } from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';

export default function SettingsPage() {
  const { user, refreshUser } = useAuth();
  const [tokens, setTokens] = useState([]);
  const [autoBackup, setAutoBackup] = useState(user?.auto_backup_enabled ?? true);
  const [lastTabPolicy, setLastTabPolicy] = useState(user?.last_tab_policy ?? 'block');
  const [maxTabs, setMaxTabs] = useState(user?.max_tabs ?? 20);
  const [savedMsg, setSavedMsg] = useState('');

  const loadTokens = async () => {
    const data = await apiRequest('/browsers/tokens');
    setTokens(data);
  };

  useEffect(() => {
    loadTokens();
  }, []);

  const saveSettings = async (e) => {
    e.preventDefault();
    setSavedMsg('');
    await apiRequest('/browsers/settings', {
      method: 'PATCH',
      body: JSON.stringify({
        auto_backup_enabled: autoBackup,
        last_tab_policy: lastTabPolicy,
        max_tabs: Number(maxTabs),
      }),
    });
    await refreshUser();
    setSavedMsg('Preferences saved.');
  };

  const revokeToken = async (tokenId) => {
    await apiRequest(`/browsers/tokens/${tokenId}/revoke`, { method: 'POST' });
    await loadTokens();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold">Settings &amp; Access Security</h1>
        <p className="text-xs text-slate-400">Manage browser preferences and active private access tokens</p>
      </div>

      <form onSubmit={saveSettings} className="bg-surface border border-border rounded-xl p-5 space-y-4">
        <h2 className="text-sm font-semibold">Browser &amp; Backup Preferences</h2>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
          <label className="flex items-center justify-between p-3 rounded-lg bg-canvas border border-border">
            <span>Auto-backup before destructive actions</span>
            <input
              type="checkbox"
              checked={autoBackup}
              onChange={(e) => setAutoBackup(e.target.checked)}
              className="accent-indigo-500"
            />
          </label>

          <label className="flex items-center justify-between p-3 rounded-lg bg-canvas border border-border">
            <span>Last tab close policy</span>
            <select
              value={lastTabPolicy}
              onChange={(e) => setLastTabPolicy(e.target.value)}
              className="bg-surface border border-border rounded px-2 py-1"
            >
              <option value="block">Block closing last tab</option>
              <option value="allow">Allow closing last tab</option>
            </select>
          </label>

          <label className="flex items-center justify-between p-3 rounded-lg bg-canvas border border-border">
            <span>Preferred Max Tabs (up to 50)</span>
            <input
              type="number"
              min={1}
              max={50}
              value={maxTabs}
              onChange={(e) => setMaxTabs(e.target.value)}
              className="w-20 bg-surface border border-border rounded px-2 py-1 text-right"
            />
          </label>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="submit"
            className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white"
          >
            Save Preferences
          </button>
          {savedMsg && <span className="text-xs text-emerald-400">{savedMsg}</span>}
        </div>
      </form>

      <div className="bg-surface border border-border rounded-xl p-5">
        <h2 className="text-sm font-semibold mb-3">Private Access Sessions</h2>
        {tokens.length === 0 ? (
          <p className="text-xs text-slate-400">No access tokens generated yet.</p>
        ) : (
          <div className="divide-y divide-border text-xs">
            {tokens.map((t) => (
              <div key={t.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="font-mono">{t.id}</p>
                  <p className="text-slate-400">
                    Active viewers: {t.active_connections} • Expires: {new Date(t.expires_at).toLocaleString()}
                  </p>
                </div>
                {t.revoked ? (
                  <span className="px-2.5 py-1 rounded-full bg-rose-500/15 text-rose-300">Revoked</span>
                ) : (
                  <button
                    onClick={() => revokeToken(t.id)}
                    className="px-3 py-1.5 rounded-lg bg-panel border border-border hover:bg-rose-500/15 hover:text-rose-300 flex items-center gap-1.5"
                  >
                    <ShieldOff className="w-3.5 h-3.5" /> Revoke
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
