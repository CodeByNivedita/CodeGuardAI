import { useCallback, useEffect, useState } from "react";
import { Brain, RefreshCw, Trash2 } from "lucide-react";
import { authFetch } from "./lifecycle";
import "./workflow.css";

/**
 * Agent Memory: view, manage and delete stored project knowledge.
 *
 * Memory that cannot be inspected or deleted is not something a user can
 * reasonably consent to, so this page is part of the feature rather than an
 * afterthought. It states plainly what is retained — hashes, line ranges and
 * identifier terms, never file contents or credentials.
 */

type Counts = Record<string, number>;

type Detail = {
  project: { project_id: string; kind: string; label: string } | null;
  counts: Counts;
  commits: { commit_sha: string; files: number }[];
  settings: {
    retention_days: number;
    remember_code: number;
    remember_experiences: number;
  };
  retained: string;
};

type Payload = {
  active: string;
  detail: Detail;
  projects: { project_id: string; label: string; kind: string }[];
  experiences: {
    experience_id: string;
    task: string;
    summary: string;
    lesson: string;
    outcome: string;
    verified: number;
    commit_sha: string;
  }[];
  decisions: { decision_id: string; kind: string; subject: string; approved: number }[];
  runs: {
    run_id: string;
    task: string;
    state: string;
    stop_code: string | null;
    request: string;
  }[];
  resumable: { run_id: string; task: string; state: string; last_state: string }[];
};

const SCOPES = [
  ["code", "Code index", "Symbols, chunks and file hashes for every indexed commit."],
  ["experiences", "Experiences", "Past outcomes and lessons, verified and unverified."],
  ["decisions", "Decisions", "Recorded approvals, rejections and conventions."],
  ["runs", "Task history", "Run records and their checkpoints."],
  ["all", "Everything", "Delete all stored knowledge for this project."],
] as const;

const LABELS: Record<string, string> = {
  repository_sessions: "sessions",
  task_runs: "runs",
  checkpoints: "checkpoints",
  decisions: "decisions",
  experiences: "experiences",
  verified_experiences: "verified",
  indexed_files: "files",
  symbols: "symbols",
  chunks: "chunks",
};

