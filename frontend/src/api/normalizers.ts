import {
  AuthUser,
  BallEvent,
  BallKind,
  BatterRow,
  BowlerRow,
  ChatMessage,
  ExtrasBreakdown,
  FallOfWicket,
  InningsSummary,
  LeaderboardEntry,
  MatchStatus,
  MatchSummary,
  PredictionBucket,
  PredictionRecord,
  PredictionState,
  TeamInfo,
  UserRole,
} from "../types/krikbuzz";

type UnknownRecord = Record<string, unknown>;

const isRecord = (v: unknown): v is UnknownRecord =>
  typeof v === "object" && v !== null && !Array.isArray(v);

const str = (v: unknown): string | undefined =>
  typeof v === "string" && v.trim() !== "" ? v : undefined;

const num = (v: unknown): number | undefined => {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string" && v.trim() !== "") {
    const parsed = Number(v);
    if (Number.isFinite(parsed)) return parsed;
  }
  return undefined;
};

const bool = (v: unknown): boolean | undefined =>
  typeof v === "boolean" ? v : undefined;

export function teamInitials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return "TM";
  if (words.length === 1) return words[0].slice(0, 3).toUpperCase();
  return words.map((w) => w[0]).join("").slice(0, 3).toUpperCase();
}

function normalizeTeam(raw: unknown, fallbackName: string): TeamInfo {
  if (typeof raw === "string" && raw.trim()) {
    return { name: raw.trim(), shortName: teamInitials(raw) };
  }
  if (isRecord(raw)) {
    const name = str(raw.name) || str(raw.teamName) || str(raw.title) || str(raw.code) || fallbackName;
    const shortName = str(raw.shortName) || str(raw.short_name) || str(raw.code) || str(raw.abbr) || teamInitials(name);
    return {
      name,
      shortName: shortName.slice(0, 4).toUpperCase(),
      logoUrl: str(raw.logoUrl) || str(raw.logo_url) || str(raw.logo),
      color: str(raw.color),
    };
  }
  return { name: fallbackName, shortName: teamInitials(fallbackName) };
}

function normalizeStatus(raw: unknown): MatchStatus {
  const val = String(raw || "").toLowerCase();
  if (val.includes("live") || val.includes("in_progress") || val.includes("inprogress") || val === "running" || val === "active") {
    return "live";
  }
  if (val.includes("pause") || val.includes("delay") || val.includes("halt")) {
    return "paused";
  }
  if (val.includes("complete") || val.includes("finish") || val.includes("ended") || val === "final" || val === "result") {
    return "completed";
  }
  return "upcoming";
}

function normalizeExtras(raw: unknown): ExtrasBreakdown | null {
  if (typeof raw === "number") return { total: raw };
  if (!isRecord(raw)) return null;
  const total = num(raw.total) ?? (
    (num(raw.wides) ?? num(raw.w) ?? 0) +
    (num(raw.noBalls) ?? num(raw.no_balls) ?? num(raw.nb) ?? 0) +
    (num(raw.byes) ?? num(raw.b) ?? 0) +
    (num(raw.legByes) ?? num(raw.leg_byes) ?? num(raw.lb) ?? 0) +
    (num(raw.penalties) ?? num(raw.p) ?? 0)
  );
  return {
    total,
    wides: num(raw.wides) ?? num(raw.w),
    noBalls: num(raw.noBalls) ?? num(raw.no_balls) ?? num(raw.nb),
    byes: num(raw.byes) ?? num(raw.b),
    legByes: num(raw.legByes) ?? num(raw.leg_byes) ?? num(raw.lb),
    penalties: num(raw.penalties) ?? num(raw.p),
  };
}

