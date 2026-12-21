/**
 * Connecting a public GitHub repository — one implementation.
 *
 * Any public `https://github.com/owner/repo` works; there is no allow-list and
 * no notion of "your" repositories. The backend resolves the default branch,
 * pins the commit, and verifies the downloaded bytes against it.
 *
 * The flow tries a full archive import first, because that is what enables
 * isolated runtime verification, and falls back to a verified source-only
 * snapshot when the archive cannot be expanded — the Windows filename case the
 * V2 report records. The caller is told which of the two happened so the UI can
 * say so plainly instead of implying the repair path is fully available.
 */
import type { Imported } from "./RepoAgent";

export type Preview = {
  repository: string;
  branch: string;
  branches: string[];
  commit: string;
  entries: { path: string; type: string }[];
  truncated: boolean;
};

export type Stage = (message: string) => void;

export class ConnectError extends Error {}

function auth() {
  return {
    Authorization:
      "Bearer " + (location.hash.slice(1) || sessionStorage.getItem("cg") || ""),
  };
}

/** Normalise what people actually paste into a repository URL. */
export function normaliseUrl(input: string): string {
  let value = (input || "").trim();
  if (!value) return "";
  value = value.replace(/^git@github\.com:/i, "https://github.com/");
  if (!/^https?:\/\//i.test(value)) value = "https://" + value.replace(/^\/+/, "");
  value = value.replace(/^http:\/\//i, "https://");
  // Accept a link copied from anywhere in a repository: tree, blob, issues.
  const match = value.match(
    /^https:\/\/(?:www\.)?github\.com\/([A-Za-z0-9][A-Za-z0-9-]{0,38})\/([A-Za-z0-9_.-]{1,100})(?:[/#?].*)?$/i,
  );
  if (!match) return value;
  const repo = match[2].replace(/\.git$/i, "");
  return `https://github.com/${match[1]}/${repo}`;
}

export function looksLikeRepoUrl(input: string): boolean {
  return /^https:\/\/github\.com\/[A-Za-z0-9][A-Za-z0-9-]{0,38}\/[A-Za-z0-9_.-]{1,100}$/.test(
    normaliseUrl(input),
  );
}

export async function previewRepo(url: string, branch = ""): Promise<Preview> {
  const response = await fetch(
    "/api/github-preview?" + new URLSearchParams({ url, branch }),
    { headers: auth() },
  );
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new ConnectError(
      detail.error ||
        "Repository unavailable. Check that it is public, and check the URL, branch, connectivity and GitHub rate limit.",
    );
  }
  return response.json();
}

export async function importSnapshot(
  url: string,
  meta: Preview,
  { sourceOnly = false, folder = "" } = {},
): Promise<Imported> {
  const args = new URLSearchParams({
    url,
    branch: meta.branch,
    commit: meta.commit,
    multi_only: String(sourceOnly),
    folder,
  });
  const response = await fetch("/api/github-import?" + args, {
    method: "POST",
    headers: auth(),
  });
  if (!response.ok) {
    const detail = await response.json().catch(() => ({}));
    throw new ConnectError(
      detail.error ||
        (response.status === 409
          ? "Dashboard busy. Retry shortly."
          : "Import refused (HTTP " + response.status + ")."),
    );
  }
  return response.json();
}

export type Connected = {
  meta: Preview;
  imported: Imported;
  scope: "archive" | "source-only";
  notice: string;
};

/**
 * Resolve, pin and import a repository, falling back to a source-only snapshot.
 */
export async function connectRepository(
  rawUrl: string,
  branch = "",
  stage: Stage = () => {},
): Promise<Connected> {
  const url = normaliseUrl(rawUrl);
  if (!looksLikeRepoUrl(url)) {
    throw new ConnectError(
      "That does not look like a repository URL. Use https://github.com/owner/repository.",
    );
  }
  stage("Resolving repository, branch and commit…");
  const meta = await previewRepo(url, branch);
  try {
    stage("Downloading the pinned commit and scanning supported languages…");
    return {
      meta,
      imported: await importSnapshot(url, meta),
      scope: "archive",
      notice: "",
    };
  } catch (archiveError) {
    const reason =
      archiveError instanceof Error ? archiveError.message : "Unavailable.";
    stage("Archive unavailable; fetching a verified source snapshot…");
    try {
      return {
        meta,
        imported: await importSnapshot(url, meta, { sourceOnly: true }),
        scope: "source-only",
        notice:
          "Full archive import failed: " +
          reason +
          " A verified source snapshot was used instead. Existing files can be patched and statically checked, but dependencies cannot be prepared, so runtime verification is unavailable.",
      };
    } catch (sourceError) {
      throw new ConnectError(
        "Source snapshot also failed: " +
          (sourceError instanceof Error ? sourceError.message : "Unavailable.") +
          " Select a smaller folder on the Repositories page, or retry.",
      );
    }
  }
}
