import {useState} from "react";

export type Suggestion = {
  cause: string;
  code: string;
  rows: [string, string, string][];
};

export function FixReview({value}: {value: Suggestion}) {
  const [message, setMessage] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(value.code);
      setMessage("Copied");
    } catch {
      setMessage("Select the corrected code below and copy manually.");
    }
  }
  return <section className="fix-review">
    <p><b>Likely cause · AI suggestion</b><br/>{value.cause}</p>
    <p>Docker syntax passed. Runtime behavior and safety are untested. Accept records your choice only.</p>
    <div className="fix-grid">
      <b>Before</b><b>After</b>
      {value.rows.flatMap(([kind, before, after], index) => [
        <code key={index+"b"} className={kind !== "equal" && before ? "removed" : ""}>{before}</code>,
        <code key={index+"a"} className={kind !== "equal" && after ? "added" : ""}>{after}</code>
      ])}
    </div>
    <button type="button" onClick={copy}>Copy Fixed Code</button> <span role="status">{message}</span>
    <details><summary>Corrected Python</summary><pre>{value.code}</pre></details>
  </section>;
}
