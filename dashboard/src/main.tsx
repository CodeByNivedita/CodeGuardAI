import {FixReview, type Suggestion} from "./FixReview";
import { useState, useEffect, useRef, type ComponentProps } from "react";
import { createRoot } from "react-dom/client";
import { motion } from "framer-motion";
import { lazy, Suspense } from "react";
const UsageChart = lazy(() => import("./UsageChart"));
import {
  LayoutGrid,
  SquareTerminal,
  History,
  ShieldCheck,
  ChartNoAxesCombined,
  ArrowUp,
  GitBranch,
  RefreshCw,
  FolderGit2,
  ChevronRight,
  HardDrive,
  Menu,
  X,
  CircleDollarSign,
  Layers,
  Fingerprint,
  Activity,
  Shield,
  CodeXml,
  LockKeyhole,
  Cloud,
  Terminal,
  Bug,
  PlusCircle,
  ScanSearch,
  FlaskConical,
  Brain,
  GitFork,
  Settings as SettingsIcon,
  Database,
} from "lucide-react";
import { Slot } from "@radix-ui/react-slot";
import { cva } from "class-variance-authority";
import { twMerge } from "tailwind-merge";
import "./style.css";
import "./workflow.css";
import AgentWorkspace from "./AgentWorkspace";
import WorkspaceHome from "./WorkspaceHome";
import Workflow, { TASKS, type TaskId } from "./Workflow";
import Repositories from "./Repositories";
import AgentMemory from "./AgentMemory";
import { authFetch, type Readiness } from "./lifecycle";
import type {Imported} from "./RepoAgent";

const styles = cva(
  "inline-flex items-center justify-center gap-2 rounded-lg transition-colors disabled:opacity-40",
  {
    variants: {
      variant: {
        default: "bg-[#66efb9] text-[#082219] hover:bg-[#98ffda]",
        outline: "border border-[#303637] hover:bg-[#232a29]",
      },
    },
  },
);
function Button({
  asChild = false,
  variant = "outline",
  className,
  ...props
}: ComponentProps<"button"> & {
  asChild?: boolean;
  variant?: "default" | "outline";
}) {
  const Tag = asChild ? Slot : "button";
  return <Tag className={twMerge(styles({ variant }), className)} {...props} />;
}
type Entry = {
  timestamp?: number;
  kind: string;
  status?: string;
  operation?: string;
  decision?: string;
  rule_id?: string;
  duration_ms?: number;
  usage?: {
    input_tokens: number;
    output_tokens: number;
    cost_usd_micros: number | null;
  };
};
type Row = { id: string; status: string; time: number; events: Entry[] };
type State = {
  project: string;
  system: string;
  python: string;
  cloud: boolean;
  policy: Record<string, string[]> | null;
  rows: Row[] | null;
};
const token = location.hash.slice(1) || sessionStorage.getItem("cg") || "";
if (location.hash) {
  sessionStorage.setItem("cg", token);
  history.replaceState(null, "", "/");
}
import RepositoryDoctor from "./RepositoryDoctor";
const pages = [
  "Dashboard",
  "Command Centre",
  "History",
  "Safety & Approvals",
  "Usage",
  "Repository Doctor",
  "Activity & Evidence",
  "Agent Workspace",
  "Repositories",
  "Agent Memory",
  "Fix Bug",
  "Add Feature",
  "Security Audit",
  "Analyse Code",
  "Generate Tests",
  "Refactor Code",
];
const icons = [
  LayoutGrid,
  SquareTerminal,
  History,
  ShieldCheck,
  ChartNoAxesCombined,
  FolderGit2,
  Activity,
  CodeXml,
  GitFork,
  Brain,
  Bug,
  PlusCircle,
  ShieldCheck,
  ScanSearch,
  FlaskConical,
  CodeXml,
];

/**
 * Sidebar structure from the V2 report: the workflows are separated rather
 * than stacked onto one crowded page, and each group answers a different
 * question — where am I working, what am I doing, and what has been recorded.
 */
const GROUPS: { label: string; items: number[] }[] = [
  { label: "WORKSPACE", items: [0, 8, 1] },
  { label: "DEVELOPMENT", items: [10, 11, 12, 13, 14, 15] },
  { label: "MANAGEMENT", items: [9, 6, 2, 3, 4, 5, 7] },
];

