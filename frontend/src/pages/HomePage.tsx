import { useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ApiError, api } from '../api/client';
import {
  getLastRoomCode,
  getLocalDefaultSettings,
  getPreferredDisplayName,
  saveRoomSession,
} from '../api/storage';
import { useAuth } from '../auth/AuthContext';
import { BrandHeader } from '../components/BrandHeader';
import { useI18n } from '../i18n/I18nContext';

type HomeMode = 'menu' | 'create' | 'join';

export function HomePage() {
  const { t } = useI18n();
  const { user, googleOauthEnabled, logout } = useAuth();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [mode, setMode] = useState<HomeMode>('menu');
  const [displayName, setDisplayName] = useState(
    () => user?.displayName || getPreferredDisplayName(),
  );
  const [hasEditedName, setHasEditedName] = useState(false);
  const [roomCode, setRoomCode] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const authError = searchParams.get('authError');
  const lastRoomCode = getLastRoomCode();

  // Pre-fill persistent display name when signed in (unless user already typed a custom one)
  useEffect(() => {
    if (user?.displayName && !hasEditedName) {
      setDisplayName(user.displayName);
    }
  }, [user, hasEditedName]);

  const roleLabel = (slug: string) => {
    const key = `auth.role.${slug}`;
    const translated = t(key);
    return translated === key ? slug : translated;
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = displayName.trim();
    if (!trimmed) {
      setError(t('home.nameRequired'));
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.createRoom(trimmed, getLocalDefaultSettings());
      saveRoomSession({
        roomCode: res.roomCode,
        playerId: res.playerId,
        playerToken: res.playerToken,
        displayName: res.displayName,
      });
      navigate(`/room/${res.roomCode}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : t('common.errorGeneric'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleJoin = async (e: FormEvent) => {
    e.preventDefault();
    const trimmedName = displayName.trim();
    const trimmedCode = roomCode.trim().toUpperCase();
    if (!trimmedName) {
      setError(t('home.nameRequired'));
      return;
    }
    if (!trimmedCode) {
      setError(t('home.roomNotFound'));
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.joinRoom(trimmedCode, trimmedName);
      saveRoomSession({
        roomCode: res.roomCode,
        playerId: res.playerId,
        playerToken: res.playerToken,
        displayName: res.displayName,
      });
      navigate(`/room/${res.roomCode}`);
    } catch (err) {
      if (err instanceof ApiError && err.code === 'ROOM_NOT_FOUND') {
        setError(t('home.roomNotFound'));
      } else {
        setError(err instanceof Error ? err.message : t('common.errorGeneric'));
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      <BrandHeader />
      <main className="hero">
        {mode === 'menu' ? (
          <>
            {authError ? (
              <div className="status-banner" role="alert" style={{ marginTop: 12 }}>
                {t(authError === 'cancelled' ? 'auth.authCancelled' : 'auth.authFailed')}{' '}
                <button
                  type="button"
                  className="btn-small link"
                  style={{ display: 'inline', padding: '0 6px', minHeight: 'auto' }}
                  onClick={() => setSearchParams({})}
                >
                  ×
                </button>
              </div>
            ) : null}

            <div className="stack" aria-hidden="true">
              <div className="sheet back" />
              <div className="sheet mid" />
              <div className="sheet front">
                <img src="/assets/hourglass.svg" alt="" />
              </div>
            </div>
            <h1 className="title">
              {t('brand.firstLine')}
              <br />
              <i>{t('brand.secondLine')}</i>
            </h1>
            {lastRoomCode ? (
              <Link className="action alt" to={`/room/${lastRoomCode}`}>
                {t('home.rejoin', { code: lastRoomCode })}
              </Link>
            ) : null}
            <button
              type="button"
              className="primary"
              onClick={() => {
                setError(null);
                if (user?.displayName) setDisplayName(user.displayName);
                setMode('create');
              }}
            >
              {t('home.newGame')}
            </button>
            <button
              type="button"
              onClick={() => {
                setError(null);
                if (user?.displayName) setDisplayName(user.displayName);
                setMode('join');
              }}
            >
              {t('home.joinGame')}
            </button>
            <Link className="action link" to="/settings">
              {t('settings.title')}
            </Link>

            {user ? (
              <div className="account-pill">
                <div>
                  <div>{t('auth.signedInAs', { name: user.displayName })}</div>
                  <span className={`role-badge role-${user.role}`}>{roleLabel(user.role)}</span>
                </div>
                <div className="row-actions">
                  {user.role === 'admin' ? (
                    <Link className="action btn-small alt" to="/admin">
                      {t('auth.adminPanel')}
                    </Link>
                  ) : null}
                  <button
                    type="button"
                    className="btn-small"
                    onClick={() => void logout()}
                  >
                    {t('auth.signOut')}
                  </button>
                </div>
              </div>
            ) : googleOauthEnabled ? (
              <a
                className="action link"
                href="/auth/google/login?next=/"
                style={{ marginTop: 4, fontSize: 15 }}
              >
                {t('auth.signInOptional')}
              </a>
            ) : null}
          </>
        ) : null}

        {mode === 'create' ? (
          <>
            <h1 className="top">{t('home.newGame')}</h1>
            <form className="card" onSubmit={handleCreate} autoComplete="off">
              <label htmlFor="create-name">{t('home.yourName')}</label>
              <input
                id="create-name"
                className={`input ${error ? 'invalid' : ''}`}
                value={displayName}
                maxLength={40}
                placeholder={t('home.namePlaceholder')}
                onChange={(e) => {
                  setHasEditedName(true);
                  setDisplayName(e.target.value);
                }}
                autoFocus
              />
              {error ? (
                <p className="error" role="alert">
                  {error}
                </p>
              ) : null}
              <button type="submit" className="primary" disabled={submitting}>
                {t('home.createSubmit')}
              </button>
            </form>
            <div className="push">
              <button type="button" onClick={() => setMode('menu')}>
                {t('common.backHome')}
              </button>
            </div>
          </>
        ) : null}

        {mode === 'join' ? (
          <>
            <h1 className="top">{t('home.joinGame')}</h1>
            <form className="card" onSubmit={handleJoin} autoComplete="off">
              <label htmlFor="join-code">{t('home.roomCode')}</label>
              <input
                id="join-code"
                className="input"
                value={roomCode}
                maxLength={8}
                placeholder={t('home.roomCodePlaceholder')}
                onChange={(e) => setRoomCode(e.target.value.toUpperCase())}
                style={{ textTransform: 'uppercase', letterSpacing: '3px', fontWeight: 700 }}
                autoFocus
              />
              <label htmlFor="join-name">{t('home.yourName')}</label>
              <input
                id="join-name"
                className={`input ${error ? 'invalid' : ''}`}
                value={displayName}
                maxLength={40}
                placeholder={t('home.namePlaceholder')}
                onChange={(e) => {
                  setHasEditedName(true);
                  setDisplayName(e.target.value);
                }}
              />
              {error ? (
                <p className="error" role="alert">
                  {error}
                </p>
              ) : null}
              <button type="submit" className="primary" disabled={submitting}>
                {t('home.joinSubmit')}
              </button>
            </form>
            <div className="push">
              <button type="button" onClick={() => setMode('menu')}>
                {t('common.backHome')}
              </button>
            </div>
          </>
        ) : null}
      </main>
    </>
  );
}