function normalizeBatter(raw: unknown): BatterRow | null {
  if (!isRecord(raw)) return null;
  const name = str(raw.name) || str(raw.batter) || str(raw.player) || str(raw.playerName) || str(raw.player_name);
  if (!name) return null;
  const runs = num(raw.runs) ?? num(raw.r) ?? 0;
  const balls = num(raw.balls) ?? num(raw.b) ?? num(raw.ballsFaced) ?? num(raw.balls_faced) ?? 0;
  const fours = num(raw.fours) ?? num(raw["4s"]) ?? 0;
  const sixes = num(raw.sixes) ?? num(raw["6s"]) ?? 0;
  const srRaw = num(raw.strikeRate) ?? num(raw.strike_rate) ?? num(raw.sr);
  const strikeRate = srRaw !== undefined ? srRaw : balls > 0 ? Number(((runs / balls) * 100).toFixed(1)) : null;
  const dismissal = str(raw.dismissal) || str(raw.out) || str(raw.status) || (bool(raw.isNotOut ?? raw.is_not_out) ? "not out" : "—");
  return {
    name,
    dismissal,
    runs,
    balls,
    fours,
    sixes,
    strikeRate,
    isNotOut: bool(raw.isNotOut ?? raw.is_not_out) ?? dismissal.toLowerCase().includes("not out"),
    isOnStrike: bool(raw.isOnStrike ?? raw.is_on_strike ?? raw.striker),
  };
}

function normalizeBowler(raw: unknown): BowlerRow | null {
  if (!isRecord(raw)) return null;
  const name = str(raw.name) || str(raw.bowler) || str(raw.player) || str(raw.playerName) || str(raw.player_name);
  if (!name) return null;
  const oversVal = raw.overs ?? raw.o ?? "0";
  const overs = String(oversVal);
  const maidens = num(raw.maidens) ?? num(raw.m) ?? 0;
  const runs = num(raw.runs) ?? num(raw.r) ?? num(raw.runsConceded) ?? num(raw.runs_conceded) ?? 0;
  const wickets = num(raw.wickets) ?? num(raw.w) ?? 0;
  const econRaw = num(raw.economy) ?? num(raw.econ) ?? num(raw.eco);
  let economy: number | null = econRaw ?? null;
  if (economy === null) {
    const [ovWhole, ovBalls = "0"] = overs.split(".");
    const decOvers = Number(ovWhole) + Number(ovBalls) / 6;
    if (Number.isFinite(decOvers) && decOvers > 0) {
      economy = Number((runs / decOvers).toFixed(2));
    }
  }
  return { name, overs, maidens, runs, wickets, economy };
}

function normalizeFoW(raw: unknown, idx: number): FallOfWicket | null {
  if (typeof raw === "string") {
    return { wicketNumber: idx + 1, score: raw, over: "", batter: "" };
  }
  if (!isRecord(raw)) return null;
  return {
    wicketNumber: num(raw.wicketNumber) ?? num(raw.wicket_number) ?? num(raw.wicket) ?? idx + 1,
    score: str(raw.score) || (num(raw.runs) !== undefined ? `${raw.runs}/${num(raw.wicket) ?? idx + 1}` : "—"),
    over: String(raw.over ?? raw.overs ?? ""),
    batter: str(raw.batter) || str(raw.player) || str(raw.name) || "",
  };
}

export function normalizeInnings(raw: unknown, fallbackNumber: number): InningsSummary | null {
  if (!isRecord(raw)) return null;
  const battingArr = Array.isArray(raw.batting)
    ? raw.batting
    : Array.isArray(raw.batters)
      ? raw.batters
      : [];
  const bowlingArr = Array.isArray(raw.bowling)
    ? raw.bowling
    : Array.isArray(raw.bowlers)
      ? raw.bowlers
      : [];
  const fowArr = Array.isArray(raw.fallOfWickets)
    ? raw.fallOfWickets
    : Array.isArray(raw.fall_of_wickets)
      ? raw.fall_of_wickets
      : Array.isArray(raw.fow)
        ? raw.fow
        : [];

  return {
    number: num(raw.number) ?? num(raw.innings) ?? num(raw.inningsNumber) ?? num(raw.innings_number) ?? fallbackNumber,
    team: str(raw.team) || str(raw.battingTeam) || str(raw.batting_team) || str(raw.name) || `Innings ${fallbackNumber}`,
    shortName: str(raw.shortName) || str(raw.short_name),
    runs: num(raw.runs) ?? num(raw.score) ?? null,
    wickets: num(raw.wickets) ?? null,
    overs: raw.overs !== undefined && raw.overs !== null ? String(raw.overs) : null,
    runRate: num(raw.runRate) ?? num(raw.run_rate) ?? num(raw.crr) ?? null,
    target: num(raw.target) ?? null,
    extras: normalizeExtras(raw.extras),
    batting: battingArr.map(normalizeBatter).filter((x): x is BatterRow => Boolean(x)),
    bowling: bowlingArr.map(normalizeBowler).filter((x): x is BowlerRow => Boolean(x)),
    fallOfWickets: fowArr.map((item, i) => normalizeFoW(item, i)).filter((x): x is FallOfWicket => Boolean(x)),
    highlights: Array.isArray(raw.highlights)
      ? raw.highlights.filter((highlight): highlight is string => typeof highlight === "string").slice(0, 3)
      : undefined,
  };
}

