import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider } from './auth/AuthContext';
import { I18nProvider } from './i18n/I18nContext';
import { AdminPage } from './pages/AdminPage';
import { HomePage } from './pages/HomePage';
import { LocalSettingsPage } from './pages/LocalSettingsPage';
import { RoomPage } from './pages/RoomPage';

export function App() {
  return (
    <I18nProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/settings" element={<LocalSettingsPage />} />
            <Route path="/admin" element={<AdminPage />} />
            <Route path="/room/:code" element={<RoomPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </I18nProvider>
  );
}
