import { t } from "../../ui/locale";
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
      <summary>{t("Prepare TXT scenarios")}</summary>
      <p>
        {t(
          "Japanese or English to Russian. Choose a folder of scenario files and a separate output folder. Preparation stays on this computer.",
        )}
      </p>
      <ActionList compact>
        <ActionRow title={t("Source")} description={source}>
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
            {t("Choose TXT folder…")}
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
              {t("Protect supported inline codes")}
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
            {action.busy ? t("Working…") : t("Choose output and prepare…")}
          </Button>
        </ActionRow>
      </ActionList>
      {action.error && <Notice tone="warning">{t(action.error)}</Notice>}
      {result && (
        <div role="status">
          <p>
            {t("Files")} {result.files} · {t("Scenes")} {result.scenes} ·{" "}
            {t("Lines")} {result.lines} · {t("Skipped files")} {result.skipped}
          </p>
          {result.errors.length > 0 && (
            <Notice tone="warning">{result.errors.join("\n")}</Notice>
          )}
          <p>
            {t("Open preview.html in")} {result.folder}
          </p>
          {result.sample.map((line, i) => (
            <div key={i}>{line}</div>
          ))}
          {result.path && (
            <Button disabled={blocked} onClick={() => load(result.path)}>
              {t("Load prepared text")}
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
            <p>
              {t(
                "Send the prepared lines and speaker labels to this model for analysis?",
              )}
            </p>
            <p>
              {loaded.name} · {t("Lines")} {loaded.lines} · {choice.model} ·{" "}
              {choice.endpoint}
            </p>
            {t(
              "Check that your server does not forward requests. Stay here until the review opens.",
            )}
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
                {action.busy ? t("Analyzing…") : t("Confirm local analysis")}
              </Button>{" "}
              <Button
                disabled={action.busy}
                onClick={() => {
                  setChoice(undefined);
                  action.clear();
                }}
              >
                {t("Cancel")}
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
                      t(
                        "Save a keyless General chat model in Settings at http://127.0.0.1:PORT/v1 first.",
                      ),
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
              {t("Analyze TXT locally…")}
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
              {t("Review TXT draft…")}
            </Button>
          </div>
        )
      ) : (
        <>
          <div>
            <Button disabled={!index} onClick={() => setIndex(index - 1)}>
              {t("Previous")}
            </Button>{" "}
            {count ? index + 1 : 0} / {count}{" "}
            <Button
              disabled={index + 1 >= count}
              onClick={() => setIndex(index + 1)}
            >
              {t("Next")}
            </Button>{" "}
            {item && (
              <Button
                disabled={disabled || next === undefined}
                onClick={() => {
                  if (next !== undefined) edit(name, next);
                }}
              >
                {t("Add to draft")}
              </Button>
            )}{" "}
            <Button onClick={() => setReview(undefined)}>
              {t("Close review")}
            </Button>
          </div>
          {item ? (
            <div className="scenario-proposal">
              {item.conflict && (
                <Notice tone="warning">
                  {t(
                    "Multiple proposals for this name. Compare them before saving.",
                  )}
                </Notice>
              )}
              <strong>{item.text}</strong>
              <div>
                {t("Uncertainty —")} {t(item.uncertainty)}
              </div>
              <div>{item.evidence}</div>
              {!item.allowed ? (
                <small>
                  {t("Unsupported glossary syntax. Edit this entry manually.")}
                </small>
              ) : (
                next === undefined && (
                  <small>
                    {t(
                      "Check the existing entry or document availability before editing manually.",
                    )}
                  </small>
                )
              )}
            </div>
          ) : (
            <p>{t("No suggestions in this draft.")}</p>
          )}
        </>
      )}
      {action.error && <Notice tone="warning">{t(action.error)}</Notice>}
    </div>
  );
}
