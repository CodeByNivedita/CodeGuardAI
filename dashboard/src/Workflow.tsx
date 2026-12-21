import { useEffect, useRef, useState } from "react";
import { ArrowRight, CircleCheck, CircleSlash, Clock, TriangleAlert } from "lucide-react";
import type { Imported } from "./RepoAgent";
import ConnectRepo from "./ConnectRepo";
import {
  isProven,
  nextAction,
  PROGRESS,
  toneOf,
  type RunResult,
  type Timeline,
} from "./lifecycle";
import "./workflow.css";

/**
 * One workflow page, used by all six development tabs.
 *
 * The report asked for a single consistent shape — Input, Progress and
 * results, then Review — instead of six feature interfaces competing for one
 * crowded page. The task type changes the copy, the success criterion and
 * which controls appear; it does not change the page.
 */

export type TaskId = "fix" | "feature" | "security" | "analyse" | "tests" | "refactor";

export const TASKS: Record<
  TaskId,
  { name: string; purpose: string; placeholder: string; needsDescription: boolean;
    writes: boolean }
> = {
  fix: {
    name: "Fix Bug",
    purpose: "Diagnose an issue, edit and verify a repair.",
    placeholder:
      "Describe the failing behaviour, naming the function or file — for example “take() returns one fewer item than requested”.",
    needsDescription: false,
    writes: true,
  },
  feature: {
    name: "Add Feature",
    purpose: "Define requirements, implement and test.",
    placeholder: "Describe the behaviour and how you would know it works.",
    needsDescription: true,
    writes: true,
  },
  security: {
    name: "Security Audit",
    purpose: "Report risks with evidence and remediation options.",
    placeholder: "Optional notes. Runs offline over supported source files.",
    needsDescription: false,
    writes: false,
  },
  analyse: {
    name: "Analyse Code",
    purpose: "Explain structure, dependencies and findings.",
    placeholder: "Optional notes. Runs offline over supported source files.",
    needsDescription: false,
    writes: false,
  },
  tests: {
    name: "Generate Tests",
    purpose: "Propose, create and execute regression tests.",
    placeholder: "Name the function and the behaviour the test must establish.",
    needsDescription: true,
    writes: true,
  },
  refactor: {
    name: "Refactor Code",
    purpose: "Improve structure while preserving behaviour.",
    placeholder: "Describe the component or file to restructure.",
    needsDescription: true,
    writes: true,
  },
};

const ICONS = {
  running: Clock,
  proven: CircleCheck,
  warn: TriangleAlert,
  fail: CircleSlash,
  idle: Clock,
};

function Progress({ timeline, logs }: { timeline?: Timeline; logs: string[] }) {
  const reached = new Set((timeline?.steps || []).map((step) => step.state));
  const current = timeline?.state;
  return (
    <div className="wf-progress">
      <ol className="wf-track" aria-label="Task lifecycle">
        {PROGRESS.map((state) => {
          const done = reached.has(state);
          const active = current === state;
          return (
            <li
              key={state}
              className={active ? "wf-step active" : done ? "wf-step done" : "wf-step"}
            >
              <i aria-hidden />
              <span>{state.charAt(0) + state.slice(1).toLowerCase()}</span>
            </li>
          );
        })}
      </ol>
      {logs.length > 0 && (
        <ol className="wf-log" role="status">
          {logs.map((line, index) => (
            <li key={index}>{line}</li>
          ))}
        </ol>
      )}
    </div>
  );
}

function Outcome({ result }: { result: RunResult }) {
  const tone = toneOf(result.state || (result.proven ? "VERIFIED" : "CANDIDATE"));
  const Icon = ICONS[tone];
  const action = nextAction(result);
  return (
    <div className={"wf-outcome tone-" + tone} aria-live="polite">
      <strong>
        <Icon /> {result.timeline?.label || result.status}
      </strong>
      {isProven(result) ? (
        <p className="wf-proof">
          Runtime evidence is bound to this exact diff and commit.
        </p>
      ) : (
        result.candidate && (
          <p className="wf-proof wf-unproven">
            Not a verified repair. This is a proposal pending runtime evidence.
          </p>
        )
      )}
      {result.summary && <p>{result.summary}</p>}
      {action && (
        <p className="wf-action">
          <ArrowRight size={15} /> {action}
        </p>
      )}
    </div>
  );
}

