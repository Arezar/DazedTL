import { useState } from "react";
import { api } from "../../api/client";
import type { PreparedTxt, TxtReview, ManualFile } from "../../api/contracts";
import { useAction } from "../../state/useAction";
import { ActionList, ActionRow } from "../../ui/ActionList";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";

type Props = { projectId: string; disabled: boolean };

export function ScenarioText({
  projectId,
  disabled,
  load,
}: Props & { load: (path: string) => void }) {
  const action = useAction();
  const [source, setSource] = useState("");
  const [codes, setCodes] = useState(false);
  const [result, setResult] = useState<PreparedTxt>();
  const blocked = disabled || action.busy;
  return (
    <details className="scenario-text">
      <summary>Prepare TXT scenarios</summary>
      <p>
        Japanese or English to Russian. Choose a folder of scenario files and a
        separate output folder. Preparation stays on this computer.
      </p>
      <ActionList compact>
        <ActionRow title="Source" description={source}>
          <Button
            disabled={blocked}
            onClick={() =>
              void action.run(async () => {
                const folder = await window.dazedtl.chooseFolder();
                if (folder) {
                  setSource(folder);
                  setResult(undefined);
                }
              })
            }
          >
            Choose TXT folder…
          </Button>
        </ActionRow>
        <ActionRow
          label={
            <label>
              <input
                type="checkbox"
                disabled={blocked}
                checked={codes}
                onChange={(e) => {
                  setCodes(e.target.checked);
                  setResult(undefined);
                  action.clear();
                }}
              />{" "}
              Protect supported inline codes
            </label>
          }
        >
          <Button
            disabled={blocked || !source}
            onClick={() =>
              void action.run(async () => {
                const folder = await window.dazedtl.chooseFolder();
                if (folder) {
                  setResult(undefined);
                  setResult(
                    await api.translation.prepareTxt(
                      projectId,
                      source,
                      folder,
                      codes,
                    ),
                  );
                }
              })
            }
          >
            {action.busy ? "Working…" : "Choose output and prepare…"}
          </Button>
        </ActionRow>
      </ActionList>
      {action.error && <Notice tone="warning">{action.error}</Notice>}
      {result && (
        <div role="status">
          <p>
            {result.files} files · {result.scenes} scenes · {result.lines} lines
            · {result.skipped} skipped
          </p>
          {result.errors.length > 0 && (
            <Notice tone="warning">{result.errors.join("\n")}</Notice>
          )}
          <p>Open preview.html in {result.folder}</p>
          {result.sample.map((line, i) => (
            <div key={i}>{line}</div>
          ))}
          {result.path && (
            <Button disabled={blocked} onClick={() => load(result.path)}>
              Load prepared text
            </Button>
          )}
        </div>
      )}
    </details>
  );
}

type ContextName = "glossary" | "game";
function insert(current: string, text: string, name: ContextName) {
  const rows = current.split("\n");
  const [header, line] = text.split("\n");
  if (name === "glossary") {
    const source = line.split(" (")[0].trim();
    if (
      rows.some((row) =>
        row
          .split("(")[0]
          .split(/[/／,]/)
          .some((alias) => alias.trim() === source),
      )
    )
      return;
    const index = rows.indexOf(header);
    if (index >= 0) {
      rows.splice(index + 1, 0, line);
      return rows.join("\n");
    }
  } else if (rows.includes(text)) return;
  return [current.trimEnd(), text].filter(Boolean).join("\n\n");
}

