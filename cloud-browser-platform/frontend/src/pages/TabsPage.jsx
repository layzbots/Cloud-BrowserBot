import React, { useEffect, useState } from 'react';
import { ArrowLeft, ArrowRight, Globe, Plus, RefreshCw, X } from 'lucide-react';
import { apiRequest } from '../api/client';

export default function TabsPage() {
  const [tabs, setTabs] = useState([]);
  const [navUrl, setNavUrl] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setError('');
    try {
      const data = await apiRequest('/tabs');
      setTabs(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const createTab = async () => {
    try {
      await apiRequest('/tabs/new', { method: 'POST', body: JSON.stringify({ url: navUrl || null }) });
      setNavUrl('');
      await load();
    } catch (err) {
      setError(err.message);
    }
  };

  const navigateActive = async (e) => {
    e.preventDefault();
    if (!navUrl) return;
    try {
      await apiRequest('/tabs/navigate', {
        method: 'POST',
        body: JSON.stringify({ url: navUrl, new_tab: false }),
      });
      setNavUrl('');
      await load();
    } catch (err) {
      setError(err.message);
    }
  };

  const switchTab = async (tabId) => {
    await apiRequest(`/tabs/${tabId}/switch`, { method: 'POST' });
    await load();
  };

  const closeTab = async (tabId) => {
    try {
      await apiRequest(`/tabs/${tabId}/close`, { method: 'POST' });
      await load();
    } catch (err) {
      setError(err.message);
    }
  };

  const tabAction = async (tabId, action) => {
    await apiRequest(`/tabs/${tabId}/action`, {
      method: 'POST',
      body: JSON.stringify({ action }),
    });
    await load();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold">Tabs</h1>
          <p className="text-xs text-slate-400">Real-time Chromium pages synchronized via Playwright CDP</p>
        </div>
        <button
          onClick={load}
          className="px-3 py-2 rounded-lg bg-panel border border-border text-xs text-slate-200 hover:bg-slate-800 flex items-center gap-1.5"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Sync Tabs
        </button>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">
          {error}
        </div>
      )}

      <form onSubmit={navigateActive} className="flex gap-2">
        <input
          type="text"
          value={navUrl}
          onChange={(e) => setNavUrl(e.target.value)}
          placeholder="Enter URL (e.g. https://github.com)..."
          className="flex-1 bg-surface border border-border rounded-xl px-4 py-2.5 text-sm text-white focus:outline-none focus:border-indigo-500"
        />
        <button
          type="submit"
          className="px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white"
        >
          Navigate
        </button>
        <button
          type="button"
          onClick={createTab}
          className="px-4 py-2.5 rounded-xl bg-panel border border-border hover:bg-slate-800 text-xs font-medium text-slate-100 flex items-center gap-1.5"
        >
          <Plus className="w-4 h-4" /> New Tab
        </button>
      </form>

      {loading ? (
        <div className="text-sm text-slate-400">Loading tabs...</div>
      ) : (
        <div className="space-y-2.5">
          {tabs.map((t) => (
            <div
              key={t.tab_id}
              className={`bg-surface border rounded-xl p-4 flex flex-wrap items-center justify-between gap-4 ${
                t.active ? 'border-indigo-500/50' : 'border-border'
              }`}
            >
              <div className="flex items-center gap-3 min-w-0 flex-1 cursor-pointer" onClick={() => switchTab(t.tab_id)}>
                <Globe className={`w-4 h-4 shrink-0 ${t.active ? 'text-indigo-400' : 'text-slate-500'}`} />
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="text-sm font-medium truncate">{t.title}</p>
                    {t.active && (
                      <span className="px-2 py-0.5 rounded-full text-[10px] bg-indigo-500/20 text-indigo-300">
                        Active
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-400 truncate">{t.url}</p>
                </div>
              </div>

              <div className="flex items-center gap-1.5">
                <button
                  onClick={() => tabAction(t.tab_id, 'back')}
                  className="p-2 rounded-lg bg-panel hover:bg-slate-800 text-slate-300"
                  title="Back"
                >
                  <ArrowLeft className="w-3.5 h-3.5" />
                </button>
                <button
                  onClick={() => tabAction(t.tab_id, 'forward')}
                  className="p-2 rounded-lg bg-panel hover:bg-slate-800 text-slate-300"
                  title="Forward"
                >
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
                <button
                  onClick={() => tabAction(t.tab_id, 'reload')}
                  className="p-2 rounded-lg bg-panel hover:bg-slate-800 text-slate-300"
                  title="Reload"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                </button>
                <button
                  onClick={() => closeTab(t.tab_id)}
                  className="p-2 rounded-lg bg-panel hover:bg-rose-500/20 text-slate-300 hover:text-rose-400"
                  title="Close Tab"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
