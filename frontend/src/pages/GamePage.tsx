import { useEffect, useRef, useState } from 'react';
import { api } from '../api/client';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { HostTransferPanel } from '../components/HostTransferPanel';
import { useI18n } from '../i18n/I18nContext';
import type { RoomSnapshot } from '../types/api';
import {
  getSoundEnabled,
  playCountdownTick,
  playGuessFeedback,
  playSkipFeedback,
  playTimeoutBuzzer,
  setSoundEnabled,
  unlockAudio,
} from '../utils/feedback';
import { useWakeLock } from '../utils/useWakeLock';

interface GamePageProps {
  snapshot: RoomSnapshot;
  token: string;
  clockOffsetMs: number;
  onSnapshot: (next: RoomSnapshot) => void;
  onRefresh: () => Promise<void>;
}

export function GamePage({
  snapshot,
  token,
  clockOffsetMs,
  onSnapshot,
  onRefresh,
}: GamePageProps) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [pendingEventId, setPendingEventId] = useState<string | null>(null);
  const [secondsLeft, setSecondsLeft] = useState(snapshot.settings.secondsPerTry);
  const [soundOn, setSoundOn] = useState(() => getSoundEnabled());
  const [editingEntryId, setEditingEntryId] = useState<string | null>(null);
  const [editingText, setEditingText] = useState('');
  const [confirmStartOpen, setConfirmStartOpen] = useState(false);

  const expiredRefreshSentRef = useRef<string | null>(null);
  const lastTickedSecondRef = useRef<number | null>(null);
  const prevTurnStateRef = useRef<{ id: string; status: string } | null>(null);

  const activeTurn = snapshot.activeTurn;
  const activeTeam = snapshot.teams[snapshot.activeTeamIndex] ??
    snapshot.teams[0] ?? { id: '', position: 0, name: '', playerIds: [] };
  const hasAssignedPlayers = snapshot.teams.some((tm) => tm.playerIds.length > 0);
  const isMyTeamsTurn =
    hasAssignedPlayers &&
    snapshot.me.teamId !== null &&
    activeTeam.id !== '' &&
    snapshot.me.teamId === activeTeam.id;
  const isOpposingTeamMember =
    hasAssignedPlayers &&
    snapshot.me.teamId !== null &&
    activeTeam.id !== '' &&
    snapshot.me.teamId !== activeTeam.id;

  // Close wrong-team confirmation dialog if another device already started the turn
  useEffect(() => {
    if (activeTurn) {
      setConfirmStartOpen(false);
    }
  }, [activeTurn]);

  // Keep phone screen awake during active turns
  useWakeLock(activeTurn?.status === 'ACTIVE');

  // Play timeout buzzer when a turn transitions ACTIVE -> SUMMARY due to TIMEOUT
  useEffect(() => {
    const prev = prevTurnStateRef.current;
    if (
      activeTurn &&
      prev &&
      prev.id === activeTurn.id &&
      prev.status === 'ACTIVE' &&
      activeTurn.status === 'SUMMARY' &&
      activeTurn.endedReason === 'TIMEOUT'
    ) {
      playTimeoutBuzzer();
    }
    prevTurnStateRef.current = activeTurn
      ? { id: activeTurn.id, status: activeTurn.status }
      : null;
  }, [activeTurn]);

  useEffect(() => {
    if (!activeTurn || activeTurn.status !== 'ACTIVE') {
      expiredRefreshSentRef.current = null;
      lastTickedSecondRef.current = null;
      return;
    }

    const tick = () => {
      const remainingMs = activeTurn.endsAt - (Date.now() + clockOffsetMs);
      const nextSec = Math.max(0, Math.ceil(remainingMs / 1000));
      setSecondsLeft(nextSec);

      if (nextSec >= 1 && nextSec <= 5 && lastTickedSecondRef.current !== nextSec) {
        lastTickedSecondRef.current = nextSec;
        playCountdownTick(nextSec);
      }

      if (remainingMs <= 0 && expiredRefreshSentRef.current !== activeTurn.id) {
        expiredRefreshSentRef.current = activeTurn.id;
        window.setTimeout(() => {
          void onRefresh();
        }, 180);
      }
    };

    tick();
    const id = window.setInterval(tick, 150);
    return () => window.clearInterval(id);
  }, [activeTurn, clockOffsetMs, onRefresh]);

  const toggleSound = () => {
    const next = !soundOn;
    setSoundOn(next);
    setSoundEnabled(next);
    if (next) unlockAudio();
  };

  const handleStartTurn = async () => {
    unlockAudio();
    setBusy(true);
    try {
      const next = await api.startTurn(snapshot.code, token);
      onSnapshot(next);
    } finally {
      setBusy(false);
    }
  };

  const handleReviewPrevious = async () => {
    setBusy(true);
    try {
      const next = await api.reopenPreviousTurn(snapshot.code, token);
      onSnapshot(next);
    } finally {
      setBusy(false);
    }
  };

  const handleAction = async (action: 'GUESS' | 'SKIP' | 'END_EARLY' | 'TAKEOVER') => {
    if (!activeTurn) return;
    unlockAudio();
    const currentEvId = activeTurn.currentEntry?.eventId ?? null;
    if ((action === 'GUESS' || action === 'SKIP') && currentEvId && pendingEventId === currentEvId) {
      return;
    }
    if (action === 'GUESS') {
      playGuessFeedback();
      setPendingEventId(currentEvId);
    } else if (action === 'SKIP') {
      playSkipFeedback();
      setPendingEventId(currentEvId);
    } else {
      setBusy(true);
    }
    try {
      const next = await api.turnAction(snapshot.code, token, activeTurn.id, action);
      onSnapshot(next);
    } finally {
      setPendingEventId(null);
      setBusy(false);
    }
  };

  const handleToggleEvent = async (eventId: string, nextGuessed: boolean) => {
    if (!activeTurn || !snapshot.canControlTurn) return;
    try {
      const next = await api.toggleTurnEvent(
        snapshot.code,
        token,
        activeTurn.id,
        eventId,
        nextGuessed,
      );
      onSnapshot(next);
    } catch {
      // SSE resync handles any race
    }
  };

  const handleSaveMidgameEdit = async (entryId: string) => {
    const clean = editingText.trim();
    if (!clean) return;
    setBusy(true);
    try {
      const next = await api.updateEntry(snapshot.code, token, entryId, clean);
      onSnapshot(next);
      setEditingEntryId(null);
      setEditingText('');
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveDuplicateMidgame = async (entryId: string) => {
    setBusy(true);
    try {
      const next = await api.removeMidgameEntry(snapshot.code, token, entryId);
      onSnapshot(next);
      setEditingEntryId(null);
      setEditingText('');
    } finally {
      setBusy(false);
    }
  };

  const handleCloseTurn = async () => {
    if (!activeTurn) return;
    setBusy(true);
    try {
      const next = await api.closeTurn(snapshot.code, token, activeTurn.id);
      onSnapshot(next);
    } finally {
      setBusy(false);
    }
  };

  // Mode 1: WAITING_FOR_READY
  if (!activeTurn) {
    const onReadyClick = () => {
      if (isOpposingTeamMember) {
        setConfirmStartOpen(true);
        return;
      }
      void handleStartTurn();
    };

    return (
      <main className="poster">
        <section className="card ticket">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
            <div className="eyebrow">{t('game.round', { number: snapshot.currentRound })}</div>
            {isMyTeamsTurn ? (
              <span className="role-badge role-super_user">{t('game.yourTeamsTurn')}</span>
            ) : null}
          </div>
          <h1 className="team">{activeTeam.name}</h1>
          <div>{t('game.playing')}</div>
          <hr />
          <div className="counter">
            <span className="eyebrow">{t('game.remaining')}</span>
            <span className="num">{snapshot.remainingEntriesInRound}</span>
          </div>
        </section>

        <p
          className="muted"
          style={{ color: '#39241d', textAlign: 'center', margin: '14px 0 10px' }}
        >
          {isOpposingTeamMember
            ? t('game.opposingTeamHint', { team: activeTeam.name })
            : t('game.readyHint')}
        </p>

        <button type="button" className="primary" disabled={busy} onClick={onReadyClick}>
          {t('game.ready')}
        </button>

        {snapshot.canReviewPreviousTurn ? (
          <button type="button" disabled={busy} onClick={() => void handleReviewPrevious()}>
            {t('game.reviewPrevious')}
          </button>
        ) : null}

        <HostTransferPanel snapshot={snapshot} token={token} onSnapshot={onSnapshot} />

        <ConfirmDialog
          open={confirmStartOpen}
          title={t('game.confirmWrongTeamStart', { team: activeTeam.name })}
          cancelLabel={t('common.cancel')}
          confirmLabel={t('game.confirmStartAccept')}
          onCancel={() => setConfirmStartOpen(false)}
          onConfirm={() => {
            setConfirmStartOpen(false);
            void handleStartTurn();
          }}
        />
      </main>
    );
  }

  // Mode 2: ACTIVE TURN (Presenter vs Spectator)
  if (activeTurn.status === 'ACTIVE') {
    const isUrgent = secondsLeft <= 5;
    const isPresenter = activeTurn.currentEntry !== null;

    const timerHeader = (
      <div className={`timer ${isUrgent ? 'timer-urgent' : ''}`}>
        <span className="eyebrow">{t('game.timeLeft')}</span>
        <div className="timer-right">
          <strong>{t('game.seconds', { count: secondsLeft })}</strong>
          <button
            type="button"
            className="sound-btn"
            aria-label={t(soundOn ? 'common.soundOn' : 'common.soundOff')}
            aria-pressed={soundOn}
            onClick={toggleSound}
          >
            {soundOn ? '🔊' : '🔇'}
          </button>
        </div>
      </div>
    );

    if (isPresenter && activeTurn.currentEntry) {
      const actionLocked = pendingEventId === activeTurn.currentEntry.eventId;
      return (
        <main className="dark">
          {timerHeader}

          <section className="card wordcard">
            <h1 className="word">{activeTurn.currentEntry.text}</h1>
          </section>

          <button
            type="button"
            className="green"
            disabled={actionLocked}
            onClick={() => void handleAction('GUESS')}
          >
            <span aria-hidden="true">✓　</span>
            {t('game.guess')}
          </button>

          <button
            type="button"
            className="peach"
            disabled={actionLocked}
            onClick={() => void handleAction('SKIP')}
          >
            <span aria-hidden="true">×　</span>
            {t('game.skip')}
          </button>
        </main>
      );
    }

    // Spectator live view — zero spoilers!
    return (
      <main className="dark">
        {timerHeader}

        <section className="card ticket">
          <div className="eyebrow">
            {t('game.round', { number: activeTurn.roundNumber })} · {t('game.spectatorTitle')}
          </div>
          <h1 className="team">{activeTurn.teamName}</h1>
          {activeTurn.presenterName ? (
            <div style={{ fontWeight: 700, marginBottom: 8 }}>
              {t('game.presenterIs', { name: activeTurn.presenterName })}
            </div>
          ) : null}
          <p className="muted" style={{ color: '#5a5d6e' }}>
            {t('game.wordHidden')}
          </p>
          <hr />
          <div className="counter">
            <span className="eyebrow">{t('game.remaining')}</span>
            <span className="num">{snapshot.remainingEntriesInRound}</span>
          </div>
          <p className="muted" style={{ color: '#5a5d6e', marginTop: 10, marginBottom: 0 }}>
            {t('game.guessedInTurn', { count: activeTurn.guessedCount })}
          </p>
        </section>

        {snapshot.me.isHost ? (
          <div className="push">
            <button type="button" disabled={busy} onClick={() => void handleAction('TAKEOVER')}>
              {t('game.takeoverTurn')}
            </button>
            <button type="button" disabled={busy} onClick={() => void handleAction('END_EARLY')}>
              {t('game.endTurnEarly')}
            </button>
          </div>
        ) : null}
      </main>
    );
  }

  // Mode 3: TURN_SUMMARY (Human-in-the-loop review + Host typo/duplicate fix)
  return (
    <main>
      <h1 className="top">{t('game.turnSummary', { team: activeTurn.teamName })}</h1>
      <div className="card">
        {activeTurn.events.map((ev) => {
          const metaParts: string[] = [];
          if (ev.initialOutcome === 'TIMEOUT') metaParts.push(t('game.timeout'));
          if (ev.wasCorrected) metaParts.push(t('game.corrected'));
          if (ev.entryRemoved) metaParts.push(t('game.entryRemoved'));

          const isEditingThis = editingEntryId === ev.entryId;

          return (
            <div className="listrow" key={ev.eventId}>
              {isEditingThis ? (
                <div className="inline-edit-form">
                  <input
                    className="input"
                    maxLength={120}
                    value={editingText}
                    onChange={(e) => setEditingText(e.target.value)}
                    autoFocus
                  />
                  <div className="pair">
                    <button
                      type="button"
                      className="btn-small"
                      onClick={() => {
                        setEditingEntryId(null);
                        setEditingText('');
                      }}
                    >
                      {t('common.cancel')}
                    </button>
                    <button
                      type="button"
                      className="btn-small primary"
                      disabled={busy || !editingText.trim()}
                      onClick={() => void handleSaveMidgameEdit(ev.entryId)}
                    >
                      {t('common.save')}
                    </button>
                  </div>
                  {!ev.entryRemoved ? (
                    <button
                      type="button"
                      className="btn-small link"
                      style={{ width: '100%', padding: '4px 8px' }}
                      disabled={busy}
                      onClick={() => void handleRemoveDuplicateMidgame(ev.entryId)}
                    >
                      {t('game.removeDuplicate')}
                    </button>
                  ) : null}
                </div>
              ) : (
                <>
                  <div className="listrow-text">
                    <span className={ev.entryRemoved ? 'removed-text' : ''}>{ev.text}</span>
                    {metaParts.length > 0 ? (
                      <span className="listrow-meta">{metaParts.join(' · ')}</span>
                    ) : null}
                  </div>
                  <div className="row-actions">
                    {snapshot.me.isHost ? (
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label={t('game.editTypo', { entry: ev.text })}
                        onClick={() => {
                          setEditingEntryId(ev.entryId);
                          setEditingText(ev.text);
                        }}
                      >
                        ✎
                      </button>
                    ) : null}
                    <button
                      type="button"
                      className={`state ${ev.guessed ? 'green' : 'peach'}`}
                      aria-label={t('game.guessedLabel', { entry: ev.text })}
                      aria-pressed={ev.guessed}
                      disabled={!snapshot.canControlTurn}
                      onClick={() => void handleToggleEvent(ev.eventId, !ev.guessed)}
                    >
                      <span aria-hidden="true">{ev.guessed ? '✓' : '×'}</span>{' '}
                      {t(ev.guessed ? 'game.guessed' : 'game.skipped')}
                    </button>
                  </div>
                </>
              )}
            </div>
          );
        })}
      </div>

      <div className="push">
        {snapshot.canControlTurn ? (
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={() => void handleCloseTurn()}
          >
            {t('game.endTurn')}
          </button>
        ) : (
          <p className="muted" style={{ textAlign: 'center' }}>
            {t('game.waitingSummary', {
              presenter: activeTurn.presenterName ?? t('common.host'),
            })}
          </p>
        )}
      </div>
    </main>
  );
}