export function TxtReviewPanel({
  loaded,
  projectId,
  disabled,
  current,
  edit,
}: Props & {
  loaded: ManualFile;
  current: (name: ContextName) => string | undefined;
  edit: (name: ContextName, text: string) => void;
}) {
  const action = useAction();
  const [choice, setChoice] = useState<{
    endpoint: string;
    model: string;
    revision: number;
    id: string;
  }>();
  const [review, setReview] = useState<TxtReview>();
  const [index, setIndex] = useState(0);
  const count = review ? review.terms.length + review.scenes.length : 0;
  const name = review && index < review.terms.length ? "glossary" : "game";
  const item =
    review &&
    (review.terms[index] ?? review.scenes[index - review.terms.length]);
  const original = current(name);
  const next =
    item?.allowed && original !== undefined
      ? insert(original, item.text, name)
      : undefined;
  return (
    <div className="scenario-text">
      {!review ? (
        choice ? (
          <Notice>
            Send {loaded.lines} prepared lines and speaker labels from{" "}
            {loaded.name} to {choice.model} at {choice.endpoint}? Check that
            your server does not forward requests. Stay here until the review
            opens.
            <div>
              <Button
                disabled={disabled || action.busy}
                onClick={() =>
                  void action.run(async () => {
                    const result = await api.translation.analyzeTxt(
                      projectId,
                      loaded.sha256,
                      choice.id,
                      choice.revision,
                      choice.model,
                    );
                    setChoice(undefined);
                    setIndex(0);
                    setReview(result);
                  })
                }
              >
                {action.busy ? "Analyzing…" : "Confirm local analysis"}
              </Button>{" "}
              <Button
                disabled={action.busy}
                onClick={() => {
                  setChoice(undefined);
                  action.clear();
                }}
              >
                Cancel
              </Button>
            </div>
          </Notice>
        ) : (
          <div>
            <Button
              disabled={disabled || action.busy}
              onClick={() =>
                void action.run(async () => {
                  const settings = await api.settings();
                  const connection = settings.connections.find(
                    (entry) => entry.id === settings.activeConnectionId,
                  );
                  if (
                    !connection?.probeEndpoint ||
                    !connection.keyless ||
                    !connection.model ||
                    !/^http:\/\/127\.0\.0\.1:\d+\/v1\/chat\/completions$/.test(
                      connection.probeEndpoint,
                    )
                  )
                    throw new Error(
                      "Save a keyless General chat model in Settings at http://127.0.0.1:PORT/v1 first.",
                    );
                  setChoice({
                    id: connection.id,
                    endpoint: connection.probeEndpoint,
                    model: connection.model,
                    revision: settings.revision,
                  });
                })
              }
            >
              Analyze TXT locally…
            </Button>{" "}
            <Button
              disabled={disabled || action.busy}
              onClick={() =>
                void action.run(async () => {
                  const path = await window.dazedtl.chooseTranslationFile();
                  if (path) {
                    setIndex(0);
                    setReview(await api.translation.reviewTxt(projectId, path));
                  }
                })
              }
            >
              Review TXT draft…
            </Button>
          </div>
        )
      ) : (
        <>
          <div>
            <Button disabled={!index} onClick={() => setIndex(index - 1)}>
              Previous
            </Button>{" "}
            {count ? index + 1 : 0} / {count}{" "}
            <Button
              disabled={index + 1 >= count}
              onClick={() => setIndex(index + 1)}
            >
              Next
            </Button>{" "}
            {item && (
              <Button
                disabled={disabled || next === undefined}
                onClick={() => {
                  if (next !== undefined) edit(name, next);
                }}
              >
                Add to draft
              </Button>
            )}{" "}
            <Button onClick={() => setReview(undefined)}>Close review</Button>
          </div>
          {item ? (
            <div className="scenario-proposal">
              {item.conflict && (
                <Notice tone="warning">
                  Multiple proposals for this name. Compare them before saving.
                </Notice>
              )}
              <strong>{item.text}</strong>
              <div>Uncertainty — {item.uncertainty}</div>
              <div>{item.evidence}</div>
              {!item.allowed ? (
                <small>
                  Unsupported glossary syntax. Edit this entry manually.
                </small>
              ) : (
                next === undefined && (
                  <small>
                    Check the existing entry or document availability before
                    editing manually.
                  </small>
                )
              )}
            </div>
          ) : (
            <p>No suggestions in this draft.</p>
          )}
        </>
      )}
      {action.error && <Notice tone="warning">{action.error}</Notice>}
    </div>
  );
}
