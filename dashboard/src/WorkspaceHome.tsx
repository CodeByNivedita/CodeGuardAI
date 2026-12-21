import { ArrowRight, Brain, GitFork, ShieldCheck, Workflow as Flow } from "lucide-react";
import type { Imported } from "./RepoAgent";
import "./home.css";
import "./workflow.css";

/**
 * The landing page.
 *
 * V1 embedded the full task interface here as well as on the Command Centre,
 * which is why it was unclear where to start. It now does one job: say what
 * state the workspace is in and send the user to the page that owns the next
 * step.
 */
export default function WorkspaceHome({
  project,
  cloud,
  imported,
  onDashboard,
  onRepositories,
  onWorkflow,
  onMemory,
}: {
  project: string;
  busy: boolean;
  cloud: boolean;
  imported: Imported | null;
  onImported: (repo: Imported | null) => void;
  onDashboard: () => void;
  onRepositories?: () => void;
  onWorkflow?: () => void;
  onMemory?: () => void;
}) {
  const connected = !!imported;
  return (
    <div className="cg-home">
      <div className="cg-intro">
        <span className="cg-eyebrow">
          <ShieldCheck /> HUMAN-SUPERVISED DEVELOPMENT
        </span>
        <h1>Build with confidence.</h1>
        <p>
          Connect a repository once, run a task against its pinned commit, and
          review evidence before anything is integrated.
        </p>
        <button onClick={onDashboard}>
          View dashboard <ArrowRight />
        </button>
      </div>

      <div className="wf-panel">
        <h3>Where things stand</h3>
        <div className="wf-bar">
          <span className="wf-chip">
            <GitFork />
            {connected ? (
              <>
                <b>{imported!.repository}</b> · {imported!.commit.slice(0, 12)}
              </>
            ) : (
              <>
                <b>{project}</b> · local workspace only
              </>
            )}
          </span>
          <span className={"wf-chip " + (cloud ? "ok" : "warn")}>
            {cloud ? "model configured" : "model disabled · static workflows only"}
          </span>
        </div>
        <p className="wf-note">
          {connected
            ? "Every development workflow shares this repository, branch and commit."
            : "Connect a repository to work against a pinned commit. Local static analysis works without one."}
        </p>
      </div>

      <div className="wf-panel">
        <h3>Start here</h3>
        <div className="cc-routes">
          {onRepositories && (
            <button onClick={onRepositories}>
              <b>
                <GitFork /> Repositories
              </b>
              <span>
                {connected
                  ? "Switch, reindex or inspect repository sessions."
                  : "Connect a repository and pin a commit."}
              </span>
            </button>
          )}
          {onWorkflow && (
            <button onClick={onWorkflow}>
              <b>
                <Flow /> Fix a bug
              </b>
              <span>
                Diagnose, edit and verify. Every workflow uses the same lifecycle
                and the same evidence rules.
              </span>
            </button>
          )}
          {onMemory && (
            <button onClick={onMemory}>
              <b>
                <Brain /> Agent Memory
              </b>
              <span>
                See what has been stored about this project, and delete any of it.
              </span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