export default function AgentMemory() {
  const [data, setData] = useState<Payload | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState("");

  const load = useCallback(async () => {
    setBusy(true);
    try {
      setData(await authFetch("/api/v2/memory"));
      setError("");
    } catch {
      setError(
        "Memory could not be read. Check the private application folder and its permissions.",
      );
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function forget(scope: string) {
    setBusy(true);
    try {
      await authFetch("/api/v2/memory/forget?scope=" + scope, { method: "POST" });
      setConfirming("");
      await load();
    } catch {
      setError("Deletion failed. Nothing was removed.");
      setBusy(false);
    }
  }

  async function setting(query: string) {
    setBusy(true);
    try {
      await authFetch("/api/v2/memory/settings?" + query, { method: "POST" });
      await load();
    } catch {
      setError("Settings could not be saved.");
      setBusy(false);
    }
  }

  if (error && !data) {
    return (
      <section className="wf">
        <div className="wf-panel wf-outcome tone-warn" role="alert">
          <strong>Memory unavailable</strong>
          <p>{error}</p>
        </div>
      </section>
    );
  }
  if (!data) {
    return (
      <section className="wf">
        <div className="wf-panel">
          <p className="wf-note">Reading stored knowledge…</p>
        </div>
      </section>
    );
  }

  const { detail } = data;
  return (
    <section className="wf">
      <header className="wf-head">
        <div>
          <h2>Agent Memory</h2>
          <p>View, manage and delete what the agent has stored about this project.</p>
        </div>
      </header>

      <div className="wf-panel">
        <h3>What is retained</h3>
        <p className="wf-note">{detail.retained}</p>
        <div className="wf-counts">
          {Object.entries(detail.counts).map(([key, value]) => (
            <article key={key}>
              <b>{value}</b>
              <span>{LABELS[key] || key.replace(/_/g, " ")}</span>
            </article>
          ))}
        </div>
        <div className="wf-run">
          <span>
            {detail.commits.length} indexed commit
            {detail.commits.length === 1 ? "" : "s"}
            {detail.commits.length > 0
              ? ` · newest ${detail.commits[0].commit_sha.slice(0, 12)}`
              : ""}
          </span>
          <button disabled={busy} onClick={load}>
            <RefreshCw className={busy ? "cg-spin" : ""} /> Refresh
          </button>
        </div>
      </div>

      <div className="wf-panel">
        <h3>Retention and consent</h3>
        <label className="wf-checkbox">
          <input
            type="checkbox"
            checked={!!detail.settings.remember_code}
            disabled={busy}
            onChange={(event) =>
              setting("remember_code=" + (event.target.checked ? 1 : 0))
            }
          />
          <span>
            Remember the code index — symbol names, line ranges and content hashes.
            Turning this off makes retrieval re-parse sources on every task.
          </span>
        </label>
        <label className="wf-checkbox">
          <input
            type="checkbox"
            checked={!!detail.settings.remember_experiences}
            disabled={busy}
            onChange={(event) =>
              setting("remember_experiences=" + (event.target.checked ? 1 : 0))
            }
          />
          <span>
            Remember task outcomes and lessons. Only verified outcomes are ever offered
            back to the model.
          </span>
        </label>
        <label>
          Retention window for unverified records (days)
          <select
            value={detail.settings.retention_days}
            disabled={busy}
            onChange={(event) => setting("retention=" + event.target.value)}
          >
            {[7, 30, 90, 180, 365].map((days) => (
              <option key={days} value={days}>
                {days} days
              </option>
            ))}
          </select>
        </label>
        <p className="wf-note">
          Verified outcomes are kept until you delete them. API keys, credentials and
          raw logs are never stored.
        </p>
      </div>

      {data.resumable.length > 0 && (
        <div className="wf-panel">
          <h3>Unfinished runs</h3>
          <div className="wf-rows">
            {data.resumable.map((run) => (
              <div className="wf-row" key={run.run_id}>
                <div>
                  <b>{run.task}</b>
                  <small>
                    stopped at {run.last_state || run.state} · {run.run_id.slice(0, 12)}
                  </small>
                </div>
              </div>
            ))}
          </div>
          <p className="wf-note">
            These runs have checkpoints and survived a restart. Start the task again to
            continue from current source; checkpoints explain where it stopped.
          </p>
        </div>
      )}

      <div className="wf-panel">
        <h3>Verified knowledge</h3>
        {data.experiences.length === 0 ? (
          <p className="wf-note">Nothing recorded yet.</p>
        ) : (
          <div className="wf-rows">
            {data.experiences.map((item) => (
              <div className="wf-row" key={item.experience_id}>
                <div>
                  <b>
                    <span
                      className={item.verified ? "wf-badge proven" : "wf-badge"}
                      style={{ marginRight: 8 }}
                    >
                      {item.verified ? "verified" : item.outcome}
                    </span>
                    {item.task}
                  </b>
                  <small>{item.lesson}</small>
                  <small>{item.summary}</small>
                </div>
              </div>
            ))}
          </div>
        )}
        <p className="wf-note">
          An unverified attempt is kept separately and is never described as a repair or
          offered to the model as established.
        </p>
      </div>

      {data.decisions.length > 0 && (
        <div className="wf-panel">
          <h3>Recorded decisions</h3>
          <div className="wf-rows">
            {data.decisions.map((item) => (
              <div className="wf-row" key={item.decision_id}>
                <div>
                  <b>
                    {item.kind} · {item.approved ? "approved" : "declined"}
                  </b>
                  <small>{item.subject}</small>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="wf-panel">
        <h3>Delete stored knowledge</h3>
        {SCOPES.map(([scope, name, description]) => (
          <div className="wf-row" key={scope}>
            <div>
              <b>{name}</b>
              <small>{description}</small>
            </div>
            <div className="wf-run">
              {confirming === scope ? (
                <>
                  <button disabled={busy} onClick={() => setConfirming("")}>
                    Cancel
                  </button>
                  <button
                    className="wf-primary"
                    disabled={busy}
                    onClick={() => forget(scope)}
                  >
                    <Trash2 /> Delete permanently
                  </button>
                </>
              ) : (
                <button disabled={busy} onClick={() => setConfirming(scope)}>
                  <Trash2 /> Delete
                </button>
              )}
            </div>
          </div>
        ))}
        {error && <p role="alert">{error}</p>}
        <p className="wf-note">
          <Brain size={13} /> Deletion is immediate and cannot be undone. Staged
          candidates on disk are not affected.
        </p>
      </div>
    </section>
  );
}