export function normalizeMatch(raw: unknown): MatchSummary | null {
  if (!isRecord(raw)) return null;
  const idVal = raw.id ?? raw.matchId ?? raw.match_id;
  if (idVal === undefined || idVal === null || String(idVal).trim() === "") return null;
  const id = String(idVal);

  const teamA = normalizeTeam(raw.teamA ?? raw.team_a ?? raw.team1 ?? raw.homeTeam ?? raw.home_team, "Team A");
  const teamB = normalizeTeam(raw.teamB ?? raw.team_b ?? raw.team2 ?? raw.awayTeam ?? raw.away_team, "Team B");
  const status = normalizeStatus(raw.status ?? raw.state);

  const rawInnings = Array.isArray(raw.innings)
    ? raw.innings
    : Array.isArray(raw.scorecard)
      ? raw.scorecard
      : isRecord(raw.scorecard) && Array.isArray(raw.scorecard.innings)
        ? raw.scorecard.innings
        : [];
  const innings = rawInnings
    .map((item, idx) => normalizeInnings(item, idx + 1))
    .filter((x): x is InningsSummary => Boolean(x));

  const runs = num(raw.runs) ?? num(raw.scoreRuns) ?? num(raw.currentRuns) ?? num(raw.current_runs) ?? null;
  const wickets = num(raw.wickets) ?? num(raw.currentWickets) ?? num(raw.current_wickets) ?? null;
  const overs = raw.overs !== undefined && raw.overs !== null ? String(raw.overs) : null;
  const scoreText =
    str(raw.scoreText) ||
    str(raw.score_text) ||
    str(raw.score) ||
    (runs !== null && wickets !== null ? `${runs}/${wickets}` : undefined);

  const strikerRaw = isRecord(raw.striker) ? raw.striker : null;
  const nonStrikerRaw = isRecord(raw.nonStriker ?? raw.non_striker) ? ((raw.nonStriker ?? raw.non_striker) as UnknownRecord) : null;
  const bowlerRaw = isRecord(raw.bowler ?? raw.currentBowler ?? raw.current_bowler)
    ? ((raw.bowler ?? raw.currentBowler ?? raw.current_bowler) as UnknownRecord)
    : null;

  return {
    id,
    title: str(raw.title) || str(raw.name) || `${teamA.name} vs ${teamB.name}`,
    series: str(raw.series) || str(raw.tournament) || str(raw.competition),
    format: str(raw.format) || str(raw.matchType) || str(raw.match_type),
    venue: str(raw.venue) || str(raw.stadium) || str(raw.ground),
    startTime: str(raw.startTime) || str(raw.start_time) || str(raw.date),
    status,
    statusText: str(raw.statusText) || str(raw.status_text) || str(raw.result) || str(raw.summary),
    teamA,
    teamB,
    innings,
    currentInnings: num(raw.currentInnings) ?? num(raw.current_innings) ?? (innings.length > 0 ? innings[innings.length - 1].number : undefined),
    battingTeam: str(raw.battingTeam) || str(raw.batting_team),
    bowlingTeam: str(raw.bowlingTeam) || str(raw.bowling_team),
    scoreText,
    runs,
    wickets,
    overs,
    runRate: num(raw.runRate) ?? num(raw.run_rate) ?? num(raw.crr) ?? null,
    requiredRunRate: num(raw.requiredRunRate) ?? num(raw.required_run_rate) ?? num(raw.rrr) ?? null,
    target: num(raw.target) ?? null,
    ballsRemaining: num(raw.ballsRemaining) ?? num(raw.balls_remaining) ?? null,
    runsNeeded: num(raw.runsNeeded) ?? num(raw.runs_needed) ?? null,
    toss: str(raw.toss),
    result: str(raw.result),
    lastSeq: num(raw.lastSeq) ?? num(raw.last_seq) ?? num(raw.seq) ?? 0,
    updatedAt: str(raw.updatedAt) || str(raw.updated_at),
    striker: strikerRaw && str(strikerRaw.name)
      ? {
          name: str(strikerRaw.name)!,
          runs: num(strikerRaw.runs),
          balls: num(strikerRaw.balls),
          fours: num(strikerRaw.fours),
          sixes: num(strikerRaw.sixes),
        }
      : null,
    nonStriker: nonStrikerRaw && str(nonStrikerRaw.name)
      ? {
          name: str(nonStrikerRaw.name)!,
          runs: num(nonStrikerRaw.runs),
          balls: num(nonStrikerRaw.balls),
          fours: num(nonStrikerRaw.fours),
          sixes: num(nonStrikerRaw.sixes),
        }
      : null,
    bowler: bowlerRaw && str(bowlerRaw.name)
      ? {
          name: str(bowlerRaw.name)!,
          overs: bowlerRaw.overs !== undefined ? String(bowlerRaw.overs) : undefined,
          maidens: num(bowlerRaw.maidens),
          runs: num(bowlerRaw.runs),
          wickets: num(bowlerRaw.wickets),
          economy: num(bowlerRaw.economy),
        }
      : null,
  };
}

