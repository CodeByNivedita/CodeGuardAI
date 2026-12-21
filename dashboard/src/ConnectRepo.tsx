import { useState } from "react";
import { GitBranch, LoaderCircle, Plus } from "lucide-react";
import {
  connectRepository,
  looksLikeRepoUrl,
  normaliseUrl,
  type Preview,
} from "./connect";
import type { Imported } from "./RepoAgent";
import "./workflow.css";

/**
 * Connect any public GitHub repository, inline, from wherever you are.
 *
 * Connecting used to live only on its own page, so the repository selector on
 * a workflow looked like a forced choice between "your" local workspace and
 * nothing. It was never restricted to the user's own repositories — any public
 * repository has always been accepted — but you had to leave the task to say
 * so. This puts the URL field next to the selector.
 */
export default function ConnectRepo({
  onImported,
  disabled,
  onCancel,
}: {
  onImported: (repo: Imported | null) => void;
  disabled?: boolean;
  onCancel?: () => void;
}) {
  const [url, setUrl] = useState("");
  const [branch, setBranch] = useState("");
  const [meta, setMeta] = useState<Preview | null>(null);
  const [stage, setStage] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const normalised = normaliseUrl(url);
  const valid = looksLikeRepoUrl(url);

  async function connect(chosenBranch = branch) {
    if (busy || !valid) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await connectRepository(url, chosenBranch, setStage);
      setMeta(result.meta);
      setBranch(result.meta.branch);
      setNotice(result.notice);
      onImported(result.imported);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Connection failed.");
    } finally {
      setBusy(false);
      setStage("");
    }
  }

  return (
    <div className="wf-connect">
      <label htmlFor="wf-repo-url">
        Public GitHub repository URL — any owner, not only your own
      </label>
      <div className="wf-connect-row">
        <input
          id="wf-repo-url"
          value={url}
          disabled={disabled || busy}
          placeholder="https://github.com/owner/repository"
          onChange={(event) => {
            setUrl(event.target.value);
            setMeta(null);
            setError("");
            setNotice("");
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" && valid && !busy) void connect();
          }}
        />
        <button
          className="wf-primary"
          disabled={disabled || busy || !valid}
          onClick={() => void connect()}
        >
          {busy ? <LoaderCircle className="cg-spin" size={17} /> : <Plus size={17} />}
          Connect
        </button>
        {onCancel && (
          <button disabled={busy} onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
      {url.trim() && !valid && (
        <p className="wf-note">
          Expected https://github.com/owner/repository. A link to a file, branch
          or issue inside the repository works too — it will be trimmed to{" "}
          <code>{normalised || "…"}</code>.
        </p>
      )}
      {stage && (
        <div className="wf-stage" role="status">
          <LoaderCircle className="cg-spin" size={16} />
          <span>{stage}</span>
        </div>
      )}
      {meta && (
        <div className="wf-connect-meta">
          <span>
            <b>{meta.repository}</b> · {meta.commit.slice(0, 12)}
          </span>
          <label>
            <GitBranch size={15} />
            <select
              aria-label="Branch"
              value={branch}
              disabled={disabled || busy}
              onChange={(event) => {
                setBranch(event.target.value);
                void connect(event.target.value);
              }}
            >
              {meta.branches.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </select>
          </label>
        </div>
      )}
      {notice && (
        <p className="wf-note wf-gap" role="status">
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="wf-connect-error">
          {error}
        </p>
      )}
      <p className="wf-note">
        Public repositories only. The commit is pinned and the downloaded bytes
        are verified against it. Nothing is executed on import, and the original
        is never modified.
      </p>
    </div>
  );
}