function Retrieval({ result }: { result: RunResult }) {
  const gaps = result.retrieval?.gaps || [];
  const sources = result.sources || [];
  if (!sources.length && !gaps.length) return null;
  return (
    <details open={gaps.length > 0}>
      <summary>
        Source context ({sources.length}
        {gaps.length ? ` · ${gaps.length} gap${gaps.length > 1 ? "s" : ""}` : ""})
      </summary>
      {gaps.map((gap) => (
        <p key={gap.code} className="wf-gap">
          <strong>{gap.code.replace(/_/g, " ").toLowerCase()}</strong> {gap.detail}{" "}
          {gap.expansion}
        </p>
      ))}
      <ul className="wf-sources">
        {sources.map((source) => (
          <li key={source.path + ":" + source.line}>
            <span className={"wf-tier wf-tier-" + source.tier}>{source.tier}</span>
            <code>
              {source.path}:{source.line}
            </code>
            {source.why && <em>{source.why}</em>}
          </li>
        ))}
      </ul>
      {result.retrieval?.expanded && (
        <p className="wf-note">
          Context was expanded to include a test after the first selection had none.
        </p>
      )}
    </details>
  );
}

function Memory({ result }: { result: RunResult }) {
  const recalled = result.memory?.recalled || [];
  if (!recalled.length) return null;
  return (
    <details>
      <summary>Recalled from memory ({recalled.length})</summary>
      {recalled.map((item, index) => (
        <p key={index}>
          <span className={item.verified ? "wf-badge proven" : "wf-badge"}>
            {item.verified ? "verified" : item.outcome}
          </span>{" "}
          {item.lesson}
        </p>
      ))}
      <p className="wf-note">
        Only verified lessons are offered to the model. Unverified attempts are kept
        separately and are never presented as facts.
      </p>
    </details>
  );
}

