export type DuplicatePolicy = 'dont_allow' | 'remove_silently';
export type RoomPhase = 'LOBBY' | 'TEAMS' | 'PLAYING' | 'ROUND_SUMMARY' | 'FINISHED';
export type TurnStatus = 'ACTIVE' | 'SUMMARY' | 'COMPLETED';
export type TurnOutcome = 'GUESSED' | 'SKIPPED' | 'TIMEOUT';
export type EndedReason = 'TIMEOUT' | 'DECK_EMPTY' | 'MANUAL';

export interface GameSettings {
  numberOfTeams: number;
  numberOfRounds: number;
  secondsPerTry: number;
  secondsSubtractedForSkip: number;
  duplicatePolicy: DuplicatePolicy;
  suggestedEntriesPerPlayer: number | null;
}

export const defaultSettings: GameSettings = {
  numberOfTeams: 2,
  numberOfRounds: 3,
  secondsPerTry: 30,
  secondsSubtractedForSkip: 0,
  duplicatePolicy: 'dont_allow',
  suggestedEntriesPerPlayer: 3,
};

export interface PublicRoomInfo {
  code: string;
  phase: RoomPhase;
  playerCount: number;
  entryCount: number;
}

export interface PlayerSummary {
  id: string;
  displayName: string;
  isHost: boolean;
  teamId: string | null;
  entryCount: number;
  userId?: string | null;
  userRole?: string | null;
}

export interface TeamSummary {
  id: string;
  position: number;
  name: string;
  playerIds: string[];
}

export interface OwnEntry {
  id: string;
  text: string;
  createdAt: number;
}

export interface CurrentEntryView {
  eventId: string;
  text: string;
}

export interface TurnEventSummary {
  eventId: string;
  entryId: string;
  text: string;
  sequenceIndex: number;
  initialOutcome: TurnOutcome | null;
  finalOutcome: TurnOutcome | null;
  guessed: boolean;
  wasCorrected: boolean;
  entryRemoved: boolean;
  durationMs: number | null;
}

export interface TurnView {
  id: string;
  roundNumber: number;
  turnNumber: number;
  teamId: string;
  teamName: string;
  presenterPlayerId: string | null;
  presenterName: string | null;
  status: TurnStatus;
  durationMs: number;
  penaltyMs: number;
  startedAt: number;
  endsAt: number;
  endedAt: number | null;
  endedReason: EndedReason | null;
  guessedCount: number;
  skippedCount: number;
  currentEntry: CurrentEntryView | null;
  events: TurnEventSummary[];
}

export interface RoomSnapshot {
  roomId: string;
  code: string;
  phase: RoomPhase;
  serverNow: number;
  me: PlayerSummary;
  settings: GameSettings;
  players: PlayerSummary[];
  teams: TeamSummary[];
  totalEntries: number;
  activeEntriesCount: number;
  myEntries: OwnEntry[];
  currentRound: number;
  activeTeamIndex: number;
  remainingEntriesInRound: number;
  activeTurn: TurnView | null;
  canReviewPreviousTurn: boolean;
  canControlTurn: boolean;
  canClaimHost: boolean;
  parentRoomCode: string | null;
  rematchRoomCode: string | null;
  scores: Array<Array<number | null>>;
  totals: number[];
}

export interface AuthSessionResponse {
  roomCode: string;
  playerId: string;
  playerToken: string;
  displayName: string;
  isHost: boolean;
  snapshot: RoomSnapshot;
}

export interface StoredPlayerSession {
  roomCode: string;
  playerId: string;
  playerToken: string;
  displayName: string;
}

export interface EntryStat {
  entryId: string;
  text: string;
  authorName: string | null;
  skips: number;
  timeouts: number;
  guesses: number;
  totalAttempts: number;
  totalDurationMs: number;
  avgDurationMs: number | null;
  wasCorrectedCount: number;
}

export interface AuthorStat {
  playerId: string | null;
  displayName: string;
  entriesCount: number;
  totalSkips: number;
  totalTimeouts: number;
  avgSkipsPerEntry: number;
  avgSolveMs: number | null;
  hardestEntryText: string | null;
}

export interface FastestGuessStat {
  entryId: string;
  text: string;
  authorName: string | null;
  roundNumber: number;
  teamName: string;
  presenterName: string | null;
  durationMs: number;
}

export interface RoundStat {
  roundNumber: number;
  totalTurns: number;
  totalGuesses: number;
  totalSkips: number;
  totalTimeouts: number;
  avgGuessMs: number | null;
  totalCorrections: number;
}

export interface PresenterStat {
  playerId: string;
  displayName: string;
  turnsCount: number;
  guessedCount: number;
  skippedCount: number;
  avgGuessMs: number | null;
}

export type PartyAwardCode =
  | 'NIGHTMARE_MAKER'
  | 'UNSTOPPABLE_WORD'
  | 'LIGHTNING_ROUND'
  | 'SHARPSHOOTER'
  | 'TABLE_LAWYER';

export interface PartyAward {
  code: PartyAwardCode;
  winnerName: string;
  metricValue: string;
  params: Record<string, string | number>;
}

export interface RoomStats {
  roomCode: string;
  phase: RoomPhase;
  totalRounds: number;
  totalTurns: number;
  totalEntries: number;
  totalGuesses: number;
  totalSkips: number;
  totalTimeouts: number;
  totalCorrections: number;
  teams: TeamSummary[];
  scores: number[][];
  totals: number[];
  winners: string[];
  awards: PartyAward[];
  hardestEntries: EntryStat[];
  authorStats: AuthorStat[];
  fastestGuesses: FastestGuessStat[];
  roundStats: RoundStat[];
  presenterStats: PresenterStat[];
}

export interface RoleInfo {
  slug: string;
  name: string;
  description: string;
  sortOrder: number;
}

export interface UserProfile {
  id: string;
  email: string;
  displayName: string;
  avatarUrl: string | null;
  role: string;
  isPrimaryAdmin: boolean;
  createdAt: number;
  lastLoginAt: number | null;
}

export interface AuthStatusResponse {
  googleOauthEnabled: boolean;
  devAuthEnabled: boolean;
  user: UserProfile | null;
}

export interface AdminUserItem {
  id: string;
  email: string;
  displayName: string;
  avatarUrl: string | null;
  role: string;
  isPrimaryAdmin: boolean;
  hasLoggedIn: boolean;
  roomsCreatedCount: number;
  activeSessionsCount: number;
  createdAt: number;
  lastLoginAt: number | null;
}

export interface AdminUsersResponse {
  roles: RoleInfo[];
  users: AdminUserItem[];
}

export interface AdminRevokeSessionsResponse {
  revokedCount: number;
  roles: RoleInfo[];
  users: AdminUserItem[];
}

export interface AdminRoomItem {
  code: string;
  phase: RoomPhase;
  playerCount: number;
  entryCount: number;
  currentRound: number;
  totalRounds: number;
  ownerDisplayName: string | null;
  activeConnections: number;
  createdAt: number;
  updatedAt: number;
}

export interface AdminRoomsResponse {
  totalRooms: number;
  activeSseConnections: number;
  rooms: AdminRoomItem[];
}
