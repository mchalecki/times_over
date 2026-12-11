import type {
  AdminRevokeSessionsResponse,
  AdminRoomsResponse,
  AdminUsersResponse,
  AuthSessionResponse,
  AuthStatusResponse,
  GameSettings,
  PublicRoomInfo,
  RoomSnapshot,
  RoomStats,
  UserProfile,
} from '../types/api';

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  playerToken?: string,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (playerToken) {
    headers.set('X-Player-Token', playerToken);
  }

  const res = await fetch(path, { credentials: 'same-origin', ...options, headers });
  if (!res.ok) {
    let code = 'HTTP_ERROR';
    let message = `HTTP ${res.status}`;
    try {
      const payload = (await res.json()) as { code?: string; message?: string; detail?: string };
      code = payload.code ?? code;
      message = payload.message ?? payload.detail ?? message;
    } catch {
      // Ignore JSON parse errors on error response
    }
    throw new ApiError(res.status, code, message);
  }
  return (await res.json()) as T;
}

export const api = {
  createRoom(displayName: string, settings?: GameSettings): Promise<AuthSessionResponse> {
    return request('/api/rooms', {
      method: 'POST',
      body: JSON.stringify({ displayName, settings }),
    });
  },

  getPublicRoom(code: string): Promise<PublicRoomInfo> {
    return request(`/api/rooms/${encodeURIComponent(code.trim().toUpperCase())}/public`);
  },

  joinRoom(code: string, displayName: string): Promise<AuthSessionResponse> {
    return request(`/api/rooms/${encodeURIComponent(code.trim().toUpperCase())}/join`, {
      method: 'POST',
      body: JSON.stringify({ displayName }),
    });
  },

  getState(code: string, token: string): Promise<RoomSnapshot> {
    return request(`/api/rooms/${encodeURIComponent(code)}/state`, {}, token);
  },

  updateSettings(code: string, token: string, settings: GameSettings): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/settings`,
      { method: 'PATCH', body: JSON.stringify({ settings }) },
      token,
    );
  },

  setPhase(code: string, token: string, phase: 'LOBBY' | 'TEAMS'): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/phase`,
      { method: 'POST', body: JSON.stringify({ phase }) },
      token,
    );
  },

  addEntry(
    code: string,
    token: string,
    text: string,
    allowSimilar = false,
  ): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/entries`,
      { method: 'POST', body: JSON.stringify({ text, allowSimilar }) },
      token,
    );
  },

  updateEntry(code: string, token: string, entryId: string, text: string): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/entries/${encodeURIComponent(entryId)}`,
      { method: 'PATCH', body: JSON.stringify({ text }) },
      token,
    );
  },

  removeMidgameEntry(code: string, token: string, entryId: string): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/entries/${encodeURIComponent(entryId)}/remove`,
      { method: 'POST' },
      token,
    );
  },

  transferHost(code: string, token: string, playerId: string): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/players/${encodeURIComponent(playerId)}/make-host`,
      { method: 'POST' },
      token,
    );
  },

  claimHost(code: string, token: string): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/claim-host`,
      { method: 'POST' },
      token,
    );
  },

  kickPlayer(
    code: string,
    token: string,
    playerId: string,
    deleteEntries = false,
  ): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/players/${encodeURIComponent(playerId)}?deleteEntries=${deleteEntries ? 'true' : 'false'}`,
      { method: 'DELETE' },
      token,
    );
  },

  createRematch(code: string, token: string): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/rematch`,
      { method: 'POST' },
      token,
    );
  },

  deleteEntry(code: string, token: string, entryId: string): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/entries/${encodeURIComponent(entryId)}`,
      { method: 'DELETE' },
      token,
    );
  },

  clearEntries(code: string, token: string): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/entries`,
      { method: 'DELETE' },
      token,
    );
  },

  startGame(
    code: string,
    token: string,
    teams: Array<{ name: string; playerIds: string[] }>,
  ): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/start`,
      { method: 'POST', body: JSON.stringify({ teams }) },
      token,
    );
  },

  startTurn(code: string, token: string): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/turns/start`,
      { method: 'POST' },
      token,
    );
  },

  turnAction(
    code: string,
    token: string,
    turnId: string,
    action: 'GUESS' | 'SKIP' | 'END_EARLY' | 'TAKEOVER',
  ): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/turns/${encodeURIComponent(turnId)}/action`,
      { method: 'POST', body: JSON.stringify({ action }) },
      token,
    );
  },

  toggleTurnEvent(
    code: string,
    token: string,
    turnId: string,
    eventId: string,
    guessed?: boolean,
  ): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/turns/${encodeURIComponent(turnId)}/events/${encodeURIComponent(eventId)}/toggle`,
      {
        method: 'POST',
        body: JSON.stringify(guessed === undefined ? {} : { guessed }),
      },
      token,
    );
  },

  closeTurn(code: string, token: string, turnId: string): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/turns/${encodeURIComponent(turnId)}/close`,
      { method: 'POST' },
      token,
    );
  },

  reopenPreviousTurn(code: string, token: string): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/turns/reopen-previous`,
      { method: 'POST' },
      token,
    );
  },

  advanceRound(code: string, token: string): Promise<RoomSnapshot> {
    return request(
      `/api/rooms/${encodeURIComponent(code)}/rounds/next`,
      { method: 'POST' },
      token,
    );
  },

  getStats(code: string, token: string): Promise<RoomStats> {
    return request(`/api/rooms/${encodeURIComponent(code)}/stats`, {}, token);
  },

  getAuthMe(): Promise<AuthStatusResponse> {
    return request('/api/auth/me');
  },

  updateProfile(displayName: string): Promise<UserProfile> {
    return request('/api/auth/me', {
      method: 'PATCH',
      body: JSON.stringify({ displayName }),
    });
  },

  logout(): Promise<{ ok: boolean }> {
    return request('/api/auth/logout', { method: 'POST' });
  },

  devLogin(email: string, displayName?: string): Promise<UserProfile> {
    return request('/api/auth/dev-login', {
      method: 'POST',
      body: JSON.stringify({ email, displayName }),
    });
  },

  getAdminUsers(): Promise<AdminUsersResponse> {
    return request('/api/admin/users');
  },

  updateUserRole(userId: string, role: string): Promise<AdminUsersResponse> {
    return request(`/api/admin/users/${encodeURIComponent(userId)}/role`, {
      method: 'PATCH',
      body: JSON.stringify({ role }),
    });
  },

  preassignUser(
    email: string,
    role: string,
    displayName?: string,
  ): Promise<AdminUsersResponse> {
    return request('/api/admin/users/preassign', {
      method: 'POST',
      body: JSON.stringify({ email, role, displayName: displayName || undefined }),
    });
  },

  deletePreassignedUser(userId: string): Promise<AdminUsersResponse> {
    return request(`/api/admin/users/${encodeURIComponent(userId)}`, {
      method: 'DELETE',
    });
  },

  revokeUserSessions(userId: string): Promise<AdminRevokeSessionsResponse> {
    return request(`/api/admin/users/${encodeURIComponent(userId)}/revoke-sessions`, {
      method: 'POST',
    });
  },

  getAdminRooms(limit = 10): Promise<AdminRoomsResponse> {
    return request(`/api/admin/rooms?limit=${encodeURIComponent(String(limit))}`);
  },
};
