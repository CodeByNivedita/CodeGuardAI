/**
 * Shared lifecycle vocabulary for the workflow UI.
 *
 * The backend publishes the authoritative state and stop tables at
 * /api/v2/readiness. These are the presentation decisions only: what colour a
 * state is, and whether it may be shown as proven. Nothing here decides an
 * outcome, so the UI can never upgrade a candidate into a repair.
 */

export type Tone = "running" | "proven" | "warn" | "fail" | "idle";

export type Stop = {
  code: string;
  state: string;
  reason: string;
  remediation: string;
  retryable?: boolean;
};

export type Step = {
  state: string;
  label: string;
  detail: string;
  terminal: boolean;
  code?: string;
  remediation?: string;
};

export type Timeline = {
  state: string;
  label: string;
  steps: Step[];
  proven: boolean;
  stop: Stop | null;
};

export type RetrievalSource = {
  path: string;
  line: number;
  tier: string;
  symbol?: string;
  why?: string;
};

export type Gap = { code: string; detail: string; expansion: string };

export type Finding = {
  path: string;
  line: number;
  title?: string;
  detail: string;
  status: string;
};

export type RunResult = {
  status: string;
  state?: string;
  summary?: string;
  target: string;
  criterion?: string;
  proven?: boolean;
  run?: string;
  timeline?: Timeline;
  stop?: Stop | null;
  issue?: { number: number; title: string; state: string } | null;
  coverage?: {
    language: string;
    scanned: number;
    parsed: number;
    parser_errors: number;
    skipped: number;
    unavailable: number;
  }[];
  findings?: Finding[];
  security?: Finding[];
  partial?: boolean;
  truncation?: string;
  sources?: RetrievalSource[];
  retrieval?: {
    tiers?: Record<string, number>;
    gaps?: Gap[];
    references?: { name: string; form: string; weight: number }[];
    expanded?: boolean;
  };
  memory?: {
    indexed?: Record<string, unknown>;
    persistent?: boolean;
    recalled?: { summary: string; lesson: string; outcome: string; verified: boolean }[];
  };
  runtime: string;
  runtime_report?: {
    status: string;
    detail?: string;
    runner?: string;
    baseline?: { status: string; detail?: string; output?: string } | null;
    candidate?: { status: string; detail?: string; output?: string } | null;
  };
  evidence?: Record<string, unknown>;
  diff?: string;
  verification?: string[];
  folder?: string;
  candidate?: string;
  candidate_scope?: string;
};

/** Progress states, in the order the timeline shows them. */
export const PROGRESS = ["IMPORTED", "ANALYSING", "PLANNING", "EDITING", "TESTING"];

/** Only VERIFIED may ever be presented as a proven repair. */
export const PROVEN = ["VERIFIED"];

const TONES: Record<string, Tone> = {
  IMPORTED: "idle",
  ANALYSING: "running",
  PLANNING: "running",
  EDITING: "running",
  TESTING: "running",
  VERIFIED: "proven",
  CANDIDATE: "warn",
  REPORTED: "proven",
  NO_PATCH: "warn",
  BLOCKED: "warn",
  FAILED: "fail",
};

export function toneOf(state?: string): Tone {
  return (state && TONES[state]) || "idle";
}

export function isProven(result?: RunResult | null): boolean {
  if (!result) return false;
  return result.proven === true && PROVEN.includes(result.state || "");
}

/**
 * One line a user can act on. A blocked or failed state always ends with its
 * remediation, because "what do I do now" is the question the old build left
 * unanswered.
 */
export function nextAction(result?: RunResult | null): string {
  if (!result) return "";
  const stop = result.stop || result.timeline?.stop;
  if (stop?.remediation) return stop.remediation;
  if (isProven(result)) {
    return "Review the diff and evidence, then approve integration when you are satisfied.";
  }
  if (result.candidate) {
    return "Review the staged candidate. It is a proposal, not a verified repair.";
  }
  return "";
}

/** Readiness payload shape from /api/v2/readiness. */
export type Readiness = {
  active: { key: string; label: string; commit: string; scope: string } | null;
  sessions: number;
  runtime: string;
  cloud: boolean;
  memory: boolean;
  lifecycle: { states: string[]; labels: Record<string, string> };
  stops: Record<string, Stop>;
};

export async function authFetch(path: string, init?: RequestInit) {
  const token = sessionStorage.getItem("cg") || location.hash.slice(1);
  const response = await fetch(path, {
    ...init,
    headers: { ...(init?.headers || {}), Authorization: "Bearer " + token },
  });
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}
