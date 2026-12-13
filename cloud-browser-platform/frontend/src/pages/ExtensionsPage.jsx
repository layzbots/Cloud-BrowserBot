import React, { useEffect, useState } from 'react';
import { Puzzle, Trash2, UploadCloud } from 'lucide-react';
import { apiRequest, uploadWithProgress } from '../api/client';

export default function ExtensionsPage() {
  const [extensions, setExtensions] = useState([]);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState(null);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const load = async () => {
    const data = await apiRequest('/extensions');
    setExtensions(data);
  };

  useEffect(() => {
    load();
  }, []);

  const handleFile = async (file) => {
    if (!file) return;
    setError('');
    setMessage('');
    setProgress(0);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await uploadWithProgress('/extensions/upload', fd, setProgress);
      setMessage(
        `Installed ${res.name} v${res.version} (MV${res.manifest_version}).` +
          (res.restart_required ? ' Restart your browser to load it into Chromium.' : '')
      );
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setProgress(null);
    }
  };

  const toggleExtension = async (ext) => {
    setError('');
    setMessage('');
    const action = ext.enabled ? 'disable' : 'enable';
    const res = await apiRequest(`/extensions/${ext.id}/${action}`, { method: 'POST' });
    if (res.restart_required) {
      setMessage(`${res.name} ${action}d. Restart your browser to apply changes.`);
    }
    await load();
  };

  const removeExtension = async (extId) => {
    const res = await apiRequest(`/extensions/${extId}`, { method: 'DELETE' });
    if (res.restart_required) {
      setMessage('Extension removed. Restart your browser to unload it.');
    }
    await load();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold">Extensions</h1>
        <p className="text-xs text-slate-400">
          Upload validated Chrome extension ZIP packages into your isolated profile
        </p>
      </div>

      {/* Drag and Drop Upload */}
      <label
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFile(e.dataTransfer.files?.[0]);
        }}
        className={`block border-2 border-dashed rounded-2xl p-8 text-center cursor-pointer transition ${
          dragging ? 'border-indigo-400 bg-indigo-500/10' : 'border-border bg-surface hover:border-slate-600'
        }`}
      >
        <input
          type="file"
          accept=".zip"
          className="hidden"
          onChange={(e) => handleFile(e.target.files?.[0])}
        />
        <UploadCloud className="w-8 h-8 text-indigo-400 mx-auto mb-2" />
        <p className="text-sm font-medium">Drag &amp; drop extension .zip here, or click to browse</p>
        <p className="text-xs text-slate-400 mt-1">
          Manifest V2 &amp; V3 supported • Permissions &amp; ZIP integrity validated automatically
        </p>
        {progress !== null && (
          <div className="mt-4 max-w-xs mx-auto">
            <div className="h-2 bg-panel rounded-full overflow-hidden">
              <div className="h-full bg-indigo-500 transition-all" style={{ width: `${progress}%` }} />
            </div>
            <p className="text-[11px] text-slate-400 mt-1">Uploading &amp; validating ({progress}%)...</p>
          </div>
        )}
      </label>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs">
          {error}
        </div>
      )}
      {message && (
        <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs">
          {message}
        </div>
      )}

      {/* Extension Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {extensions.map((ext) => (
          <div key={ext.id} className="bg-surface border border-border rounded-xl p-5 flex flex-col justify-between gap-4">
            <div>
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 rounded-xl bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center text-indigo-400">
                    <Puzzle className="w-5 h-5" />
                  </div>
                  <div>
                    <h3 className="text-sm font-semibold">{ext.name}</h3>
                    <p className="text-xs text-slate-400">
                      v{ext.version} • MV{ext.manifest_version} • {ext.compatibility_state}
                    </p>
                  </div>
                </div>
                <span
                  className={`px-2 py-0.5 rounded-full text-[11px] ${
                    ext.enabled ? 'bg-emerald-500/15 text-emerald-400' : 'bg-slate-700/40 text-slate-400'
                  }`}
                >
                  {ext.enabled ? 'Enabled' : 'Disabled'}
                </span>
              </div>
              <p className="mt-3 text-xs text-slate-400">
                Permissions: {(ext.permissions || []).join(', ') || 'None'}
              </p>
            </div>

            <div className="flex items-center justify-between pt-3 border-t border-border">
              <button
                onClick={() => toggleExtension(ext)}
                className="px-3 py-1.5 rounded-lg bg-panel hover:bg-slate-800 border border-border text-xs text-slate-200"
              >
                {ext.enabled ? 'Disable' : 'Enable'}
              </button>
              <button
                onClick={() => removeExtension(ext.id)}
                className="p-2 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-rose-500/10"
                title="Remove extension"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