export function normalizeMatchesList(payload: unknown): MatchSummary[] {
  const list = Array.isArray(payload)
    ? payload
    : isRecord(payload) && Array.isArray(payload.matches)
      ? payload.matches
      : isRecord(payload) && Array.isArray(payload.data)
        ? payload.data
        : isRecord(payload) && Array.isArray(payload.items)
          ? payload.items
          : [];
  return list.map(normalizeMatch).filter((x): x is MatchSummary => Boolean(x));
}

function classifyBall(runs: number, extras: number, isWicket: boolean, extraType?: string): { kind: BallKind; badge: string } {
  if (isWicket) return { kind: "wicket", badge: "W" };
  if (extraType) {
    const et = extraType.toLowerCase();
    const prefix = et.startsWith("w") ? "Wd" : et.startsWith("n") ? "Nb" : et.startsWith("l") ? "Lb" : et.startsWith("b") ? "B" : "Ex";
    return { kind: "extra", badge: runs > 0 ? `${runs}${prefix}` : extras > 1 ? `${extras}${prefix}` : prefix };
  }
  if (extras > 0 && runs === 0) return { kind: "extra", badge: `${extras}Ex` };
  if (runs === 6) return { kind: "six", badge: "6" };
  if (runs === 4) return { kind: "four", badge: "4" };
  if (runs === 0) return { kind: "dot", badge: "•" };
  return { kind: "run", badge: String(runs) };
}

