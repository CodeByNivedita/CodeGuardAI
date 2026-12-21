import { useCallback, useEffect, useState } from "react";
import { FolderGit2, RefreshCw, Trash2, Unplug } from "lucide-react";
import { authFetch } from "./lifecycle";
import GithubPreview from "./GithubPreview";
import type { Imported } from "./RepoAgent";
import "./workflow.css";

/**
 * Repositories: connect, switch, inspect and manage repository sessions.
 *
 * Connecting happens once here, and every workflow tab then shares the active
 * repository, branch and commit. Past sessions remain listed after a restart
 * because their metadata is durable — but their source is not cached, so
 * reconnecting refetches and reverifies the pinned commit.
 */

type SessionRow = {
  key: string;
  live: boolean;
  label: string;
  kind?: string;
  branch?: string;
  commit?: string;
  scope?: string;
  files?: number;
  bytes?: number;
  runtime?: string;
  last_seen?: number;
  blocked?: string | null;
};

function when(stamp?: number) {
  if (!stamp) return "";
  const minutes = Math.round((Date.now() - stamp) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return `${Math.round(hours / 24)} d ago`;
}

export default function Repositories({
  imported,
  onImported,
  busy,
  cloud,
  onStartWork,
}: {
  imported: Imported | null;
  onImported: (value: Imported | null) => void;
  busy: boolean;
  cloud: boolean;
  onStartWork?: () => void;
}) {
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const locked = busy;
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);

  const load = useCallback(async () => {
    setWorking(true);
    try {
      const body = await authFetch("/api/v2/repositories");
      setSessions(body.sessions || []);
      setError("");
    } catch {
      setError("Repository sessions could not be read.");
    } finally {
      setWorking(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load, imported?.workspace]);

  async function forget(handle: string) {
    setWorking(true);
    try {
      await authFetch("/api/v2/repositories/forget?handle=" + handle, {
        method: "POST",
      });
      if (imported?.workspace === handle) onImported(null);
      await load();
    } catch {
      setError("That session could not be removed.");
      setWorking(false);
    }
  }

  async function reindex(handle: string) {
    setWorking(true);
    try {
      const body = await authFetch("/api/v2/reindex?handle=" + handle, {
        method: "POST",
      });
      setError("");
      setSessions((rows) =>
        rows.map((row) =>
          row.key === handle
            ? { ...row, files: (body.indexed || {}).files ?? row.files }
            : row,
        ),
      );
    } catch {
      setError(
        "Reindexing failed. The session may no longer be live — reconnect the repository.",
      );
    } finally {
      setWorking(false);
    }
  }

  return (
    <section className="wf">
      <header className="wf-head">
        <div>
          <h2>Repositories</h2>
          <p>
            Connect once, then use the same repository, branch and commit across every
            workflow.
          </p>
        </div>
      </header>

      <div className="wf-panel">
        <h3>Connect a repository</h3>
        <GithubPreview onImported={onImported} initial={imported} />
      </div>

      <div className="wf-panel">
        <h3>Sessions</h3>
        {sessions.length === 0 ? (
          <p className="wf-note">
            No repository sessions yet. Connect one above to pin a commit and index its
            sources.
          </p>
        ) : (
          <div className="wf-rows">
            {sessions.map((row) => {
              const active = imported?.workspace === row.key;
              return (
                <div className="wf-row" key={row.key}>
                  <div>
                    <b>
                      <FolderGit2 size={14} style={{ marginRight: 7 }} />
                      {row.label}
                      {active && (
                        <span className="wf-badge proven" style={{ marginLeft: 8 }}>
                          active
                        </span>
                      )}
                      {!row.live && (
                        <span className="wf-badge" style={{ marginLeft: 8 }}>
                          not live
                        </span>
                      )}
                    </b>
                    <small>
                      {row.branch ? row.branch + " · " : ""}
                      {row.commit ? row.commit.slice(0, 12) : "no commit"}
                      {row.scope ? ` · ${row.scope}` : ""}
                      {row.files ? ` · ${row.files} files` : ""}
                      {row.last_seen ? ` · seen ${when(row.last_seen)}` : ""}
                    </small>
                    {row.blocked && <small>{row.blocked}</small>}
                  </div>
                  <div className="wf-run">
                    {row.live ? (
                      <button
                        disabled={working || locked}
                        onClick={() => reindex(row.key)}
                      >
                        <RefreshCw className={working ? "cg-spin" : ""} /> Reindex
                      </button>
                    ) : (
                      <span>Reconnect above to refetch the pinned commit</span>
                    )}
                    <button
                      disabled={working || locked}
                      onClick={() => forget(row.key)}
                    >
                      {row.live ? <Unplug /> : <Trash2 />} Forget
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
        {error && <p role="alert">{error}</p>}
        <p className="wf-note">
          Repository bytes are never written to the private application folder. A
          session that is no longer live keeps its record so you can see what was
          analysed, and reconnecting refetches and reverifies the pinned commit.
        </p>
        {imported && onStartWork && (
          <div className="wf-run">
            <span>
              {imported.repository} · {imported.commit.slice(0, 12)} is ready
              {cloud ? "" : " · model disabled, static workflows only"}
            </span>
            <button className="wf-primary" onClick={onStartWork}>
              Start a task
            </button>
          </div>
        )}
      </div>
    </section>
  );
}
