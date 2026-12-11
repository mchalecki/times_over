import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { getLocalDefaultSettings, saveLocalDefaultSettings } from '../api/storage';
import { useAuth } from '../auth/AuthContext';
import { BrandHeader } from '../components/BrandHeader';
import { SettingsForm } from '../components/SettingsForm';
import { useI18n } from '../i18n/I18nContext';
import type { GameSettings } from '../types/api';

export function LocalSettingsPage() {
  const { t } = useI18n();
  const { user, googleOauthEnabled, devAuthEnabled, updateDisplayName, logout, devLogin } =
    useAuth();
  const [settings, setSettings] = useState<GameSettings>(() => getLocalDefaultSettings());
  const [nick, setNick] = useState(user?.displayName ?? '');
  const [nickSaved, setNickSaved] = useState(false);
  const [devEmail, setDevEmail] = useState('alcaster0@gmail.com');
  const [busy, setBusy] = useState(false);
  const [authMsgError, setAuthMsgError] = useState<string | null>(null);

  useEffect(() => {
    if (user?.displayName) {
      setNick(user.displayName);
    }
  }, [user]);

  const roleLabel = (slug: string) => {
    const key = `auth.role.${slug}`;
    const translated = t(key);
    return translated === key ? slug : translated;
  };

  const handleChange = (next: GameSettings) => {
    setSettings(next);
    saveLocalDefaultSettings(next);
  };

  const handleSaveNick = async (e: FormEvent) => {
    e.preventDefault();
    if (!nick.trim()) return;
    setBusy(true);
    setAuthMsgError(null);
    try {
      await updateDisplayName(nick.trim());
      setNickSaved(true);
      window.setTimeout(() => setNickSaved(false), 2000);
    } catch (err) {
      setAuthMsgError(err instanceof Error ? err.message : t('common.errorGeneric'));
    } finally {
      setBusy(false);
    }
  };

  const handleDevLogin = async (e: FormEvent) => {
    e.preventDefault();
    if (!devEmail.trim()) return;
    setBusy(true);
    setAuthMsgError(null);
    try {
      await devLogin(devEmail.trim());
    } catch (err) {
      setAuthMsgError(err instanceof Error ? err.message : t('common.errorGeneric'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <BrandHeader />
      <main>
        <h1 className="top">{t('settings.title')}</h1>

        {user || googleOauthEnabled || devAuthEnabled ? (
          <section className="card" style={{ marginBottom: 20 }}>
            <div className="eyebrow">{t('auth.sectionTitle')}</div>

            {user ? (
              <>
                <div style={{ margin: '10px 0 14px' }}>
                  <div style={{ fontWeight: 700 }}>{user.email}</div>
                  <div style={{ marginTop: 6 }}>
                    <span className={`role-badge role-${user.role}`}>{roleLabel(user.role)}</span>
                  </div>
                </div>

                <form onSubmit={handleSaveNick} autoComplete="off">
                  <label htmlFor="persistent-nick">{t('auth.persistentNick')}</label>
                  <input
                    id="persistent-nick"
                    className="input"
                    maxLength={40}
                    value={nick}
                    onChange={(e) => setNick(e.target.value)}
                  />
                  {authMsgError ? (
                    <p className="error" role="alert">
                      {authMsgError}
                    </p>
                  ) : null}
                  <button type="submit" className="primary" disabled={busy || !nick.trim()}>
                    {nickSaved ? t('auth.nickSaved') : t('auth.saveNick')}
                  </button>
                </form>

                {user.role === 'admin' ? (
                  <Link className="action alt" to="/admin" style={{ marginTop: 12 }}>
                    {t('auth.adminPanel')}
                  </Link>
                ) : null}

                <button
                  type="button"
                  className="link"
                  style={{ marginTop: 8 }}
                  onClick={() => void logout()}
                >
                  {t('auth.signOut')}
                </button>
              </>
            ) : (
              <>
                <p className="muted" style={{ margin: '8px 0 14px' }}>
                  {t('auth.optionalHint')}
                </p>
                {googleOauthEnabled ? (
                  <a className="action primary" href="/auth/google/login?next=/settings">
                    {t('auth.signInGoogle')}
                  </a>
                ) : null}

                {devAuthEnabled ? (
                  <form
                    onSubmit={handleDevLogin}
                    style={{ marginTop: 14, paddingTop: 14, borderTop: '1px dashed #8f8b81' }}
                  >
                    <label htmlFor="dev-login-email">{t('auth.devLoginTitle')}</label>
                    <input
                      id="dev-login-email"
                      className="input"
                      type="email"
                      value={devEmail}
                      onChange={(e) => setDevEmail(e.target.value)}
                    />
                    {authMsgError ? (
                      <p className="error" role="alert">
                        {authMsgError}
                      </p>
                    ) : null}
                    <button type="submit" disabled={busy}>
                      {t('auth.devLoginSubmit')}
                    </button>
                  </form>
                ) : null}
              </>
            )}
          </section>
        ) : null}

        <SettingsForm settings={settings} onChange={handleChange} includeLanguage />
        <div className="push">
          <Link className="action primary" to="/">
            {t('settings.home')}
          </Link>
        </div>
      </main>
    </>
  );
}
