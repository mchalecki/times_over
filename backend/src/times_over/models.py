from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )


class DuplicatePolicy(StrEnum):
    DONT_ALLOW = "dont_allow"
    REMOVE_SILENTLY = "remove_silently"


class RoomPhase(StrEnum):
    LOBBY = "LOBBY"
    TEAMS = "TEAMS"
    PLAYING = "PLAYING"
    ROUND_SUMMARY = "ROUND_SUMMARY"
    FINISHED = "FINISHED"


class TurnStatus(StrEnum):
    ACTIVE = "ACTIVE"
    SUMMARY = "SUMMARY"
    COMPLETED = "COMPLETED"


class TurnOutcome(StrEnum):
    GUESSED = "GUESSED"
    SKIPPED = "SKIPPED"
    TIMEOUT = "TIMEOUT"


class EndedReason(StrEnum):
    TIMEOUT = "TIMEOUT"
    DECK_EMPTY = "DECK_EMPTY"
    MANUAL = "MANUAL"


class GameSettings(CamelModel):
    number_of_teams: int = Field(default=2, ge=2, le=12)
    number_of_rounds: int = Field(default=3, ge=1, le=10)
    seconds_per_try: int = Field(default=30, ge=5, le=300)
    seconds_subtracted_for_skip: int = Field(default=0, ge=0, le=60)
    duplicate_policy: DuplicatePolicy = DuplicatePolicy.DONT_ALLOW
    suggested_entries_per_player: int | None = Field(default=3, ge=1, le=50)


# --- Requests ---


class CreateRoomRequest(CamelModel):
    display_name: str = Field(min_length=1, max_length=40)
    settings: GameSettings | None = None


class JoinRoomRequest(CamelModel):
    display_name: str = Field(min_length=1, max_length=40)


class UpdateSettingsRequest(CamelModel):
    settings: GameSettings


class AddEntryRequest(CamelModel):
    text: str = Field(min_length=1, max_length=120)
    allow_similar: bool = False


class UpdateEntryRequest(CamelModel):
    text: str = Field(min_length=1, max_length=120)


class SetPhaseRequest(CamelModel):
    phase: Literal[RoomPhase.LOBBY, RoomPhase.TEAMS]


class TeamSetupItem(CamelModel):
    name: str = Field(default="", max_length=40)
    player_ids: list[str] = Field(default_factory=list)


class StartGameRequest(CamelModel):
    teams: list[TeamSetupItem] = Field(min_length=2, max_length=12)


class TurnActionRequest(CamelModel):
    action: Literal["GUESS", "SKIP", "END_EARLY", "TAKEOVER"]


class ToggleTurnEventRequest(CamelModel):
    guessed: bool | None = None


# --- View & Response Models ---


class PublicRoomInfo(CamelModel):
    code: str
    phase: RoomPhase
    player_count: int
    entry_count: int


class PlayerSummary(CamelModel):
    id: str
    display_name: str
    is_host: bool
    team_id: str | None = None
    entry_count: int = 0
    user_id: str | None = None
    user_role: str | None = None


class TeamSummary(CamelModel):
    id: str
    position: int
    name: str
    player_ids: list[str] = Field(default_factory=list)


class OwnEntry(CamelModel):
    id: str
    text: str
    created_at: int


class CurrentEntryView(CamelModel):
    event_id: str
    text: str


class TurnEventSummary(CamelModel):
    event_id: str
    entry_id: str
    text: str
    sequence_index: int
    initial_outcome: TurnOutcome | None = None
    final_outcome: TurnOutcome | None = None
    guessed: bool
    was_corrected: bool
    entry_removed: bool = False
    duration_ms: int | None = None


class TurnView(CamelModel):
    id: str
    round_number: int
    turn_number: int
    team_id: str
    team_name: str
    presenter_player_id: str | None = None
    presenter_name: str | None = None
    status: TurnStatus
    duration_ms: int
    penalty_ms: int
    started_at: int
    ends_at: int
    ended_at: int | None = None
    ended_reason: EndedReason | None = None
    guessed_count: int = 0
    skipped_count: int = 0
    current_entry: CurrentEntryView | None = None
    events: list[TurnEventSummary] = Field(default_factory=list)


class RoomSnapshot(CamelModel):
    room_id: str
    code: str
    phase: RoomPhase
    server_now: int
    me: PlayerSummary
    settings: GameSettings
    players: list[PlayerSummary]
    teams: list[TeamSummary]
    total_entries: int
    active_entries_count: int
    my_entries: list[OwnEntry] = Field(default_factory=list)
    current_round: int
    active_team_index: int
    remaining_entries_in_round: int
    active_turn: TurnView | None = None
    can_review_previous_turn: bool = False
    can_control_turn: bool = False
    can_claim_host: bool = False
    parent_room_code: str | None = None
    rematch_room_code: str | None = None
    scores: list[list[int | None]] = Field(default_factory=list)
    totals: list[int] = Field(default_factory=list)