export function normalizeBall(raw: unknown, fallbackMatchId: string): BallEvent | null {
  if (!isRecord(raw)) return null;
  const seq = num(raw.seq) ?? num(raw.sequence) ?? num(raw.eventSeq) ?? num(raw.event_seq) ?? num(raw.id);
  if (seq === undefined) return null;

  const over = num(raw.over) ?? num(raw.overNumber) ?? num(raw.over_number) ?? 0;
  const ball = num(raw.ball) ?? num(raw.ballNumber) ?? num(raw.ball_number) ?? num(raw.ballInOver) ?? num(raw.ball_in_over) ?? 0;
  const overLabel = str(raw.overLabel) || str(raw.over_label) || `${over}.${ball}`;
  const runs = num(raw.runs) ?? num(raw.runsOffBat) ?? num(raw.runs_off_bat) ?? num(raw.batterRuns) ?? num(raw.batter_runs) ?? 0;
  const extras = num(raw.extras) ?? num(raw.extraRuns) ?? num(raw.extra_runs) ?? 0;
  const extraType = str(raw.extraType) || str(raw.extra_type);
  const isWicket = Boolean(raw.isWicket ?? raw.is_wicket ?? raw.wicket);
  const wicketType = str(raw.wicketType) || str(raw.wicket_type) || str(raw.dismissal);
  const dismissedBatter = str(raw.dismissedBatter) || str(raw.dismissed_batter) || str(raw.playerOut) || str(raw.player_out);
  const batter = str(raw.batter) || str(raw.batsman) || str(raw.striker);
  const bowler = str(raw.bowler);
  const totalRuns = num(raw.totalRuns) ?? num(raw.total_runs) ?? num(raw.scoreRuns);
  const totalWickets = num(raw.totalWickets) ?? num(raw.total_wickets) ?? num(raw.wickets);
  const scoreLabel = str(raw.score) || str(raw.scoreLabel) || str(raw.score_label) ||
    (totalRuns !== undefined && totalWickets !== undefined ? `${totalRuns}/${totalWickets}` : undefined);

  const { kind, badge } = classifyBall(runs, extras, isWicket, extraType);
  const defaultCommentary = isWicket
    ? `${bowler ? `${bowler} to ${batter || "batter"}: ` : ""}WICKET${wicketType ? ` (${wicketType})` : ""}${dismissedBatter ? ` — ${dismissedBatter} departs` : ""}.`
    : `${bowler ? `${bowler} to ${batter || "batter"}: ` : ""}${extraType ? `${extraType}, ` : ""}${runs + extras} run${runs + extras === 1 ? "" : "s"}.`;

  return {
    id: str(raw.id) || `${fallbackMatchId}-${seq}`,
    seq,
    matchId: str(raw.matchId) || str(raw.match_id) || fallbackMatchId,
    innings: num(raw.innings) ?? num(raw.inningsNumber) ?? num(raw.innings_number) ?? 1,
    over,
    ball,
    overLabel,
    runs,
    extras,
    extraType,
    isWicket,
    wicketType,
    dismissedBatter,
    batter,
    bowler,
    commentary: str(raw.commentary) || str(raw.text) || str(raw.description) || defaultCommentary,
    timestamp: str(raw.timestamp) || str(raw.createdAt) || str(raw.created_at),
    badge,
    kind,
    totalRuns,
    totalWickets,
    scoreLabel,
    raw,
  };
}

export function normalizeBallsResponse(payload: unknown, matchId: string): {
  balls: BallEvent[];
  match?: MatchSummary | null;
  innings?: InningsSummary[];
} {
  if (Array.isArray(payload)) {
    return {
      balls: payload.map((b) => normalizeBall(b, matchId)).filter((x): x is BallEvent => Boolean(x)),
    };
  }
  if (!isRecord(payload)) return { balls: [] };

  const arr = Array.isArray(payload.balls)
    ? payload.balls
    : Array.isArray(payload.events)
      ? payload.events
      : Array.isArray(payload.data)
        ? payload.data
        : Array.isArray(payload.items)
          ? payload.items
          : [];

  const match = payload.match ? normalizeMatch(payload.match) : undefined;
  const rawInnings = Array.isArray(payload.innings)
    ? payload.innings
    : isRecord(payload.scorecard) && Array.isArray(payload.scorecard.innings)
      ? payload.scorecard.innings
      : undefined;
  const innings = rawInnings
    ? rawInnings.map((i, idx) => normalizeInnings(i, idx + 1)).filter((x): x is InningsSummary => Boolean(x))
    : undefined;

  return {
    balls: arr.map((b) => normalizeBall(b, matchId)).filter((x): x is BallEvent => Boolean(x)),
    match,
    innings,
  };
}

export function mergeSortedBalls(existing: BallEvent[], incoming: BallEvent[]): BallEvent[] {
  if (incoming.length === 0) return existing;
  const bySeq = new Map<number, BallEvent>();
  for (const b of existing) bySeq.set(b.seq, b);
  for (const b of incoming) bySeq.set(b.seq, b);
  return Array.from(bySeq.values()).sort((a, b) => a.seq - b.seq);
}

