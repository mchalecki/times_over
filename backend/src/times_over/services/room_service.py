import hashlib
import json
import secrets
import sqlite3
import uuid

from times_over.db import Database, now_ms
from times_over.errors import AppError
from times_over.models import (
    AuthSessionResponse,
    CurrentEntryView,
    EndedReason,
    GameSettings,
    OwnEntry,
    PlayerSummary,
    PublicRoomInfo,
    RoomPhase,
    RoomSnapshot,
    TeamSummary,
    TurnEventSummary,
    TurnOutcome,
    TurnStatus,
    TurnView,
)

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 4


def normalize_code(code: str) -> str:
    return code.strip().upper()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_room_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def parse_settings(settings_json: str) -> GameSettings:
    return GameSettings.model_validate(json.loads(settings_json))


class RoomService:
    def __init__(self, db: Database, host_stale_ms: int = 90_000) -> None:
        self.db = db
        self.host_stale_ms = host_stale_ms

    def create_room(
        self,
        display_name: str,
        settings: GameSettings | None = None,
        *,
        user_id: str | None = None,
    ) -> AuthSessionResponse:
        clean_name = display_name.strip()
        if not clean_name:
            raise AppError(400, "INVALID_NAME", "Display name cannot be empty.")

        resolved_settings = settings or GameSettings()
        ts = now_ms()
        room_id = str(uuid.uuid4())
        player_id = str(uuid.uuid4())
        player_token = secrets.token_urlsafe(32)
        token_digest = hash_token(player_token)

        with self.db.transaction() as conn:
            code = self._allocate_unique_code(conn)
            conn.execute(
                """
                INSERT INTO rooms (
                    id, code, phase, host_player_id, owner_user_id, settings_json,
                    current_round, active_team_index, active_turn_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, NULL, ?, ?)
                """,
                (
                    room_id,
                    code,
                    RoomPhase.LOBBY.value,
                    player_id,
                    user_id,
                    resolved_settings.model_dump_json(by_alias=True),
                    ts,
                    ts,
                ),
            )
            conn.execute(
                """
                INSERT INTO players (
                    id, room_id, display_name, token_hash, team_id, user_id,
                    is_host, created_at, last_seen_at
                ) VALUES (?, ?, ?, ?, NULL, ?, 1, ?, ?)
                """,
                (player_id, room_id, clean_name, token_digest, user_id, ts, ts),
            )

        snapshot = self.build_snapshot(room_id, player_id)
        return AuthSessionResponse(
            room_code=code,
            player_id=player_id,
            player_token=player_token,
            display_name=clean_name,
            is_host=True,
            snapshot=snapshot,
        )

    def _allocate_unique_code(self, conn: sqlite3.Connection) -> str:
        for _ in range(30):
            code = generate_room_code()
            exists = conn.execute("SELECT 1 FROM rooms WHERE code = ?", (code,)).fetchone()
            if not exists:
                return code
        raise AppError(500, "CODE_GENERATION_FAILED", "Could not allocate a unique room code.")

    def get_public_room_info(self, code: str) -> PublicRoomInfo:
        norm = normalize_code(code)
        with self.db.read() as conn:
            room = conn.execute(
                "SELECT id, code, phase FROM rooms WHERE code = ?", (norm,)
            ).fetchone()
            if not room:
                raise AppError(404, "ROOM_NOT_FOUND", "Room not found.")
            player_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM players WHERE room_id = ?", (room["id"],)
            ).fetchone()["cnt"]
            entry_count = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM entries
                WHERE room_id = ? AND removed_as_duplicate = 0
                """,
                (room["id"],),
            ).fetchone()["cnt"]
        return PublicRoomInfo(
            code=room["code"],
            phase=RoomPhase(room["phase"]),
            player_count=player_count,
            entry_count=entry_count,
        )

    def join_room(
        self, code: str, display_name: str, *, user_id: str | None = None
    ) -> AuthSessionResponse:
        clean_name = display_name.strip()
        if not clean_name:
            raise AppError(400, "INVALID_NAME", "Display name cannot be empty.")

        norm = normalize_code(code)
        ts = now_ms()
        player_id = str(uuid.uuid4())
        player_token = secrets.token_urlsafe(32)
        token_digest = hash_token(player_token)

        with self.db.transaction() as conn:
            room = conn.execute("SELECT id, code FROM rooms WHERE code = ?", (norm,)).fetchone()
            if not room:
                raise AppError(404, "ROOM_NOT_FOUND", "Room not found.")
            room_id = room["id"]
            conn.execute(
                """
                INSERT INTO players (
                    id, room_id, display_name, token_hash, team_id, user_id,
                    is_host, created_at, last_seen_at
                ) VALUES (?, ?, ?, ?, NULL, ?, 0, ?, ?)
                """,
                (player_id, room_id, clean_name, token_digest, user_id, ts, ts),
            )
            conn.execute("UPDATE rooms SET updated_at = ? WHERE id = ?", (ts, room_id))

        snapshot = self.build_snapshot(room_id, player_id)
        return AuthSessionResponse(
            room_code=room["code"],
            player_id=player_id,
            player_token=player_token,
            display_name=clean_name,
            is_host=False,
            snapshot=snapshot,
        )

    def authenticate(self, code: str, token: str | None) -> tuple[sqlite3.Row, sqlite3.Row]:
        if not token:
            raise AppError(401, "AUTH_REQUIRED", "Missing player token.")
        norm = normalize_code(code)
        digest = hash_token(token)
        ts = now_ms()
        with self.db.transaction() as conn:
            room = conn.execute("SELECT * FROM rooms WHERE code = ?", (norm,)).fetchone()
            if not room:
                raise AppError(404, "ROOM_NOT_FOUND", "Room not found.")
            player = conn.execute(
                "SELECT * FROM players WHERE room_id = ? AND token_hash = ?",
                (room["id"], digest),
            ).fetchone()
            if not player:
                raise AppError(401, "INVALID_TOKEN", "Invalid player session for this room.")
            conn.execute("UPDATE players SET last_seen_at = ? WHERE id = ?", (ts, player["id"]))
            return room, player

    def update_settings(self, room_id: str, player: sqlite3.Row, settings: GameSettings) -> None:
        if not player["is_host"]:
            raise AppError(403, "HOST_ONLY", "Only the host can change room settings.")
        ts = now_ms()
        with self.db.transaction() as conn:
            room = conn.execute("SELECT phase FROM rooms WHERE id = ?", (room_id,)).fetchone()
            if not room:
                raise AppError(404, "ROOM_NOT_FOUND", "Room not found.")
            if room["phase"] not in (RoomPhase.LOBBY.value, RoomPhase.TEAMS.value):
                raise AppError(
                    409,
                    "INVALID_PHASE",
                    "Settings can only be changed before the game starts.",
                )
            conn.execute(
                "UPDATE rooms SET settings_json = ?, updated_at = ? WHERE id = ?",
                (settings.model_dump_json(by_alias=True), ts, room_id),
            )

    def set_setup_phase(self, room_id: str, player: sqlite3.Row, target_phase: RoomPhase) -> None:
        if not player["is_host"]:
            raise AppError(403, "HOST_ONLY", "Only the host can change the setup phase.")
        ts = now_ms()
        with self.db.transaction() as conn:
            room = conn.execute("SELECT phase FROM rooms WHERE id = ?", (room_id,)).fetchone()
            if not room:
                raise AppError(404, "ROOM_NOT_FOUND", "Room not found.")
            if room["phase"] not in (RoomPhase.LOBBY.value, RoomPhase.TEAMS.value):
                raise AppError(409, "INVALID_PHASE", "Game has already started.")
            if target_phase == RoomPhase.TEAMS:
                cnt = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt FROM entries
                    WHERE room_id = ? AND removed_as_duplicate = 0
                    """,
                    (room_id,),
                ).fetchone()["cnt"]
                if cnt < 1:
                    raise AppError(
                        400, "NO_ENTRIES", "Add at least one entry before creating teams."
                    )
            conn.execute(
                "UPDATE rooms SET phase = ?, updated_at = ? WHERE id = ?",
                (target_phase.value, ts, room_id),
            )

    def transfer_host(self, room_id: str, actor_player: sqlite3.Row, target_player_id: str) -> None:
        if not actor_player["is_host"]:
            raise AppError(403, "HOST_ONLY", "Only the current host can transfer host role.")
        if target_player_id == actor_player["id"]:
            return

        ts = now_ms()
        with self.db.transaction() as conn:
            target = conn.execute(
                "SELECT id FROM players WHERE id = ? AND room_id = ?",
                (target_player_id, room_id),
            ).fetchone()
            if not target:
                raise AppError(404, "PLAYER_NOT_FOUND", "Target player not found in this room.")
            conn.execute("UPDATE players SET is_host = 0 WHERE room_id = ?", (room_id,))
            conn.execute(
                "UPDATE players SET is_host = 1, last_seen_at = ? WHERE id = ?",
                (ts, target_player_id),
            )
            conn.execute(
                "UPDATE rooms SET host_player_id = ?, updated_at = ? WHERE id = ?",
                (target_player_id, ts, room_id),
            )

    def claim_host(self, room_id: str, actor_player: sqlite3.Row) -> None:
        """Allow another player to take over host role if the current host went offline."""
        if actor_player["is_host"]:
            return

        ts = now_ms()
        with self.db.transaction() as conn:
            host = conn.execute(
                "SELECT id, last_seen_at FROM players WHERE room_id = ? AND is_host = 1 LIMIT 1",
                (room_id,),
            ).fetchone()
            if host is not None and ts - host["last_seen_at"] < self.host_stale_ms:
                raise AppError(
                    409,
                    "HOST_STILL_ACTIVE",
                    "The current host is still active.",
                )
            conn.execute("UPDATE players SET is_host = 0 WHERE room_id = ?", (room_id,))
            conn.execute(
                "UPDATE players SET is_host = 1, last_seen_at = ? WHERE id = ?",
                (ts, actor_player["id"]),
            )
            conn.execute(
                "UPDATE rooms SET host_player_id = ?, updated_at = ? WHERE id = ?",
                (actor_player["id"], ts, room_id),
            )

    def kick_player(
        self,
        room_id: str,
        actor_player: sqlite3.Row,
        target_player_id: str,
        delete_entries: bool = False,
    ) -> None:
        if not actor_player["is_host"]:
            raise AppError(403, "HOST_ONLY", "Only the host can remove players.")
        if target_player_id == actor_player["id"]:
            raise AppError(400, "CANNOT_KICK_SELF", "Host cannot remove themselves.")

        ts = now_ms()
        with self.db.transaction() as conn:
            room = conn.execute("SELECT phase FROM rooms WHERE id = ?", (room_id,)).fetchone()
            if not room:
                raise AppError(404, "ROOM_NOT_FOUND", "Room not found.")
            if room["phase"] not in (RoomPhase.LOBBY.value, RoomPhase.TEAMS.value):
                raise AppError(
                    409,
                    "INVALID_PHASE",
                    "Players can only be removed before the game starts.",
                )
            target = conn.execute(
                "SELECT id FROM players WHERE id = ? AND room_id = ?",
                (target_player_id, room_id),
            ).fetchone()
            if not target:
                raise AppError(404, "PLAYER_NOT_FOUND", "Player not found in this room.")

            if delete_entries:
                conn.execute(
                    "DELETE FROM entries WHERE room_id = ? AND author_player_id = ?",
                    (room_id, target_player_id),
                )
            conn.execute("DELETE FROM players WHERE id = ?", (target_player_id,))
            conn.execute("UPDATE rooms SET updated_at = ? WHERE id = ?", (ts, room_id))

    def create_rematch(self, room_id: str, actor_player: sqlite3.Row) -> str:
        """Clone players (keeping token hashes) and teams into a linked fresh room."""
        if not actor_player["is_host"]:
            raise AppError(403, "HOST_ONLY", "Only the host can start a rematch.")

        ts = now_ms()
        with self.db.transaction() as conn:
            old_room = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
            if not old_room:
                raise AppError(404, "ROOM_NOT_FOUND", "Room not found.")
            if old_room["phase"] != RoomPhase.FINISHED.value:
                raise AppError(
                    409,
                    "GAME_NOT_FINISHED",
                    "Rematch can only be started after the game finishes.",
                )
            if old_room["rematch_room_code"]:
                return old_room["rematch_room_code"]

            new_room_id = str(uuid.uuid4())
            new_code = self._allocate_unique_code(conn)

            conn.execute(
                """
                INSERT INTO rooms (
                    id, code, phase, host_player_id, owner_user_id, settings_json,
                    current_round, active_team_index, active_turn_id,
                    parent_room_id, rematch_room_code, created_at, updated_at
                ) VALUES (?, ?, 'LOBBY', NULL, ?, ?, 1, 0, NULL, ?, NULL, ?, ?)
                """,
                (
                    new_room_id,
                    new_code,
                    old_room["owner_user_id"],
                    old_room["settings_json"],
                    room_id,
                    ts,
                    ts,
                ),
            )

            # Clone draft teams so team names and assignments carry over as defaults
            old_teams = conn.execute(
                "SELECT id, position, name FROM teams WHERE room_id = ? ORDER BY position ASC",
                (room_id,),
            ).fetchall()
            team_map: dict[str, str] = {}
            for team in old_teams:
                new_team_id = str(uuid.uuid4())
                team_map[team["id"]] = new_team_id
                conn.execute(
                    "INSERT INTO teams (id, room_id, position, name) VALUES (?, ?, ?, ?)",
                    (new_team_id, new_room_id, team["position"], team["name"]),
                )

            old_players = conn.execute(
                "SELECT * FROM players WHERE room_id = ? ORDER BY created_at ASC",
                (room_id,),
            ).fetchall()
            new_host_id: str | None = None
            for p in old_players:
                new_pid = str(uuid.uuid4())
                mapped_team = team_map.get(p["team_id"]) if p["team_id"] else None
                if p["is_host"]:
                    new_host_id = new_pid
                conn.execute(
                    """
                    INSERT INTO players (
                        id, room_id, display_name, token_hash, team_id, user_id,
                        is_host, created_at, last_seen_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_pid,
                        new_room_id,
                        p["display_name"],
                        p["token_hash"],
                        mapped_team,
                        p["user_id"],
                        p["is_host"],
                        ts,
                        ts,
                    ),
                )

            conn.execute(
                "UPDATE rooms SET host_player_id = ? WHERE id = ?",
                (new_host_id, new_room_id),
            )
            conn.execute(
                "UPDATE rooms SET rematch_room_code = ?, updated_at = ? WHERE id = ?",
                (new_code, ts, room_id),
            )
            return new_code

    def build_snapshot(self, room_id: str, viewer_player_id: str) -> RoomSnapshot:
        """Build a viewer-scoped RoomSnapshot (never leaks secrets to spectators)."""
        # Ensure expired turns are closed before reading state.
        self._expire_active_turn_if_needed(room_id)

        ts = now_ms()
        with self.db.read() as conn:
            room = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
            if not room:
                raise AppError(404, "ROOM_NOT_FOUND", "Room not found.")

            settings = parse_settings(room["settings_json"])
            phase = RoomPhase(room["phase"])

            player_rows = conn.execute(
                """
                SELECT p.id, p.display_name, p.is_host, p.team_id, p.user_id, p.last_seen_at,
                       u.role AS user_role,
                       COALESCE(e.cnt, 0) AS entry_count
                FROM players p
                LEFT JOIN users u ON u.id = p.user_id
                LEFT JOIN (
                    SELECT author_player_id, COUNT(*) AS cnt
                    FROM entries
                    WHERE room_id = ? AND removed_as_duplicate = 0
                    GROUP BY author_player_id
                ) e ON e.author_player_id = p.id
                WHERE p.room_id = ?
                ORDER BY p.created_at ASC
                """,
                (room_id, room_id),
            ).fetchall()

            players: list[PlayerSummary] = []
            me: PlayerSummary | None = None
            players_by_id: dict[str, PlayerSummary] = {}
            host_last_seen_at: int | None = None
            for row in player_rows:
                summary = PlayerSummary(
                    id=row["id"],
                    display_name=row["display_name"],
                    is_host=bool(row["is_host"]),
                    team_id=row["team_id"],
                    entry_count=row["entry_count"],
                    user_id=row["user_id"],
                    user_role=row["user_role"],
                )
                players.append(summary)
                players_by_id[summary.id] = summary
                if summary.is_host:
                    host_last_seen_at = row["last_seen_at"]
                if summary.id == viewer_player_id:
                    me = summary

            if me is None:
                raise AppError(401, "INVALID_TOKEN", "Player not found in room.")

            team_rows = conn.execute(
                "SELECT id, position, name FROM teams WHERE room_id = ? ORDER BY position ASC",
                (room_id,),
            ).fetchall()
            teams: list[TeamSummary] = []
            teams_by_id: dict[str, TeamSummary] = {}
            for row in team_rows:
                member_ids = [p.id for p in players if p.team_id == row["id"]]
                team = TeamSummary(
                    id=row["id"],
                    position=row["position"],
                    name=row["name"],
                    player_ids=member_ids,
                )
                teams.append(team)
                teams_by_id[team.id] = team

            counts_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_entries,
                    SUM(CASE WHEN removed_as_duplicate = 0 THEN 1 ELSE 0 END) AS active_entries
                FROM entries
                WHERE room_id = ?
                """,
                (room_id,),
            ).fetchone()
            total_entries = counts_row["total_entries"] or 0
            active_entries_count = counts_row["active_entries"] or 0

            my_entries: list[OwnEntry] = []
            if phase in (RoomPhase.LOBBY, RoomPhase.TEAMS):
                own_rows = conn.execute(
                    """
                    SELECT id, text, created_at
                    FROM entries
                    WHERE room_id = ? AND author_player_id = ? AND removed_as_duplicate = 0
                    ORDER BY created_at DESC
                    """,
                    (room_id, viewer_player_id),
                ).fetchall()
                my_entries = [
                    OwnEntry(id=r["id"], text=r["text"], created_at=r["created_at"])
                    for r in own_rows
                ]

            current_round = room["current_round"]
            active_team_index = room["active_team_index"]

            remaining_entries_in_round = 0
            if phase in (RoomPhase.PLAYING, RoomPhase.ROUND_SUMMARY):
                remaining_entries_in_round = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM entries e
                    WHERE e.room_id = ?
                      AND e.removed_as_duplicate = 0
                      AND e.id NOT IN (
                          SELECT te.entry_id
                          FROM turn_events te
                          WHERE te.room_id = ?
                            AND te.round_number = ?
                            AND te.final_outcome = 'GUESSED'
                      )
                    """,
                    (room_id, room_id, current_round),
                ).fetchone()["cnt"]

            active_turn: TurnView | None = None
            can_control_turn = False
            if room["active_turn_id"]:
                turn_row = conn.execute(
                    "SELECT * FROM turns WHERE id = ?", (room["active_turn_id"],)
                ).fetchone()
                if turn_row:
                    turn_status = TurnStatus(turn_row["status"])
                    is_presenter = turn_row["presenter_player_id"] == viewer_player_id
                    can_control_turn = is_presenter or me.is_host
                    team_name = (
                        teams_by_id[turn_row["team_id"]].name
                        if turn_row["team_id"] in teams_by_id
                        else ""
                    )
                    presenter_name = (
                        players_by_id[turn_row["presenter_player_id"]].display_name
                        if turn_row["presenter_player_id"] in players_by_id
                        else None
                    )
                    event_rows = conn.execute(
                        """
                        SELECT te.*, e.text AS entry_text,
                               e.removed_as_duplicate AS entry_removed
                        FROM turn_events te
                        JOIN entries e ON e.id = te.entry_id
                        WHERE te.turn_id = ?
                        ORDER BY te.sequence_index ASC
                        """,
                        (turn_row["id"],),
                    ).fetchall()

                    guessed_count = sum(
                        1 for r in event_rows if r["final_outcome"] == TurnOutcome.GUESSED.value
                    )
                    skipped_count = sum(
                        1
                        for r in event_rows
                        if r["final_outcome"]
                        in (TurnOutcome.SKIPPED.value, TurnOutcome.TIMEOUT.value)
                    )

                    current_entry: CurrentEntryView | None = None
                    visible_events: list[TurnEventSummary] = []

                    if turn_status == TurnStatus.ACTIVE:
                        # ANTI-SPOILER: Only the active presenter receives the secret word.
                        if is_presenter:
                            open_event = next(
                                (r for r in reversed(event_rows) if r["final_outcome"] is None),
                                None,
                            )
                            if open_event is not None:
                                current_entry = CurrentEntryView(
                                    event_id=open_event["id"],
                                    text=open_event["entry_text"],
                                )
                    elif turn_status == TurnStatus.SUMMARY:
                        visible_events = [
                            TurnEventSummary(
                                event_id=r["id"],
                                entry_id=r["entry_id"],
                                text=r["entry_text"],
                                sequence_index=r["sequence_index"],
                                initial_outcome=(
                                    TurnOutcome(r["initial_outcome"])
                                    if r["initial_outcome"]
                                    else None
                                ),
                                final_outcome=(
                                    TurnOutcome(r["final_outcome"]) if r["final_outcome"] else None
                                ),
                                guessed=r["final_outcome"] == TurnOutcome.GUESSED.value,
                                was_corrected=bool(r["was_corrected"]),
                                entry_removed=bool(r["entry_removed"]),
                                duration_ms=r["duration_ms"],
                            )
                            for r in event_rows
                        ]

                    active_turn = TurnView(
                        id=turn_row["id"],
                        round_number=turn_row["round_number"],
                        turn_number=turn_row["turn_number"],
                        team_id=turn_row["team_id"],
                        team_name=team_name,
                        presenter_player_id=turn_row["presenter_player_id"],
                        presenter_name=presenter_name,
                        status=turn_status,
                        duration_ms=turn_row["duration_ms"],
                        penalty_ms=turn_row["penalty_ms"],
                        started_at=turn_row["started_at"],
                        ends_at=turn_row["ends_at"],
                        ended_at=turn_row["ended_at"],
                        ended_reason=(
                            EndedReason(turn_row["ended_reason"])
                            if turn_row["ended_reason"]
                            else None
                        ),
                        guessed_count=guessed_count,
                        skipped_count=skipped_count,
                        current_entry=current_entry,
                        events=visible_events,
                    )

            can_review_previous_turn = False
            if (phase == RoomPhase.PLAYING and active_turn is None) or (
                phase == RoomPhase.ROUND_SUMMARY
            ):
                last_completed = conn.execute(
                    """
                    SELECT id, presenter_player_id
                    FROM turns
                    WHERE room_id = ? AND round_number = ? AND status = 'COMPLETED'
                    ORDER BY turn_number DESC
                    LIMIT 1
                    """,
                    (room_id, current_round),
                ).fetchone()
                if last_completed is not None and (
                    me.is_host or last_completed["presenter_player_id"] == viewer_player_id
                ):
                    can_review_previous_turn = True

            parent_room_code: str | None = None
            if room["parent_room_id"]:
                parent_row = conn.execute(
                    "SELECT code FROM rooms WHERE id = ?", (room["parent_room_id"],)
                ).fetchone()
                if parent_row:
                    parent_room_code = parent_row["code"]

            can_claim_host = (
                not me.is_host
                and host_last_seen_at is not None
                and (ts - host_last_seen_at) >= self.host_stale_ms
            )

            scores, totals = _compute_score_matrix(
                conn,
                room_id=room_id,
                teams=teams,
                num_rounds=settings.number_of_rounds,
                current_round=current_round,
                phase=phase,
            )

        return RoomSnapshot(
            room_id=room_id,
            code=room["code"],
            phase=phase,
            server_now=ts,
            me=me,
            settings=settings,
            players=players,
            teams=teams,
            total_entries=total_entries,
            active_entries_count=active_entries_count,
            my_entries=my_entries,
            current_round=current_round,
            active_team_index=active_team_index,
            remaining_entries_in_round=remaining_entries_in_round,
            active_turn=active_turn,
            can_review_previous_turn=can_review_previous_turn,
            can_control_turn=can_control_turn,
            can_claim_host=can_claim_host,
            parent_room_code=parent_room_code,
            rematch_room_code=room["rematch_room_code"],
            scores=scores,
            totals=totals,
        )

    def _expire_active_turn_if_needed(self, room_id: str) -> bool:
        """Lazily expire an ACTIVE turn if its server deadline has already passed."""
        ts = now_ms()
        with self.db.transaction() as conn:
            room = conn.execute(
                "SELECT active_turn_id FROM rooms WHERE id = ?", (room_id,)
            ).fetchone()
            if not room or not room["active_turn_id"]:
                return False
            turn = conn.execute(
                "SELECT * FROM turns WHERE id = ?", (room["active_turn_id"],)
            ).fetchone()
            if not turn or turn["status"] != TurnStatus.ACTIVE.value:
                return False
            if ts < turn["ends_at"]:
                return False

            end_ts = turn["ends_at"]
            open_events = conn.execute(
                "SELECT id, shown_at FROM turn_events WHERE turn_id = ? AND final_outcome IS NULL",
                (turn["id"],),
            ).fetchall()
            for ev in open_events:
                dur = max(0, end_ts - ev["shown_at"])
                conn.execute(
                    """
                    UPDATE turn_events
                    SET initial_outcome = 'TIMEOUT',
                        final_outcome = 'TIMEOUT',
                        resolved_at = ?,
                        duration_ms = ?
                    WHERE id = ?
                    """,
                    (end_ts, dur, ev["id"]),
                )
            conn.execute(
                """
                UPDATE turns
                SET status = 'SUMMARY', ended_at = ?, ended_reason = 'TIMEOUT'
                WHERE id = ?
                """,
                (end_ts, turn["id"]),
            )
            conn.execute("UPDATE rooms SET updated_at = ? WHERE id = ?", (ts, room_id))
            return True


def _compute_score_matrix(
    conn: sqlite3.Connection,
    *,
    room_id: str,
    teams: list[TeamSummary],
    num_rounds: int,
    current_round: int,
    phase: RoomPhase,
) -> tuple[list[list[int | None]], list[int]]:
    if not teams:
        return [], []

    team_index_by_id = {team.id: idx for idx, team in enumerate(teams)}
    started = phase in (RoomPhase.PLAYING, RoomPhase.ROUND_SUMMARY, RoomPhase.FINISHED)
    scores: list[list[int | None]] = []
    for r in range(1, num_rounds + 1):
        if started and (r <= current_round or phase == RoomPhase.FINISHED):
            scores.append([0 for _ in teams])
        else:
            scores.append([None for _ in teams])

    rows = conn.execute(
        """
        SELECT t.round_number, t.team_id, COUNT(*) AS pts
        FROM turn_events te
        JOIN turns t ON t.id = te.turn_id
        WHERE te.room_id = ? AND te.final_outcome = 'GUESSED'
        GROUP BY t.round_number, t.team_id
        """,
        (room_id,),
    ).fetchall()

    for row in rows:
        r_idx = row["round_number"] - 1
        t_idx = team_index_by_id.get(row["team_id"])
        if 0 <= r_idx < len(scores) and t_idx is not None:
            scores[r_idx][t_idx] = row["pts"]

    totals = [sum(scores[r][t_idx] or 0 for r in range(len(scores))) for t_idx in range(len(teams))]
    return scores, totals