/** Development page index to the task the shared workflow should run. */
const WORKFLOW_PAGES: Record<number, TaskId> = {
  10: "fix",
  11: "feature",
  12: "security",
  13: "analyse",
  14: "tests",
  15: "refactor",
};
const templates = ["git status", "git branch --show-current"];
function Terrain() {
  const lines = Array.from({ length: 43 }, (_, j) =>
    Array.from({ length: 101 }, (_, i) => {
      const t = j / 42,
        x = i * 6,
        hill = (a: number, w: number) => Math.exp(-(((x - a) / w) ** 2));
      const y =
        89 +
        t * 103 -
        (92 * hill(362 + t * 103, 65) +
          47 * hill(187 - t * 68, 52) +
          55 * hill(600 - t * 42, 69)) *
          (1 - 0.64 * t) +
        10 * Math.sin(x / 38 + 4 * t) +
        5 * Math.cos(x / 19 + 6 * t);
      return x + "," + y.toFixed(1);
    }),
  );
  return (
    <svg
      className="terrain"
      viewBox="0 0 600 180"
      preserveAspectRatio="none"
      aria-hidden
    >
      <g fill="none" stroke="currentColor" strokeWidth=".7">
        {lines.map((line, i) => (
          <polyline key={i} points={line.join(" ")} opacity={0.85 - i / 64} />
        ))}
        {lines[0].map((_, i) => (
          <polyline
            key={i}
            points={lines.map((l) => l[i]).join(" ")}
            opacity=".3"
          />
        ))}
      </g>
    </svg>
  );
}
type ActivityFrame = { activity: string; detail: string; done: number; total: number };

