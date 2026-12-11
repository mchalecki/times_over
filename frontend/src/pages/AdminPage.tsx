import { useCallback, useEffect, useId, useState, type CSSProperties, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { BrandHeader } from '../components/BrandHeader';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { useI18n } from '../i18n/I18nContext';
import type { AdminRoomItem, AdminRoomsResponse, AdminUserItem, AdminUsersResponse } from '../types/api';

type PendingUserAction =
  | { kind: 'delete'; target: AdminUserItem }
  | { kind: 'revoke'; target: AdminUserItem }
  | null;

export function AdminPage() {
  const { lang, t } = useI18n();
  const { loading: authLoading, user, googleOauthEnabled } = useAuth();
  const [data, setData] = useState<AdminUsersResponse | null>(null);
  const [roomsData, setRoomsData] = useState<AdminRoomsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [roomsLoading, setRoomsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [email, setEmail] = useState('');
  const [nick, setNick] = useState('');
  const [preassignRole, setPreassignRole] = useState('super_user');
  const [busyId, setBusyId] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<PendingUserAction>(null);

  const roomsCaptionId = useId();

  const roleLabel = (slug: string, fallback?: string) => {
    const key = `auth.role.${slug}`;
    const translated = t(key);
    return translated === key ? (fallback ?? slug) : translated;
  };

  const phaseLabel = (room: AdminRoomItem) => {
    const key = `admin.phase.${room.phase}`;
    return t(key, { current: room.currentRound, total: room.totalRounds });
  };

  const formatTimestamp = (ms: number) => {
    try {
      return new Intl.DateTimeFormat(lang === 'en' ? 'en-GB' : 'pl-PL', {
        day: '2-digit',
        month: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      }).format(new Date(ms));
    } catch {
      return new Date(ms).toISOString().slice(0, 16).replace('T', ' ');
    }
  };

  const loadRooms = useCallback(async () => {
    setRoomsLoading(true);
    try {
      const res = await api.getAdminRooms(10);
      setRoomsData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('common.errorGeneric'));
    } finally {
      setRoomsLoading(false);
    }
  }, [t]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setRoomsLoading(true);
    setError(null);
    try {
      const [usersRes, roomsRes] = await Promise.all([
        api.getAdminUsers(),
        api.getAdminRooms(10),
      ]);
      setData(usersRes);
      setRoomsData(roomsRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('common.errorGeneric'));
    } finally {
      setLoading(false);
      setRoomsLoading(false);
    }
  }, [t]);

  useEffect(() => {
    if (user?.role === 'admin') {
      void loadAll();
    }
  }, [user, loadAll]);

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

  const handleConfirmPendingAction = async () => {
    const action = pendingAction;
    setPendingAction(null);
    if (!action) return;

    setBusyId(action.target.id);
    setError(null);
    setFeedback(null);
    try {
      if (action.kind === 'delete') {
        const updated = await api.deletePreassignedUser(action.target.id);
        setData(updated);
        setFeedback(t('admin.deletePendingSuccess', { email: action.target.email }));
      } else {
        const updated = await api.revokeUserSessions(action.target.id);
        setData({ roles: updated.roles, users: updated.users });
        setFeedback(
          t('admin.revokeSessionsSuccess', {
            count: updated.revokedCount,
            email: action.target.email,
          }),
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : t('common.errorGeneric'));
    } finally {
      setBusyId(null);
    }
  };

  const roomsTableStyle = {
    '--label-2': JSON.stringify(t('admin.colPhase')),
    '--label-3': JSON.stringify(t('admin.colPlayers')),
    '--label-4': JSON.stringify(t('admin.colEntries')),
    '--label-5': JSON.stringify(t('admin.colActivity')),
  } as CSSProperties;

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
                  const canDeletePending = !u.hasLoggedIn && !locked;
                  const canRevokeSessions =
                    u.hasLoggedIn && u.id !== user.id && u.activeSessionsCount > 0;
                  return (
                    <div className="admin-user-row" key={u.id}>
                      <div className="admin-user-head">
                        <div className="listrow-text">
                          <strong>{u.displayName}</strong>
                          <span className="listrow-meta">{u.email}</span>
                          <span className="listrow-meta">
                            {u.hasLoggedIn
                              ? `${t('admin.roomsCount', { count: u.roomsCreatedCount })} · ${t('admin.activeSessionsCount', { count: u.activeSessionsCount })}`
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

                      {canDeletePending || canRevokeSessions ? (
                        <div className="admin-user-actions">
                          {canRevokeSessions ? (
                            <button
                              type="button"
                              className="btn-small"
                              disabled={busyId !== null}
                              onClick={() => setPendingAction({ kind: 'revoke', target: u })}
                            >
                              {t('admin.revokeSessions', { count: u.activeSessionsCount })}
                            </button>
                          ) : null}
                          {canDeletePending ? (
                            <button
                              type="button"
                              className="btn-small btn-danger"
                              disabled={busyId !== null}
                              onClick={() => setPendingAction({ kind: 'delete', target: u })}
                            >
                              {t('admin.deletePending')}
                            </button>
                          ) : null}
                        </div>
                      ) : null}
                    </div>
                  );
                })
              )}
            </section>

            <section className="card">
              <div className="admin-card-head">
                <div>
                  <div className="eyebrow">
                    {t('admin.recentRoomsTitle', { count: roomsData?.rooms.length ?? 0 })}
                  </div>
                  {roomsData ? (
                    <p className="muted" style={{ margin: '4px 0 0' }}>
                      {t('admin.recentRoomsMeta', {
                        total: roomsData.totalRooms,
                        sse: roomsData.activeSseConnections,
                      })}
                    </p>
                  ) : null}
                </div>
                <button
                  type="button"
                  className="btn-small"
                  disabled={roomsLoading}
                  onClick={() => void loadRooms()}
                >
                  {t('admin.refresh')}
                </button>
              </div>

              {roomsLoading && !roomsData ? (
                <p className="muted">{t('common.loading')}</p>
              ) : !roomsData || roomsData.rooms.length === 0 ? (
                <p className="muted" style={{ marginTop: 12 }}>
                  {t('admin.emptyRooms')}
                </p>
              ) : (
                <div
                  tabIndex={0}
                  role="region"
                  aria-labelledby={roomsCaptionId}
                  className="table-wrapper admin-rooms-wrapper"
                >
                  <table className="scores admin-rooms-table" style={roomsTableStyle}>
                    <caption id={roomsCaptionId} className="sr-only">
                      {t('admin.roomsCaption')}
                    </caption>
                    <thead>
                      <tr>
                        <th scope="col">{t('admin.colRoom')}</th>
                        <th scope="col">{t('admin.colPhase')}</th>
                        <th scope="col">{t('admin.colPlayers')}</th>
                        <th scope="col">{t('admin.colEntries')}</th>
                        <th scope="col">{t('admin.colActivity')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {roomsData.rooms.map((room) => (
                        <tr key={room.code}>
                          <th scope="row">
                            <span className="admin-room-code">{room.code}</span>
                            <span className="listrow-meta">
                              {room.ownerDisplayName ?? t('admin.ownerAnonymous')}
                              {room.activeConnections > 0
                                ? ` · ${t('admin.liveConnections', { count: room.activeConnections })}`
                                : ''}
                            </span>
                          </th>
                          <td>
                            <span className={`phase-pill phase-${room.phase.toLowerCase()}`}>
                              {phaseLabel(room)}
                            </span>
                          </td>
                          <td>{room.playerCount}</td>
                          <td>{room.entryCount}</td>
                          <td>{formatTimestamp(room.updatedAt)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}

        <ConfirmDialog
          open={pendingAction !== null}
          title={
            pendingAction?.kind === 'delete'
              ? t('admin.deletePendingConfirm', { email: pendingAction.target.email })
              : pendingAction?.kind === 'revoke'
                ? t('admin.revokeSessionsConfirm', { email: pendingAction.target.email })
                : ''
          }
          cancelLabel={t('common.cancel')}
          confirmLabel={
            pendingAction?.kind === 'delete'
              ? t('admin.deletePendingAccept')
              : t('admin.revokeSessionsAccept')
          }
          onCancel={() => setPendingAction(null)}
          onConfirm={() => void handleConfirmPendingAction()}
        />

        <div className="push">
          <Link className="action" to="/">
            {t('common.backHome')}
          </Link>
        </div>
      </main>
    </>
  );
}
