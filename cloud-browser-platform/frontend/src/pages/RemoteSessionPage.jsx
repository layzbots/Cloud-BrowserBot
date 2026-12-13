import React, { useEffect, useRef, useState } from 'react';
import { useParams } from 'react-router-dom';
import RFB from '@novnc/novnc/lib/rfb';
import { Keyboard, Maximize2, Minimize2, RefreshCw, ShieldAlert, Wifi } from 'lucide-react';
import { API_BASE_URL, apiRequest } from '../api/client';

export default function RemoteSessionPage() {
  const { token } = useParams();
  const containerRef = useRef(null);
  const rfbRef = useRef(null);

  const [status, setStatus] = useState('validating'); // validating | connecting | connected | disconnected | error
  const [error, setError] = useState('');
  const [browserId, setBrowserId] = useState('');
  const [fullscreen, setFullscreen] = useState(false);
  const [showMobileInput, setShowMobileInput] = useState(false);
  const [mobileText, setMobileText] = useState('');

  const connectRfb = async () => {
    setStatus('validating');
    setError('');
    try {
      const info = await apiRequest(`/api/sessions/${token}/validate`);
      setBrowserId(info.browser_id);
      setStatus('connecting');

      const wsBase = API_BASE_URL.replace(/^http/, 'ws');
      const wsUrl = `${wsBase}/ws/vnc/${token}`;

      if (rfbRef.current) {
        rfbRef.current.disconnect();
      }

      const rfb = new RFB(containerRef.current, wsUrl);
      rfb.scaleViewport = true;
      rfb.resizeSession = false;
      rfb.showDotCursor = true;

      rfb.addEventListener('connect', () => setStatus('connected'));
      rfb.addEventListener('disconnect', (e) => {
        setStatus('disconnected');
        if (!e.detail?.clean) {
          setError('Connection interrupted. Click Reconnect to resume your 24/7 session.');
        }
      });

      rfbRef.current = rfb;
    } catch (err) {
      setStatus('error');
      setError(err.message);
    }
  };

  useEffect(() => {
    connectRfb();
    return () => {
      if (rfbRef.current) {
        try {
          rfbRef.current.disconnect();
        } catch {}
      }
    };
  }, [token]);

  const toggleFullscreen = () => {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen?.();
      setFullscreen(true);
    } else {
      document.exitFullscreen?.();
      setFullscreen(false);
    }
  };

  const sendMobileText = (e) => {
    e.preventDefault();
    if (!rfbRef.current || !mobileText) return;
    for (const ch of mobileText) {
      const code = ch.charCodeAt(0);
      rfbRef.current.sendKey(code, null, true);
      rfbRef.current.sendKey(code, null, false);
    }
    setMobileText('');
  };

  return (
    <div className="h-screen w-screen bg-black flex flex-col overflow-hidden">
      {/* Top Control Bar */}
      <div className="h-12 px-3 bg-surface border-b border-border flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2.5">
          <span
            className={`w-2.5 h-2.5 rounded-full ${
              status === 'connected'
                ? 'bg-emerald-400'
                : status === 'error'
                ? 'bg-rose-500'
                : 'bg-amber-400 animate-pulse'
            }`}
          />
          <span className="text-xs font-medium text-slate-200">
            {browserId ? `Cloud Browser ${browserId}` : 'Cloud Browser Session'}
          </span>
          <span className="text-[11px] text-slate-400 capitalize hidden sm:inline">
            ({status})
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            onClick={() => setShowMobileInput((v) => !v)}
            className="px-2.5 py-1.5 rounded-lg bg-panel hover:bg-slate-800 text-xs text-slate-200 flex items-center gap-1.5"
            title="Mobile Keyboard Input"
          >
            <Keyboard className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Keyboard</span>
          </button>
          <button
            onClick={connectRfb}
            className="px-2.5 py-1.5 rounded-lg bg-panel hover:bg-slate-800 text-xs text-slate-200 flex items-center gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Reconnect</span>
          </button>
          <button
            onClick={toggleFullscreen}
            className="px-2.5 py-1.5 rounded-lg bg-panel hover:bg-slate-800 text-xs text-slate-200 flex items-center gap-1.5"
          >
            {fullscreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
          </button>
        </div>
      </div>

      {/* Mobile Text Input Bar */}
      {showMobileInput && (
        <form
          onSubmit={sendMobileText}
          className="p-2 bg-panel border-b border-border flex items-center gap-2 shrink-0"
        >
          <input
            type="text"
            value={mobileText}
            onChange={(e) => setMobileText(e.target.value)}
            placeholder="Type text to send to remote Chromium..."
            className="flex-1 bg-canvas border border-border rounded-lg px-3 py-1.5 text-sm text-white focus:outline-none focus:border-indigo-500"
          />
          <button
            type="submit"
            className="px-3 py-1.5 rounded-lg bg-indigo-600 text-xs font-medium text-white"
          >
            Send
          </button>
          <button
            type="button"
            onClick={() => {
              rfbRef.current?.sendKey(0xff0d, 'Enter', true);
              rfbRef.current?.sendKey(0xff0d, 'Enter', false);
            }}
            className="px-3 py-1.5 rounded-lg bg-slate-700 text-xs font-medium text-white"
          >
            Enter
          </button>
        </form>
      )}

      {/* Remote Desktop Canvas */}
      <div className="relative flex-1 bg-black flex items-center justify-center overflow-hidden">
        {status === 'error' && (
          <div className="z-10 max-w-md mx-4 p-6 bg-surface border border-rose-500/40 rounded-2xl text-center">
            <ShieldAlert className="w-10 h-10 text-rose-400 mx-auto mb-3" />
            <h2 className="text-base font-semibold mb-1">Session Unavailable</h2>
            <p className="text-xs text-slate-400 mb-4">{error}</p>
            <button
              onClick={connectRfb}
              className="px-4 py-2 rounded-lg bg-indigo-600 text-xs font-medium text-white"
            >
              Retry Connection
            </button>
          </div>
        )}
        {status === 'disconnected' && !error && (
          <div className="z-10 p-6 bg-surface border border-border rounded-2xl text-center">
            <Wifi className="w-8 h-8 text-amber-400 mx-auto mb-2" />
            <p className="text-sm font-medium mb-3">Disconnected from viewer</p>
            <button
              onClick={connectRfb}
              className="px-4 py-2 rounded-lg bg-indigo-600 text-xs font-medium text-white"
            >
              Reconnect
            </button>
          </div>
        )}
        <div ref={containerRef} className="w-full h-full" />
      </div>
    </div>
  );
}
