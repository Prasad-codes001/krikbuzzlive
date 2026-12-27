import { MatchStatus, MatchSummary, StreamStatus } from "../types/krikbuzz";

export function formatTime(iso?: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function formatDateTime(iso?: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatRate(val?: number | null): string {
  if (val === undefined || val === null || !Number.isFinite(val)) return "—";
  return val.toFixed(2);
}

export function formatInningsScore(
  runs?: number | null,
  wickets?: number | null
): string {
  if (runs === undefined || runs === null) return "—";
  if (wickets === undefined || wickets === null) return String(runs);
  return `${runs}/${wickets}`;
}

export function matchStatusLabel(status: MatchStatus): string {
  switch (status) {
    case "live":
      return "Live";
    case "paused":
      return "Paused";
    case "completed":
      return "Completed";
    default:
      return "Upcoming";
  }
}

export function streamStatusLabel(status: StreamStatus, attempt: number): string {
  switch (status) {
    case "live":
      return "WS Live";
    case "connecting":
      return "Connecting";
    case "reconnecting":
      return attempt > 0 ? `Reconnecting (${attempt})` : "Reconnecting";
    case "error":
      return "Stream Error";
    case "disconnected":
      return "Offline";
    default:
      return "Idle";
  }
}

export function deriveTeamScore(
  match: MatchSummary,
  teamName: string,
  shortName: string
): { score: string; overs: string | null } {
  const norm = (v?: string) => (v || "").trim().toLowerCase();
  const isBatting =
    Boolean(match.battingTeam) &&
    (norm(match.battingTeam) === norm(teamName) ||
      norm(match.battingTeam) === norm(shortName));

  // For the currently batting team, prefer the top-level live match score/overs
  // so a stale cached innings array can never freeze the scoreboard.
  if (isBatting && (match.scoreText || (match.runs !== null && match.runs !== undefined))) {
    return {
      score: match.scoreText || formatInningsScore(match.runs, match.wickets),
      overs: match.overs ?? null,
    };
  }

  const inn = match.innings.find(
    (i) =>
      norm(i.team) === norm(teamName) ||
      (i.shortName && norm(i.shortName) === norm(shortName)) ||
      norm(i.team) === norm(shortName)
  );
  if (inn && inn.runs !== null) {
    return {
      score: formatInningsScore(inn.runs, inn.wickets),
      overs: inn.overs,
    };
  }
  return { score: "", overs: null };
}
