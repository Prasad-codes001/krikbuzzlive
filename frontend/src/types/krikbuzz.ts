export type UserRole = "fan" | "admin";

export interface AuthUser {
  id: string;
  name: string;
  email: string;
  role: UserRole;
  raw?: Record<string, unknown>;
}

export type MatchStatus = "live" | "upcoming" | "completed" | "paused";

export interface TeamInfo {
  name: string;
  shortName: string;
  logoUrl?: string;
  color?: string;
}

export interface InningsSummary {
  number: number;
  team: string;
  shortName?: string;
  runs: number | null;
  wickets: number | null;
  overs: string | null;
  runRate?: number | null;
  target?: number | null;
  extras?: ExtrasBreakdown | null;
  batting?: BatterRow[];
  bowling?: BowlerRow[];
  fallOfWickets?: FallOfWicket[];
  highlights?: string[];
}

export interface MatchSummary {
  id: string;
  title: string;
  series?: string;
  format?: string;
  venue?: string;
  startTime?: string;
  status: MatchStatus;
  statusText?: string;
  teamA: TeamInfo;
  teamB: TeamInfo;
  innings: InningsSummary[];
  currentInnings?: number;
  battingTeam?: string;
  bowlingTeam?: string;
  scoreText?: string;
  runs?: number | null;
  wickets?: number | null;
  overs?: string | null;
  runRate?: number | null;
  requiredRunRate?: number | null;
  target?: number | null;
  ballsRemaining?: number | null;
  runsNeeded?: number | null;
  toss?: string;
  result?: string;
  lastSeq: number;
  updatedAt?: string;
  striker?: { name: string; runs?: number; balls?: number; fours?: number; sixes?: number } | null;
  nonStriker?: { name: string; runs?: number; balls?: number; fours?: number; sixes?: number } | null;
  bowler?: { name: string; overs?: string; maidens?: number; runs?: number; wickets?: number; economy?: number } | null;
}

export type BallKind = "dot" | "run" | "four" | "six" | "wicket" | "extra";

export interface BallEvent {
  id: string;
  seq: number;
  matchId: string;
  innings: number;
  over: number;
  ball: number;
  overLabel: string;
  runs: number;
  extras: number;
  extraType?: string;
  isWicket: boolean;
  wicketType?: string;
  dismissedBatter?: string;
  batter?: string;
  bowler?: string;
  commentary: string;
  timestamp?: string;
  badge: string;
  kind: BallKind;
  totalRuns?: number;
  totalWickets?: number;
  scoreLabel?: string;
  raw?: Record<string, unknown>;
}

export interface BatterRow {
  name: string;
  dismissal: string;
  runs: number;
  balls: number;
  fours: number;
  sixes: number;
  strikeRate: number | null;
  isNotOut?: boolean;
  isOnStrike?: boolean;
}

export interface BowlerRow {
  name: string;
  overs: string;
  maidens: number;
  runs: number;
  wickets: number;
  economy: number | null;
}

export interface ExtrasBreakdown {
  total: number;
  wides?: number;
  noBalls?: number;
  byes?: number;
  legByes?: number;
  penalties?: number;
}

export interface FallOfWicket {
  wicketNumber: number;
  score: string;
  over: string;
  batter: string;
}

export type PredictionBucket = "0-5" | "6-10" | "11+";
export type PredictionState = "open" | "locked" | "scored";

export interface PredictionRecord {
  id: string;
  over: number;
  bucket: PredictionBucket;
  status: PredictionState;
  actualRuns?: number | null;
  pointsEarned?: number | null;
  isCorrect?: boolean | null;
  submittedAt: string;
  message?: string;
}

export interface LeaderboardEntry {
  rank: number;
  userId?: string;
  username: string;
  points: number;
  correctPredictions: number | null;
  totalPredictions?: number | null;
  isCurrentUser?: boolean;
}

export interface ChatMessage {
  id: string;
  username: string;
  userId?: string;
  message: string;
  timestamp: string;
  status?: "sent" | "moderated" | "pending";
  isSelf?: boolean;
}

export interface AdminUser {
  id: string;
  name: string;
  email: string;
  role: UserRole;
  createdAt?: string;
}

export interface AskMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: string;
  refused?: boolean;
  error?: boolean;
  sources?: string[];
  mode?: string;
  answerSource?: string;
  isLLM?: boolean;
  notice?: string;
  fallbackReason?: string;
}

export type StreamStatus = "idle" | "connecting" | "live" | "reconnecting" | "disconnected" | "error";

export interface HealthStatus {
  ok: boolean;
  status: string;
  timestamp?: string;
  error?: string;
}

export type SimulatorAction = "start" | "pause" | "resume" | "step";
