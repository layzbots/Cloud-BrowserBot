import React, { useEffect } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useNavigate, useSearchParams } from 'react-router-dom';
import { setStoredToken } from './api/client';
import Layout from './components/Layout';
import { AuthProvider, useAuth } from './context/AuthContext';
import BrowserPage from './pages/BrowserPage';
import ExtensionsPage from './pages/ExtensionsPage';
import LoginPage from './pages/LoginPage';
import MonitoringPage from './pages/MonitoringPage';
import OverviewPage from './pages/OverviewPage';
import ProfilePage from './pages/ProfilePage';
import RemoteSessionPage from './pages/RemoteSessionPage';
import SettingsPage from './pages/SettingsPage';
import TabsPage from './pages/TabsPage';

function OAuthCallback() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const { refreshUser } = useAuth();

  useEffect(() => {
    const token = params.get('token');
    if (token) {
      setStoredToken(token);
      refreshUser().then(() => navigate('/', { replace: true }));
    } else {
      navigate('/login', { replace: true });
    }
  }, []);

  return <div className="min-h-screen bg-canvas flex items-center justify-center text-sm text-slate-400">Completing Discord sign-in...</div>;
}

function ProtectedRoute({ children }) {
  const { user, loading } = useAuth();
  if (loading) return <div className="min-h-screen bg-canvas flex items-center justify-center text-sm text-slate-400">Loading...</div>;
  if (!user) return <Navigate to="/login" replace />;
  return children;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/auth/callback" element={<OAuthCallback />} />
          <Route path="/session/:token" element={<RemoteSessionPage />} />

          <Route
            path="/"
            element={
              <ProtectedRoute>
                <Layout />
              </ProtectedRoute>
            }
          >
            <Route index element={<OverviewPage />} />
            <Route path="browser" element={<BrowserPage />} />
            <Route path="tabs" element={<TabsPage />} />
            <Route path="extensions" element={<ExtensionsPage />} />
            <Route path="profile" element={<ProfilePage />} />
            <Route path="monitoring" element={<MonitoringPage />} />
            <Route path="settings" element={<SettingsPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