function App() {
  const [imported,setImported] = useState<Imported|null>(null);
  const [ready, setReady] = useState<Readiness | null>(null);
  const [timeline, updateTimeline] = useState<ActivityFrame[]>([]);
  const [language, setLanguage] = useState("English");
  const progress = timeline.at(-1);
  const [data, set] = useState<State>(),
    [err, error] = useState(""),
    [page, go] = useState(7),
    [open, menu] = useState(false),
    [busy, wait] = useState(false),
    [cloud, consent] = useState(false),
    [mode, choose] = useState("ask"),
    [prompt, write] = useState(""),
    [logs, log] = useState<string[]>([]),
    [plan, review] = useState<{ preview: string | Suggestion; ticket: string }>(),
    [filter, search] = useState(""),
    [loading, refresh] = useState(true);
  const auto = mode === "autofix";
  const fixMode = auto || mode === "fix";
  // The global header reads one shared source of truth, so every page shows the
  // same repository, commit and runtime readiness.
  useEffect(() => {
    let cancelled = false;
    authFetch("/api/v2/readiness")
      .then((body) => {
        if (!cancelled) setReady(body);
      })
      .catch(() => {
        if (!cancelled) setReady(null);
      });
    return () => {
      cancelled = true;
    };
  }, [imported?.workspace, page]);
  const [repoResult, setRepoResult] = useState("");
  const [repoBusy, setRepoBusy] = useState(false);
  const chat = useRef(crypto.randomUUID().replaceAll("-", ""));
  const socket = useRef<WebSocket | null>(null),
    input = useRef<HTMLTextAreaElement>(null),
    consoleBox = useRef<HTMLPreElement>(null),
    modal = useRef<HTMLDialogElement>(null);
  async function load() {
    refresh(true);
    try {
      const r = await fetch("/api/state", {
        headers: { Authorization: "Bearer " + token },
      });
      if (!r.ok) throw Error();
      set(await r.json());
      error("");
    } catch {
      error(
        "Connection unavailable. Open the private link printed by the running Python server.",
      );
    } finally {
      refresh(false);
    }
  }
  useEffect(() => {
    load();
    function keys(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        go(1);
        menu(false);
        setTimeout(() => input.current?.focus(), 60);
      }
    }
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, []);
  useEffect(() => {
    if (plan) modal.current?.showModal();
    else modal.current?.close();
  }, [plan]);
  useEffect(() => {
    if (consoleBox.current)
      consoleBox.current.scrollTop = logs.at(-1)?.startsWith("You ·")
        ? Math.max(
            0,
            consoleBox.current.scrollHeight -
              28 -
              logs.at(-1)!.split("\n").length * 22,
          )
        : consoleBox.current.scrollHeight;
  }, [logs, page]);
  function run(action: string) {
    if (socket.current || err) return;
    const fixed = ["status", "branch"].includes(action);
    const clearing = action === "clear";
    const sandbox = action === "sandbox";
    const fix = action === "fix" || action === "autofix";
    const agent = fix || action === "agent" || sandbox;
    const repo = action === "repo";
    if (!clearing && !fixed && (!prompt.trim() || (!repo && !agent && (!cloud || !data?.cloud))))
      return;
    setRepoResult("");
    setRepoBusy(repo);
    const ws = new WebSocket("ws://" + location.host + "/turn");
    socket.current = ws;
    wait(true);
    updateTimeline([]);
    const append = (line: string) => log((old) => [...old.slice(-19), line]);
    if (!clearing && !repo)
      append(
        "❯ " +
          (fixed
            ? templates[Number(action === "branch")]
            : action === "ask"
              ? "Ask · waiting for developer advice"
              : auto ? "AutoFix · Python" : fix ? "SafeFix · Python" : sandbox ? "Sandbox · Python syntax" : agent ? "Agent · local plan" : "Do · Git request"),
      );
    let received = false;
    ws.onopen = () => {
      ws.send(token);
      ws.send(
        JSON.stringify({
          mode: action,
          language: fix ? language : undefined,
          text: fixed || clearing ? "" : sandbox || fix ? prompt : prompt.trim(),
          chat: action === "ask" || clearing ? chat.current : undefined,
          share_history: action === "ask" && cloud,
          cloud: !repo && !agent && !fixed && cloud,
        }),
      );
    };
    ws.onmessage = (e) => {
      const msg = JSON.parse(e.data);
      if (agent && msg.activity) {
        updateTimeline((items) => {
          if (!fix) return [...items, msg];
          const previous = items.at(-1);
          const next = previous?.activity === "OpenAI"
            ? [...items.slice(0, -1), {...previous, detail: "Suggestion generated"}] : items;
          return [...(previous?.activity === msg.activity ? next.slice(0, -1) : next), msg];
        });
        return;
      }
      if (msg.preview) {
        review(msg);
        return;
      }
      received = true;
      if (repo) {
        setRepoResult([msg.reason, msg.stdout].filter(Boolean).join("\n") || msg.status);
        return;
      }
      if (clearing && msg.status === "SUCCESS") {
        chat.current = crypto.randomUUID().replaceAll("-", "");
        log([]);
        write("");
        return;
      }
      if (action === "ask" && msg.status === "SUCCESS") {
        log((old) => [
          ...old.slice(0, -1),
          "You · " +
            prompt.trim() +
            "\n\nCodeGuard · Advice only\n" +
            msg.stdout,
        ]);
        return;
      }
      if (agent) {
        if (fix) {
          updateTimeline(items => [...items.filter(item =>
            item.activity !== "Review" && !item.detail.startsWith("Checking") &&
            !item.detail.startsWith("Generating")), {
              activity: msg.status === "SUCCESS" ? "Done" : "Stopped",
              detail: msg.reason, done: 0, total: 0
          }]);
        }
        append((auto ? "AutoFix · " : fix ? "SafeFix · " : sandbox ? "Sandbox · " : "Agent report · ") + msg.status + "\n" + msg.reason);
        return;
      }
      if (msg.status === "BUDGET_EXHAUSTED") {
        append(
          "Session limit reached. Check Usage. A new server session requires a new budget.",
        );
        return;
      }
      append(
        [msg.status, msg.reason, msg.stdout, msg.stderr]
          .filter(Boolean)
          .join("\n"),
      );
    };
    ws.onclose = () => {
      if (!received && fix) updateTimeline([{activity:"Offline", detail:"Connection closed. Check History.", done:0, total:0}]);
      if (!received) {
        if (repo) setRepoResult("Repository advice unavailable. Try again.");
        else append("Connection closed. Check history before retrying.");
      }
      setRepoBusy(false);
      socket.current = null;
      review(undefined);
      wait(false);
      load();
    };
    if (!repo && !fix && !fixed && !clearing) write("");
  }
  function cancelRepo() {
    const ws = socket.current;
    if (!ws || !repoBusy) return;
    ws.onmessage = null;
    ws.onopen = null;
    setRepoResult("Repository request cancelled.");
    ws.onclose = () => {
      socket.current = null;
      setRepoBusy(false);
      wait(false);
    };
    ws.close();
  }
  function decide(ok: boolean) {
    if (socket.current?.readyState === 1)
      socket.current.send(
        JSON.stringify(ok ? { approve: plan?.ticket } : { cancel: true }),
      );
    review(undefined);
  }
  const rows = data?.rows ?? [],
    usage = rows.flatMap((r) =>
      r.events.flatMap((e) => (e.usage ? [e.usage] : [])),
    );
  const tokens = usage.reduce(
      (s, u) => s + u.input_tokens + u.output_tokens,
      0,
    ),
    cost = usage.some((u) => u.cost_usd_micros == null)
      ? "Unavailable"
      : "$" +
        (usage.reduce((s, u) => s + (u.cost_usd_micros ?? 0), 0) / 1e6).toFixed(
          6,
        );
  const stats = [
    ["Sessions", rows.length, Layers],
    ["Tokens used", tokens.toLocaleString(), Activity],
    ["Estimated cost", cost, CircleDollarSign],
  ] as const;
  const chart = [...rows].reverse().map((r) => ({
    date: new Date(r.time).toLocaleString(),
    tokens: r.events.reduce(
      (n, e) =>
        n + (e.usage ? e.usage.input_tokens + e.usage.output_tokens : 0),
      0,
    ),
  }));
  if (!data)
    return <div className="p-10">{err || "Connecting to CodeGuard…"}</div>;
  const missing = data.rows === null;
  return (
    <>
      <aside className={open ? "open" : ""}>
        <div className="logo">
          <span>
            <Shield size={33} />
            <CodeXml size={15} />
          </span>
          CodeGuard <b>AI</b>
          <button className="mobile ml-auto" onClick={() => menu(false)}>
            <X />
          </button>
        </div>
        <div className="navgroups">
          {GROUPS.map((group) => (
            <div key={group.label}>
              <label>{group.label}</label>
              {group.items.map((i) => {
                const p = pages[i];
                const Icon = icons[i];
                return (
                  <button
                    key={p}
                    className={"nav " + (page === i ? "active" : "")}
                    onClick={() => {
                      go(i);
                      menu(false);
                    }}
                  >
                    <Icon />
                    {p}
                  </button>
                );
              })}
            </div>
          ))}
        </div>
        <footer>
          <HardDrive />
          <div>
            Local workspace
            <small>
              {data.system} · Python {data.python}
            </small>
          </div>
        </footer>
      </aside>
      <main>
        <header>
          <button className="mobile" onClick={() => menu(true)}>
            <Menu />
          </button>
          <FolderGit2 />
          {data.project}
          <ChevronRight />
          <strong>{pages[page]}</strong>
          <span className="grow" />
          <span className="connection">
            <i />
            {err ? "Offline" : "Connected"}
          </span>
          <button
            aria-label="Refresh dashboard"
            disabled={loading}
            onClick={load}
          >
            <RefreshCw className={loading ? "animate-spin" : ""} />
          </button>
        </header>
        <div className="wf-bar globalbar">
          <span className="wf-chip">
            <FolderGit2 />
            {imported ? (
              <>
                <b>{imported.repository}</b>
                {" · "}
                {imported.commit.slice(0, 12)}
              </>
            ) : (
              <>
                <b>{data.project}</b> · local workspace
              </>
            )}
          </span>
          {imported && (
            <span className="wf-chip">
              <GitBranch />
              {imported.report?.blocked ? "source view" : "pinned commit"}
            </span>
          )}
          <span
            className={
              "wf-chip " +
              (ready?.runtime?.startsWith("pinned") ? "ok" : "warn")
            }
          >
            <Layers />
            {ready?.runtime || "runtime unknown"}
          </span>
          <span className={"wf-chip " + (data.cloud ? "ok" : "warn")}>
            <Cloud />
            {data.cloud ? "model configured" : "model disabled"}
          </span>
          <span className={"wf-chip " + (ready?.memory ? "ok" : "warn")}>
            <Database />
            {ready?.memory ? "memory ready" : "memory unavailable"}
          </span>
        </div>
        <motion.section
          key={page}
          initial={{ opacity: 0.4, y: 4 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.2 }}
        >
          {err && <p role="alert">{err}</p>}
          {WORKFLOW_PAGES[page] ? (
            <Workflow
              task={WORKFLOW_PAGES[page]}
              project={data.project}
              imported={imported}
              cloud={data.cloud}
              busy={busy || !!err}
              onOpenRepositories={() => go(8)}
              onImported={setImported}
            />
          ) : page === 8 ? (
            <Repositories
              imported={imported}
              onImported={setImported}
              busy={busy || !!err}
              cloud={data.cloud}
              onStartWork={() => go(10)}
            />
          ) : page === 9 ? (
            <AgentMemory />
          ) : page === 7 ? (
            <WorkspaceHome
              project={data.project}
              busy={busy || !!err}
              cloud={data.cloud}
              imported={imported}
              onImported={setImported}
              onDashboard={() => go(0)}
              onRepositories={() => go(8)}
              onWorkflow={() => go(10)}
              onMemory={() => go(9)}
            />
          ) : page === 0 ? (
            <div className="hero">
              <Terrain />
              <label>
                <i /> LOCAL PROJECT
              </label>
              <h1>{data.project}</h1>
              <p>Review Git activity and run policy-checked commands.</p>
              <button className="aw-link" onClick={() => go(6)}>Explore agent activity <ChevronRight /></button>
            </div>
          ) : (
            <h1>{pages[page]}</h1>
          )}
          {page === 6 && <AgentWorkspace rows={data.rows} token={token}
            offline={!!err} pending={busy || repoBusy || loading} commands={() => go(1)} />}
          {page === 5 && <RepositoryDoctor project={data.project} token={token} online={!err} />}
          {(page === 0 || page === 4) && (
            <>
              <div className="stats">
                {stats.map(([name, value, Icon]) => (
                  <article key={name}>
                    <span className="tile">
                      <Icon />
                    </span>
                    <div>
                      <small>{name}</small>
                      <strong>
                        {missing || (name !== "Sessions" && !usage.length)
                          ? "—"
                          : value}
                      </strong>
                    </div>
                  </article>
                ))}
              </div>
              <small className="scope">
                {missing
                  ? "History unavailable. Check private storage or run codeguard init in this project."
                  : "Latest " +
                    rows.length +
                    " of up to 50 sessions · Recorded usage only · Includes audited Ask and Do usage"}
              </small>
            </>
          )}
          {page === 4 && (
            <article>
              <h2>
                <Activity />
                Tokens per session
              </h2>
              {usage.length ? (
                <Suspense fallback={<p>Loading chart…</p>}>
                  <UsageChart chart={chart} />
                </Suspense>
              ) : (
                <p>No recorded usage yet.</p>
              )}
            </article>
          )}
          {page === 1 && (
            <article>
              <h2>
                <SquareTerminal />
                Start a workflow
              </h2>
              <p>
                The Command Centre routes a request to the workflow that owns it,
                rather than embedding every development interface on one page.
              </p>
              <div className="cc-routes">
                {Object.entries(WORKFLOW_PAGES).map(([index, task]) => {
                  const Icon = icons[Number(index)];
                  return (
                    <button key={task} onClick={() => go(Number(index))}>
                      <b>
                        <Icon />
                        {TASKS[task].name}
                      </b>
                      <span>{TASKS[task].purpose}</span>
                    </button>
                  );
                })}
              </div>
            </article>
          )}
          <div className={page === 0 ? "gridpanels" : ""}>
            {(page === 0 || page === 1) && (
              <article className="console">
                <h2>
                  <Terminal />
                  Command center
                  {mode !== "repo" && <button
                    className="right"
                    onClick={() => run("clear")}
                    disabled={busy || !logs.length}
                  >
                    New chat
                  </button>}
                </h2>
                <div className="quick">
                  {["Git status", "Current branch"].map((s, i) => (
                    <Button
                      key={s}
                      disabled={busy || !!err}
                      onClick={() => run(i ? "branch" : "status")}
                    >
                      {i ? <GitBranch /> : <Fingerprint />}
                      {s}
                    </Button>
                  ))}
                </div>
                {mode === "repo" ? (
                  <section aria-label="Repository advice" aria-live="polite">
                    <pre style={{whiteSpace: "pre-wrap", overflowWrap: "anywhere"}}>{repoResult || (repoBusy ? "Checking local repository…" : "Ask about this project's structure, entry points, imports, or next checks.")}</pre>
                    {repoBusy && <button type="button" onClick={cancelRepo}>Cancel request</button>}
                  </section>
                ) : <pre
                  ref={consoleBox}
                  className={
                    page === 1 ? "large" : logs.length ? "answered" : ""
                  }
                >
                  {logs.length
                    ? logs.join("\n\n")
                    : "Ask about programming, debugging or GitHub.\nDo supports Git status and current branch only."}
                  {busy ? "\n  Waiting for response…" : ""}
                </pre>}
                {(mode === "agent" || mode === "sandbox" || fixMode) && (
                  <section className={fixMode ? "agent fix-activity" : "agent"} aria-label="Agent activity" aria-live="polite">
                    {fixMode ? <strong>{auto ? "AutoFix" : "SafeFix"} · {busy ? (plan ? "Waiting for you" : "Working…") : progress?.activity || "Python syntax only"}</strong> :
                    <strong>{mode === "sandbox" ? "Sandbox" : "Agent activity"} · {progress ? progress.done + "/" + progress.total + " verified" : mode === "sandbox" ? "Python syntax check" : "Local planning"}</strong>}
                    {!fixMode && progress && <progress value={progress.done} max={progress.total} />}
                    {timeline.map((item, i) => (
                      <div key={i}><b>{item.activity}</b><span>{item.detail}</span></div>
                    ))}
                    {!busy && mode === "agent" && (
                      <button type="button" onClick={() => write("If on feature/agent-core, check git status")}>
                        Try a conditional check
                      </button>
                    )}
                  </section>
                )}
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    run(mode);
                  }}
                >
                  <select
                    aria-label="Request mode"
                    value={mode}
                    disabled={busy}
                    onChange={(e) => {
                      choose(e.target.value);
                      setRepoResult("");
                      updateTimeline([]);
                      write("");
                    }}
                  >
                    <option value="repo">Ask repository · Local</option>
                    <option value="ask">Ask</option>
                    <option value="do">Do</option>
                    <option value="agent">Agent</option>
                    <option value="sandbox">Sandbox</option>
                    <option value="autofix">AutoFix Agent</option>
                    <option value="fix">SafeFix · Manual</option>
                  </select>
                  <textarea
                    disabled={busy && (fixMode || mode === "repo")} rows={fixMode ? 5 : 2}
                    onKeyDown={(e) => {
                      if (
                        !fixMode && e.key === "Enter" &&
                        !e.shiftKey &&
                        !e.nativeEvent.isComposing
                      ) {
                        e.preventDefault();
                        e.currentTarget.form?.requestSubmit();
                      }
                    }}
                    ref={input}
                    aria-label="Natural language request"
                    maxLength={mode === "ask" || mode === "sandbox" || fixMode ? 1800 : 256}
                    placeholder={
                      mode === "ask"
                        ? "GitHub mein repo kaise banaye?"
                        : mode === "repo" ? "Where does this app start?"
                        : mode === "sandbox" || fixMode ? "Paste Python here · Shift+Enter for a new line" : mode === "agent" ? "Current branch aur git status dikhao" : "Mera Git status dikhao"
                    }
                    value={prompt}
                    onChange={(e) => { write(e.target.value); if (mode === "repo") setRepoResult(""); if (fixMode) updateTimeline([]); }}
                  />
                  <Button
                    variant="default"
                    className={auto ? "auto-submit" : undefined}
                    aria-label={auto ? "AutoFix" : "Send request"}
                    disabled={
                      busy || (mode !== "repo" && mode !== "agent" && mode !== "sandbox" && !fixMode && (!cloud || !data.cloud)) || !prompt.trim() || !!err
                    }
                  >
                    {auto ? "AutoFix" : <ArrowUp />}
                  </Button>
                </form>
                {fixMode ? (
                  <div className="fix-lang">Explanation <select aria-label="Explanation language" disabled={busy} value={language} onChange={e=>setLanguage(e.target.value)}>
                    <option>English</option><option>Hindi</option><option>Hinglish</option>
                  </select> · Docker first · {data.cloud ? auto ? "One approval covers up to 3 paid AI attempts" : "Confirm each OpenAI request separately" : "AI off"} · Remove secrets before pasting. No file edits.</div>
                ) : mode === "sandbox" ? (
                  <small>Local Docker · Syntax only · 1,800 characters / 4 KiB · No repository access</small>
                ) : mode === "agent" ? (
                  <small>Local only · Up to two Git checks · Confirm each step. Cancel to stop.</small>
                ) : mode === "repo" ? (
                  <small>English, Hindi or Hinglish · Try “project summary”, “local imports: codeguard/cli.py”, or “next checks”.</small>
                ) : data.cloud ? (
                  <label className="consent">
                    <input
                      type="checkbox"
                      checked={cloud}
                      onChange={(e) => consent(e.target.checked)}
                    />
                    Send this text and up to 3 previous Ask exchanges to OpenAI.
                    Charges may apply. Avoid private data.
                  </label>
                ) : (
                  <small>
                    <Cloud /> AI off · Configure backend credentials and rates
                    for Ask / Do.
                  </small>
                )}
                {mode !== "repo" && <small>
                  Ask gives advice only. New chat clears context, not usage.
                  Shift + Enter for a new line.
                </small>}
              </article>
            )}
            {(page === 0 || page === 3) && (
              <article className="policy">
                <h2>
                  <ShieldCheck />
                  Safety policy
                </h2>
                <div className="policyline">
                  <LockKeyhole />
                  <div>
                    Default deny<small>Only registered Git queries</small>
                  </div>
                </div>
                {templates.map((t) => (
                  <div className="rule" key={t}>
                    <code>{t}</code>
                    <small>
                      {data.policy?.[t]?.join(" · ") || "Unavailable"}
                    </small>
                  </div>
                ))}
                <p>
                  {data.policy
                    ? "Each request is checked again before execution."
                    : "Policy unavailable. Verify the private runtime and project scope."}
                </p>
              </article>
            )}
          </div>
          {(page === 0 || page === 2) && (
            <article className="history">
              <h2>
                <History />
                {page === 0 ? "Recent activity" : "Session history"}
                {page === 0 && (
                  <button className="right" onClick={() => go(2)}>
                    View all <ChevronRight />
                  </button>
                )}
              </h2>
              {page === 2 && (
                <input
                  placeholder="Filter by status, ID or operation"
                  value={filter}
                  onChange={(e) => search(e.target.value)}
                />
              )}
              {missing ? (
                <p>
                  Audit history unavailable. Check your local configuration.
                </p>
              ) : !rows.length ? (
                <p>No sessions yet. Preview a Git query to start a session.</p>
              ) : (
                rows
                  .slice(0, page === 0 ? 4 : 50)
                  .filter(
                    (r) =>
                      page === 0 ||
                      JSON.stringify(r)
                        .toLowerCase()
                        .includes(filter.toLowerCase()),
                  )
                  .map((r) => (
                    <details key={r.id}>
                      <summary>
                        <span>
                          {r.events.find((e) => e.operation)?.operation ||
                            (r.events.some(e => e.kind === "SAFEFIX") ? "SafeFix" : r.events.some((e) => e.kind === "SANDBOX") ? "Sandbox" : "Session")}{" "}
                          · {r.id.slice(0, 7)}
                        </span>
                        <time>{new Date(r.time).toLocaleString()}</time>
                        <b>{r.status}</b>
                      </summary>
                      {r.events.map((e, i) => (
                        <code key={i}>
                          {[
                            e.kind,
                            e.decision,
                            e.rule_id,
                            e.status,
                            e.duration_ms != null ? e.duration_ms + " ms" : "",
                            e.usage
                              ? e.usage.input_tokens +
                                " in / " +
                                e.usage.output_tokens +
                                " out"
                              : "",
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </code>
                      ))}
                    </details>
                  ))
              )}
            </article>
          )}
        </motion.section>
      </main>
      <dialog
        className={typeof plan?.preview === "object" ? "fix-modal" : ""} ref={modal}
        onCancel={(e) => {
          e.preventDefault();
          decide(false);
        }}
      >
        <h2>
          <ShieldCheck />
          {fixMode ? "SafeFix review" : "Review command"}
        </h2>
        {typeof plan?.preview === "object" ? <FixReview value={plan.preview}/> : <pre>{plan?.preview}</pre>}
        <p>
          Confirmation expires after 60 seconds. {auto ? "Applies only to this run." : fixMode ? "Only approve the displayed step." : mode === "sandbox"
            ? "Sandbox policy checks the image and input limits."
            : "The Safety Engine will evaluate this request."}
        </p>
        <div className="flex gap-3 justify-end">
          <Button onClick={() => decide(false)}>{typeof plan?.preview === "object" ? "Reject" : "Cancel"}</Button>
          <Button variant="default" onClick={() => decide(true)}>
            {typeof plan?.preview === "object" ? "Accept" : auto ? data?.cloud ? "Allow AutoFix + OpenAI" : "Check locally" : typeof plan?.preview === "string" && plan.preview.startsWith("Send original") ? "Send to OpenAI" : "Confirm and check"}
          </Button>
        </div>
      </dialog>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