export function normalizeLeaderboard(payload: unknown, currentUser?: AuthUser | null): LeaderboardEntry[] {
  const arr = Array.isArray(payload)
    ? payload
    : isRecord(payload) && Array.isArray(payload.leaderboard)
      ? payload.leaderboard
      : isRecord(payload) && Array.isArray(payload.entries)
        ? payload.entries
        : isRecord(payload) && Array.isArray(payload.rankings)
          ? payload.rankings
          : isRecord(payload) && Array.isArray(payload.data)
            ? payload.data
            : [];

  return arr
    .map((item, idx): LeaderboardEntry | null => {
      if (!isRecord(item)) return null;
      const username = str(item.username) || str(item.name) || str(item.userName) || str(item.user_name) || str(item.email) || `Fan ${idx + 1}`;
      const userId = str(item.userId) || str(item.user_id) || str(item.id);
      const isCurrentUser =
        bool(item.isCurrentUser ?? item.is_current_user) ??
        Boolean(
          currentUser &&
          ((userId && userId === currentUser.id) ||
            username.toLowerCase() === currentUser.name.toLowerCase() ||
            (str(item.email) && str(item.email)!.toLowerCase() === currentUser.email.toLowerCase()))
        );
      return {
        rank: num(item.rank) ?? num(item.position) ?? idx + 1,
        userId,
        username,
        points: num(item.points) ?? num(item.score) ?? num(item.totalPoints) ?? num(item.total_points) ?? 0,
        correctPredictions: num(item.correctPredictions) ?? num(item.correct_predictions) ?? num(item.correct) ?? null,
        totalPredictions: num(item.totalPredictions) ?? num(item.total_predictions) ?? null,
        isCurrentUser,
      };
    })
    .filter((x): x is LeaderboardEntry => Boolean(x));
}

export function normalizePredictionRecord(
  raw: unknown,
  fallbackOver: number,
  fallbackBucket: PredictionBucket
): PredictionRecord {
  const rec = isRecord(raw) && isRecord(raw.prediction) ? raw.prediction : isRecord(raw) ? raw : {};
  const statusRaw = String(rec.status ?? rec.state ?? "open").toLowerCase();
  const status: PredictionState = statusRaw.includes("score") || statusRaw.includes("settled") || statusRaw.includes("resolved")
    ? "scored"
    : statusRaw.includes("lock") || statusRaw.includes("closed")
      ? "locked"
      : "open";
  const bucketRaw = str(rec.bucket) || str(rec.selection) || str(rec.range) || fallbackBucket;
  const bucket: PredictionBucket = bucketRaw === "0-5" || bucketRaw === "6-10" || bucketRaw === "11+" ? bucketRaw : fallbackBucket;
  return {
    id: str(rec.id) || `pred-${fallbackOver}-${Date.now()}`,
    over: num(rec.over) ?? num(rec.overNumber) ?? num(rec.over_number) ?? fallbackOver,
    bucket,
    status,
    actualRuns: num(rec.actualRuns) ?? num(rec.actual_runs) ?? null,
    pointsEarned: num(rec.pointsEarned) ?? num(rec.points_earned) ?? num(rec.points) ?? null,
    isCorrect: bool(rec.isCorrect ?? rec.is_correct) ?? null,
    submittedAt: str(rec.createdAt) || str(rec.created_at) || str(rec.timestamp) || new Date().toISOString(),
    message: isRecord(raw) ? str(raw.message) : undefined,
  };
}

export function normalizeChatMessage(raw: unknown, fallbackUser?: AuthUser | null): ChatMessage | null {
  if (!isRecord(raw)) return null;
  const msgText = str(raw.message) || str(raw.text) || str(raw.content) || str(raw.body);
  if (!msgText) return null;
  const username = str(raw.username) || str(raw.name) || str(raw.user) || str(raw.author) || (isRecord(raw.user) ? str(raw.user.name) || str(raw.user.email) : undefined) || "Fan";
  const userId = str(raw.userId) || str(raw.user_id) || (isRecord(raw.user) ? str(raw.user.id) : undefined);
  return {
    id: str(raw.id) || `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    username,
    userId,
    message: msgText,
    timestamp: str(raw.timestamp) || str(raw.createdAt) || str(raw.created_at) || new Date().toISOString(),
    status: "sent",
    isSelf: Boolean(
      fallbackUser &&
      ((userId && userId === fallbackUser.id) ||
        username.toLowerCase() === fallbackUser.name.toLowerCase())
    ),
  };
}

export function normalizeUserRole(raw: unknown): UserRole {
  return String(raw || "").toLowerCase() === "admin" ? "admin" : "fan";
}