export default function Workflow({
  task,
  project,
  imported,
  cloud,
  busy,
  onOpenRepositories,
  onImported,
}: {
  task: TaskId;
  project: string;
  imported: Imported | null;
  cloud: boolean;
  busy: boolean;
  onOpenRepositories?: () => void;
  onImported?: (repo: Imported | null) => void;
}) {
  const meta = TASKS[task];
  const [prompt, setPrompt] = useState("");
  const [issue, setIssue] = useState("");
  const [target, setTarget] = useState("local");
  const [auto, setAuto] = useState(false);
  const [running, setRunning] = useState(false);
  const [logs, setLogs] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [stop, setStop] = useState<RunResult["stop"]>(null);
  const [timeline, setTimeline] = useState<Timeline | undefined>();
  const [result, setResult] = useState<RunResult | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [review, setReview] = useState<{ ticket: string; review: string } | null>(null);
  const [answer, setAnswer] = useState("");
  const socket = useRef<WebSocket | null>(null);
  const reviewBox = useRef<HTMLDivElement>(null);

  const remote = !!imported && target === "github";
  const canAuto = remote && cloud && meta.writes;
  const automatic = canAuto && auto;
  const rawIssue = issue.trim();
  const issueUrl = rawIssue.match(
    /^https:\/\/github\.com\/([^/]+\/[^/]+)\/issues\/([1-9][0-9]{0,7})\/?$/i,
  );
  const issueNumber = /^[1-9][0-9]{0,7}$/.test(rawIssue)
    ? Number(rawIssue)
    : issueUrl && imported?.repository.toLowerCase() === issueUrl[1].toLowerCase()
      ? Number(issueUrl[2])
      : null;
  const validIssue = !rawIssue || issueNumber !== null;

  useEffect(() => {
    setTarget(imported ? "github" : "local");
    setIssue("");
  }, [imported?.workspace]);
  useEffect(() => () => {
    socket.current?.close();
    socket.current = null;
  }, []);
  useEffect(() => {
    if (review) reviewBox.current?.scrollIntoView({ block: "nearest" });
  }, [review]);
  useEffect(() => {
    setResult(null);
    setError("");
    setStop(null);
    setLogs([]);
    setTimeline(undefined);
  }, [task]);

  function start() {
    if (socket.current || busy || running) return;
    setRunning(true);
    setError("");
    setStop(null);
    setResult(null);
    setLogs([]);
    setReview(null);
    setTimeline(undefined);
    const ws = new WebSocket(
      (location.protocol === "https:" ? "wss://" : "ws://") +
        location.host +
        "/repository-task",
    );
    socket.current = ws;
    let done = false;
    ws.onopen = () =>
      ws.send(
        JSON.stringify({
          token: sessionStorage.getItem("cg") || location.hash.slice(1),
          workspace: remote ? imported!.workspace : "",
          task,
          prompt,
          issue: remote && task === "fix" ? issueNumber : null,
          automatic,
        }),
      );
    ws.onmessage = (event) => {
      if (socket.current !== ws) return;
      try {
        const frame = JSON.parse(event.data);
        if (frame.progress) setLogs((old) => [...old, frame.progress]);
        if (frame.ticket && frame.review) {
          setReview({ ticket: frame.ticket, review: frame.review });
          setAnswer("");
        }
        if (frame.timeline) setTimeline(frame.timeline);
        if (frame.stop) setStop(frame.stop);
        if (frame.error) {
          setError(frame.error);
          done = true;
        }
        if (frame.result) {
          setResult(frame.result);
          if (frame.result.timeline) setTimeline(frame.result.timeline);
          done = true;
        }
      } catch {
        setError("Invalid task response.");
        done = true;
      }
    };
    ws.onerror = () => setError("Repository task connection failed.");
    ws.onclose = () => {
      if (socket.current !== ws) return;
      socket.current = null;
      setRunning(false);
      setReview(null);
      if (!done) setError("Connection closed. Reconnect before retrying.");
    };
  }

  function decide(approve: boolean) {
    if (!review || socket.current?.readyState !== WebSocket.OPEN) return;
    if (approve && answer !== review.ticket.slice(0, 8)) return;
    socket.current.send(
      JSON.stringify(approve ? { approve: review.ticket } : { decline: true }),
    );
    setReview(null);
    setAnswer("");
  }

  const blocked = stop || result?.stop;

  return (
    <section className="wf">
      <header className="wf-head">
        <div>
          <h2>{meta.name}</h2>
          <p>{meta.purpose}</p>
        </div>
      </header>

      {/* ---------------------------------------------------------- Input */}
      <div className="wf-panel">
        <h3>Input</h3>
        <label>
          Repository
          <select
            value={connecting ? "connect" : remote ? "github" : "local"}
            disabled={running}
            onChange={(event) => {
              if (event.target.value === "connect") {
                setConnecting(true);
                return;
              }
              setConnecting(false);
              setTarget(event.target.value);
              setIssue("");
              setResult(null);
            }}
          >
            <option value="local">{project} · local workspace</option>
            {imported && (
              <option value="github">
                {imported.repository} · {imported.commit.slice(0, 12)}
              </option>
            )}
            {onImported && (
              <option value="connect">+ Connect a GitHub repository…</option>
            )}
          </select>
        </label>
        {connecting && onImported ? (
          <ConnectRepo
            disabled={running}
            onCancel={() => setConnecting(false)}
            onImported={(repo) => {
              onImported(repo);
              if (repo) {
                setConnecting(false);
                setTarget("github");
                setResult(null);
              }
            }}
          />
        ) : (
          !imported && (
            <p className="wf-note">
              Working against the local workspace. To work on a pinned commit,
              choose <b>+ Connect a GitHub repository</b> above — any public
              repository, not only your own
              {onOpenRepositories ? (
                <>
                  {" "}
                  — or manage sessions in{" "}
                  <button className="wf-link" onClick={onOpenRepositories}>
                    Repositories
                  </button>
                </>
              ) : null}
              .
            </p>
          )
        )}
        {remote && task === "fix" && (
          <label>
            GitHub issue number or URL (optional)
            <input
              value={issue}
              disabled={running}
              onChange={(event) => setIssue(event.target.value)}
              placeholder="7350 or https://github.com/owner/repo/issues/7350"
            />
          </label>
        )}
        <label htmlFor="wf-task">Task description</label>
        <textarea
          id="wf-task"
          rows={4}
          maxLength={2000}
          value={prompt}
          disabled={running}
          onChange={(event) => setPrompt(event.target.value)}
          placeholder={meta.placeholder}
        />
        {canAuto && (
          <label className="wf-checkbox">
            <input
              type="checkbox"
              checked={automatic}
              disabled={running}
              onChange={(event) => setAuto(event.target.checked)}
            />
            <span>
              Auto Mode — one approval, then retrieval, editing, isolated testing and
              bounded retries inside that scope
            </span>
          </label>
        )}
        <div className="wf-run">
          <span>
            {automatic
              ? "One approval · isolated test suite · candidate only"
              : !meta.writes
                ? "Offline static checks · read-only"
                : cloud
                  ? "Two approvals · model proposal · candidate only"
                  : "Model disabled · offline static fixes only"}
          </span>
          <button
            disabled={
              busy ||
              running ||
              !validIssue ||
              (meta.needsDescription && !prompt.trim())
            }
            onClick={start}
          >
            {running ? "Working…" : "Run"} <ArrowRight size={18} />
          </button>
        </div>
        <p className="wf-note">
          Original files are never modified. Publication always requires separate
          approval.
        </p>
      </div>

      {/* ------------------------------------------------ Progress & results */}
      {(running || timeline || logs.length > 0) && (
        <div className="wf-panel">
          <h3>Progress</h3>
          <Progress timeline={timeline} logs={logs} />
        </div>
      )}

      {review && (
        <div className="wf-panel wf-review" ref={reviewBox}>
          <h3>Approval required</h3>
          <p className="wf-note">This request expires in 90 seconds.</p>
          <pre>{review.review}</pre>
          <label>
            Type <b>{review.ticket.slice(0, 8)}</b> to approve
            <input
              value={answer}
              autoComplete="off"
              onChange={(event) => setAnswer(event.target.value)}
            />
          </label>
          <div className="wf-run">
            <button onClick={() => decide(false)}>Decline</button>
            <button
              className="wf-primary"
              disabled={answer !== review.ticket.slice(0, 8)}
              onClick={() => decide(true)}
            >
              Approve
            </button>
          </div>
        </div>
      )}

      {error && !result && (
        <div className="wf-panel wf-outcome tone-warn" role="alert">
          <strong>
            <TriangleAlert /> {blocked ? "Blocked" : "Stopped"}
          </strong>
          <p>{error}</p>
          {blocked?.remediation && (
            <p className="wf-action">
              <ArrowRight size={15} /> {blocked.remediation}
            </p>
          )}
        </div>
      )}

      {result && (
        <div className="wf-panel">
          <h3>Results</h3>
          <Outcome result={result} />
          <p className="wf-meta">
            {result.target}
            {result.partial ? " · partial source coverage" : ""}
            {result.criterion ? ` · success criterion: ${result.criterion}` : ""}
          </p>
          {result.truncation && (
            <p className="wf-gap" role="status">
              {result.truncation}
            </p>
          )}
          {result.issue && (
            <p className="wf-meta">
              Issue #{result.issue.number} · {result.issue.title} ({result.issue.state})
            </p>
          )}

          <Retrieval result={result} />
          <Memory result={result} />

          {result.runtime_report && (
            <details open>
              <summary>
                Runtime verification · {result.runtime_report.status}
                {result.runtime_report.runner
                  ? ` · ${result.runtime_report.runner}`
                  : ""}
              </summary>
              {result.runtime_report.detail && <p>{result.runtime_report.detail}</p>}
              {(
                [
                  ["Baseline (original commit)", result.runtime_report.baseline],
                  ["Candidate", result.runtime_report.candidate],
                ] as const
              ).map(
                ([label, observation]) =>
                  observation && (
                    <div key={label}>
                      <strong>
                        {label}: {observation.status}
                      </strong>
                      {observation.detail && <p>{observation.detail}</p>}
                      {observation.output && <pre>{observation.output}</pre>}
                    </div>
                  ),
              )}
              <p className="wf-note">
                A passing existing suite detects regressions. It does not by itself
                establish that the reported issue is fixed.
              </p>
            </details>
          )}

          {!!result.coverage?.length && (
            <details>
              <summary>Source coverage</summary>
              <ul>
                {result.coverage.map((row) => (
                  <li key={row.language}>
                    {row.language}: {row.parsed} parsed · {row.parser_errors} rejected ·{" "}
                    {row.skipped + row.unavailable} skipped or unavailable
                  </li>
                ))}
              </ul>
            </details>
          )}

          {result.security && (
            <details open>
              <summary>Security findings ({result.security.length})</summary>
              {result.security.length === 0 ? (
                <p>
                  No configured risky patterns were found in the scanned sources. That
                  is not a guarantee of safety.
                </p>
              ) : (
                result.security.map((finding, index) => (
                  <div key={index}>
                    <code>
                      {finding.path}:{finding.line}
                    </code>
                    <p>
                      {finding.detail} · {finding.status}
                    </p>
                  </div>
                ))
              )}
            </details>
          )}

          {!!result.findings?.length && (
            <details>
              <summary>Static findings ({result.findings.length} shown)</summary>
              {result.findings.map((finding, index) => (
                <div key={index}>
                  <code>
                    {finding.path}:{finding.line}
                  </code>
                  <p>
                    {finding.title} · {finding.status} — {finding.detail}
                  </p>
                </div>
              ))}
            </details>
          )}

          {result.diff && (
            <details open>
              <summary>Proposed diff</summary>
              <pre className="wf-diff">{result.diff}</pre>
            </details>
          )}

          {result.evidence && Object.keys(result.evidence).length > 0 && (
            <details>
              <summary>Evidence binding</summary>
              <pre>{JSON.stringify(result.evidence, null, 2)}</pre>
              <p className="wf-note">
                Evidence is accepted only when its diff and commit match the staged
                candidate exactly.
              </p>
            </details>
          )}

          {result.candidate && (
            <div className="wf-candidate">
              <strong>
                Candidate files · {result.candidate_scope || "scope unavailable"}
              </strong>
              <code>{result.candidate}</code>
              <p>Diff and hash evidence: {result.folder}</p>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
