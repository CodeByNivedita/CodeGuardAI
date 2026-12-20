// Repository URL handling. Run from the repository root:
//   node --experimental-strip-types dashboard/connect.test.mjs
//
// The point under test: any public repository is accepted, whoever owns it.
import assert from "node:assert/strict";
import { normaliseUrl, looksLikeRepoUrl } from "./src/connect.ts";

// Any owner, not only the user's own.
for (const owner of ["CodeByNivedita", "expressjs", "more-itertools", "gitalk",
                     "a", "torvalds", "Open-Source-Org"]) {
  const url = `https://github.com/${owner}/project`;
  assert.equal(looksLikeRepoUrl(url), true, owner);
  assert.equal(normaliseUrl(url), url, owner);
}

// Forms people actually paste all resolve to the repository root.
const canonical = "https://github.com/expressjs/express";
for (const input of [
  "https://github.com/expressjs/express",
  "https://github.com/expressjs/express/",
  "http://github.com/expressjs/express",
  "github.com/expressjs/express",
  "www.github.com/expressjs/express",
  "  https://github.com/expressjs/express  ",
  "https://github.com/expressjs/express.git",
  "git@github.com:expressjs/express.git",
  "https://github.com/expressjs/express/tree/master/lib",
  "https://github.com/expressjs/express/blob/master/lib/response.js",
  "https://github.com/expressjs/express/issues/7560",
  "https://github.com/expressjs/express#readme",
  "https://github.com/expressjs/express?tab=readme-ov-file",
]) {
  assert.equal(normaliseUrl(input), canonical, input);
  assert.equal(looksLikeRepoUrl(input), true, input);
}

// Dots inside a repository name survive; only a trailing .git is stripped.
assert.equal(normaliseUrl("https://github.com/owner/repo.js"),
             "https://github.com/owner/repo.js");
assert.equal(normaliseUrl("https://github.com/owner/repo.js.git"),
             "https://github.com/owner/repo.js");

// Not repositories.
for (const input of ["", "   ", "https://github.com", "https://github.com/owner",
                     "https://gitlab.com/owner/repo", "https://example.com/a/b",
                     "https://evilgithub.com/owner/repo", "not a url"]) {
  assert.equal(looksLikeRepoUrl(input), false, JSON.stringify(input));
}

// A look-alike host must not be normalised into github.com.
assert.notEqual(normaliseUrl("https://github.com.evil.test/owner/repo"), canonical);

console.log("connect.test.mjs OK");
