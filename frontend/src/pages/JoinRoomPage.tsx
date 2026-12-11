import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, api } from '../api/client';
import { getPreferredDisplayName, saveRoomSession } from '../api/storage';
import { useAuth } from '../auth/AuthContext';
import { useI18n } from '../i18n/I18nContext';
import type { PublicRoomInfo, StoredPlayerSession } from '../types/api';

interface JoinRoomPageProps {
  code: string;
  onJoined: (session: StoredPlayerSession) => void;
}

export function JoinRoomPage({ code, onJoined }: JoinRoomPageProps) {
  const { t } = useI18n();
  const { user } = useAuth();
  const [info, setInfo] = useState<PublicRoomInfo | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [displayName, setDisplayName] = useState(
    () => user?.displayName || getPreferredDisplayName(),
  );
  const [hasEditedName, setHasEditedName] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (user?.displayName && !hasEditedName) {
      setDisplayName(user.displayName);
    }
  }, [user, hasEditedName]);

  useEffect(() => {
    let active = true;
    api
      .getPublicRoom(code)
      .then((res) => {
        if (active) {
          setInfo(res);
          setNotFound(false);
        }
      })
      .catch((err) => {
        if (active) {
          if (err instanceof ApiError && err.status === 404) {
            setNotFound(true);
          } else {
            setError(t('common.errorGeneric'));
          }
        }
      });
    return () => {
      active = false;
    };
  }, [code, t]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = displayName.trim();
    if (!trimmed) {
      setError(t('home.nameRequired'));
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.joinRoom(code, trimmed);
      const session: StoredPlayerSession = {
        roomCode: res.roomCode,
        playerId: res.playerId,
        playerToken: res.playerToken,
        displayName: res.displayName,
      };
      saveRoomSession(session);
      onJoined(session);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setNotFound(true);
      } else {
        setError(err instanceof Error ? err.message : t('common.errorGeneric'));
      }
    } finally {
      setSubmitting(false);
    }
  };

  if (notFound) {
    return (
      <main>
        <h1 className="top">{t('home.roomNotFound')}</h1>
        <div className="push">
          <Link className="action primary" to="/">
            {t('common.backHome')}
          </Link>
        </div>
      </main>
    );
  }

  return (
    <main className="hero">
      <h1 className="top">{t('join.title')}</h1>
      <section className="card">
        <div className="eyebrow">{t('join.roomLabel', { code })}</div>
        {info ? (
          <p className="muted" style={{ marginTop: 8 }}>
            {t('join.playersCount', { count: info.playerCount })} ·{' '}
            {t('join.entriesCount', { count: info.entryCount })}
          </p>
        ) : null}
        <form onSubmit={handleSubmit} autoComplete="off" style={{ marginTop: 16 }}>
          <label htmlFor="room-join-name">{t('home.yourName')}</label>
          <input
            id="room-join-name"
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
            {t('join.submit')}
          </button>
        </form>
      </section>
      <div className="push">
        <Link className="action" to="/">
          {t('common.backHome')}
        </Link>
      </div>
    </main>
  );
}
