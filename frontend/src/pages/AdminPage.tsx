import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { BrandHeader } from '../components/BrandHeader';
import { useI18n } from '../i18n/I18nContext';
import type { AdminUsersResponse } from '../types/api';

export function AdminPage() {
  const { t } = useI18n();
  const { loading: authLoading, user, googleOauthEnabled } = useAuth();
  const [data, setData] = useState<AdminUsersResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [email, setEmail] = useState('');
  const [nick, setNick] = useState('');
  const [preassignRole, setPreassignRole] = useState('super_user');
  const [busyId, setBusyId] = useState<string | null>(null);

  const roleLabel = (slug: string, fallback?: string) => {
    const key = `auth.role.${slug}`;
    const translated = t(key);
    return translated === key ? (fallback ?? slug) : translated;
  };

  const loadUsers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getAdminUsers();
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('common.errorGeneric'));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    if (user?.role === 'admin') {
      void loadUsers();
    }
  }, [user, loadUsers]);

  const handleRoleChange = async (userId: string, nextRole: string) => {
    setBusyId(userId);
    setError(null);
    setFeedback(null);
    try {
      const updated = await api.updateUserRole(userId, nextRole);
      setData(updated);
      setFeedback(t('admin.roleUpdated'));
    } catch (err) {
      setError(err instanceof Error ? err.message : t('common.errorGeneric'));
    } finally {
      setBusyId(null);
    }
  };

  const handlePreassign = async (e: FormEvent) => {
    e.preventDefault();
    const cleanEmail = email.trim();
    if (!cleanEmail) return;
    setBusyId('preassign');
    setError(null);
    setFeedback(null);
    try {
      const updated = await api.preassignUser(cleanEmail, preassignRole, nick.trim() || undefined);
      setData(updated);
      setFeedback(t('admin.preassignSuccess', { email: cleanEmail }));
      setEmail('');
      setNick('');
    } catch (err) {
      setError(err instanceof Error ? err.message : t('common.errorGeneric'));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <>
      <BrandHeader />
      <main>
        <h1 className="top">{t('admin.title')}</h1>

        {authLoading ? (
          <p>{t('common.loading')}</p>
        ) : !user ? (
          <section className="card">
            <p>{t('admin.loginPrompt')}</p>
            {googleOauthEnabled ? (
              <a className="action primary" href="/auth/google/login?next=/admin">
                {t('auth.signInGoogle')}
              </a>
            ) : (
              <Link className="action primary" to="/settings">
                {t('settings.title')}
              </Link>
            )}
          </section>
        ) : user.role !== 'admin' ? (
          <section className="card">
            <p className="error" role="alert" style={{ margin: 0 }}>
              {t('admin.forbidden')}
            </p>
          </section>
        ) : (
          <>
            <p className="muted" style={{ marginTop: -10, marginBottom: 16 }}>
              {t('admin.subtitle')}
            </p>

            {feedback ? (
              <div className="status-banner" role="status">
                {feedback}
              </div>
            ) : null}
            {error ? (
              <p className="error" role="alert">
                {error}
              </p>
            ) : null}

            <form className="card" onSubmit={handlePreassign} autoComplete="off">
              <div className="eyebrow">{t('admin.preassignTitle')}</div>
              <p className="muted" style={{ marginBottom: 14 }}>
                {t('admin.preassignHint')}
              </p>

              <label htmlFor="preassign-email">{t('admin.emailLabel')}</label>
              <input
                id="preassign-email"
                className="input"
                type="email"
                required
                placeholder={t('admin.emailPlaceholder')}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />

              <label htmlFor="preassign-nick">{t('admin.nickOptional')}</label>
              <input
                id="preassign-nick"
                className="input"
                maxLength={40}
                value={nick}
                onChange={(e) => setNick(e.target.value)}
              />

              <label htmlFor="preassign-role">{t('admin.roleLabel')}</label>
              <select
                id="preassign-role"
                className="field select"
                value={preassignRole}
                onChange={(e) => setPreassignRole(e.target.value)}
              >
                {(data?.roles ?? []).map((r) => (
                  <option key={r.slug} value={r.slug}>
                    {roleLabel(r.slug, r.name)}
                  </option>
                ))}
              </select>

              <button
                type="submit"
                className="primary"
                disabled={busyId !== null || !email.trim()}
              >
                {t('admin.preassignSubmit')}
              </button>
            </form>

            <section className="card">
              <div className="eyebrow">
                {t('admin.usersTitle', { count: data?.users.length ?? 0 })}
              </div>

              {loading && !data ? (
                <p className="muted">{t('common.loading')}</p>
              ) : !data || data.users.length === 0 ? (
                <p className="muted">{t('admin.emptyUsers')}</p>
              ) : (
                data.users.map((u) => {
                  const locked = u.isPrimaryAdmin || u.id === user.id;
                  return (
                    <div className="admin-user-row" key={u.id}>
                      <div className="admin-user-head">
                        <div className="listrow-text">
                          <strong>{u.displayName}</strong>
                          <span className="listrow-meta">{u.email}</span>
                          <span className="listrow-meta">
                            {u.hasLoggedIn
                              ? t('admin.roomsCount', { count: u.roomsCreatedCount })
                              : t('admin.pendingFirstLogin')}
                          </span>
                        </div>
                        {u.isPrimaryAdmin ? (
                          <span className="role-badge role-admin">
                            {t('admin.primaryAdminBadge')}
                          </span>
                        ) : (
                          <span className={`role-badge role-${u.role}`}>
                            {roleLabel(u.role)}
                          </span>
                        )}
                      </div>

                      <select
                        className="field select"
                        aria-label={`${t('admin.roleLabel')}: ${u.email}`}
                        disabled={locked || busyId === u.id}
                        value={u.role}
                        onChange={(e) => void handleRoleChange(u.id, e.target.value)}
                      >
                        {data.roles.map((r) => (
                          <option key={r.slug} value={r.slug}>
                            {roleLabel(r.slug, r.name)}
                          </option>
                        ))}
                      </select>
                    </div>
                  );
                })
              )}
            </section>
          </>
        )}

        <div className="push">
          <Link className="action" to="/">
            {t('common.backHome')}
          </Link>
        </div>
      </main>
    </>
  );
}