class AuthSessionResponse(CamelModel):
    room_code: str
    player_id: str
    player_token: str
    display_name: str
    is_host: bool
    snapshot: RoomSnapshot


# --- Post-Game Statistics Models ---


class EntryStat(CamelModel):
    entry_id: str
    text: str
    author_name: str | None = None
    skips: int
    timeouts: int
    guesses: int
    total_attempts: int
    total_duration_ms: int
    avg_duration_ms: int | None = None
    was_corrected_count: int


class AuthorStat(CamelModel):
    player_id: str | None = None
    display_name: str
    entries_count: int
    total_skips: int
    total_timeouts: int
    avg_skips_per_entry: float
    avg_solve_ms: int | None = None
    hardest_entry_text: str | None = None


class FastestGuessStat(CamelModel):
    entry_id: str
    text: str
    author_name: str | None = None
    round_number: int
    team_name: str
    presenter_name: str | None = None
    duration_ms: int


class RoundStat(CamelModel):
    round_number: int
    total_turns: int
    total_guesses: int
    total_skips: int
    total_timeouts: int
    avg_guess_ms: int | None = None
    total_corrections: int


class PresenterStat(CamelModel):
    player_id: str
    display_name: str
    turns_count: int
    guessed_count: int
    skipped_count: int
    avg_guess_ms: int | None = None


class PartyAward(CamelModel):
    code: Literal[
        "NIGHTMARE_MAKER",
        "UNSTOPPABLE_WORD",
        "LIGHTNING_ROUND",
        "SHARPSHOOTER",
        "TABLE_LAWYER",
    ]
    winner_name: str
    metric_value: str
    params: dict[str, str | int | float] = Field(default_factory=dict)


class RoomStats(CamelModel):
    room_code: str
    phase: RoomPhase
    total_rounds: int
    total_turns: int
    total_entries: int
    total_guesses: int
    total_skips: int
    total_timeouts: int
    total_corrections: int
    teams: list[TeamSummary]
    scores: list[list[int]]
    totals: list[int]
    winners: list[str]
    awards: list[PartyAward] = Field(default_factory=list)
    hardest_entries: list[EntryStat]
    author_stats: list[AuthorStat]
    fastest_guesses: list[FastestGuessStat]
    round_stats: list[RoundStat]
    presenter_stats: list[PresenterStat]


# --- Persistent Users, Roles & Auth Models ---


class RoleInfo(CamelModel):
    slug: str
    name: str
    description: str
    sort_order: int = 100


class UserProfile(CamelModel):
    id: str
    email: str
    display_name: str
    avatar_url: str | None = None
    role: str
    is_primary_admin: bool = False
    created_at: int
    last_login_at: int | None = None


class AuthStatusResponse(CamelModel):
    google_oauth_enabled: bool
    dev_auth_enabled: bool = False
    user: UserProfile | None = None


class UpdateProfileRequest(CamelModel):
    display_name: str = Field(min_length=1, max_length=40)


class DevLoginRequest(CamelModel):
    email: str = Field(min_length=3, max_length=120)
    display_name: str | None = Field(default=None, max_length=40)


class AdminUserItem(CamelModel):
    id: str
    email: str
    display_name: str
    avatar_url: str | None = None
    role: str
    is_primary_admin: bool
    has_logged_in: bool
    rooms_created_count: int = 0
    active_sessions_count: int = 0
    created_at: int
    last_login_at: int | None = None


class AdminUsersResponse(CamelModel):
    roles: list[RoleInfo]
    users: list[AdminUserItem]


class AdminRevokeSessionsResponse(CamelModel):
    revoked_count: int
    roles: list[RoleInfo]
    users: list[AdminUserItem]


class AdminRoomItem(CamelModel):
    code: str
    phase: RoomPhase
    player_count: int
    entry_count: int
    current_round: int
    total_rounds: int
    owner_display_name: str | None = None
    active_connections: int = 0
    created_at: int
    updated_at: int


class AdminRoomsResponse(CamelModel):
    total_rooms: int
    active_sse_connections: int
    rooms: list[AdminRoomItem]


class UpdateUserRoleRequest(CamelModel):
    role: str = Field(min_length=1, max_length=40)


class PreassignUserRequest(CamelModel):
    email: str = Field(min_length=3, max_length=120)
    display_name: str | None = Field(default=None, max_length=40)
    role: str = Field(default="super_user", min_length=1, max_length=40)
