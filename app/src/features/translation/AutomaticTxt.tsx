import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { QwenStatus } from "../../api/contracts";
import { useAction } from "../../state/useAction";
import { ActionList, ActionRow } from "../../ui/ActionList";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";

export function AutomaticTxt({
  projectId,
  disabled,
  load,
}: {
  projectId: string;
  disabled: boolean;
  load: (path: string) => void;
}) {
  const action = useAction();
  const { report } = action;
  const [job, setJob] = useState<QwenStatus>();
  const [source, setSource] = useState("");
  const [vndb, setVndb] = useState("");
  const [port, setPort] = useState("47831");
  const [model, setModel] = useState("qwen4-35b-a3b-ud-iq4_xs");
  const running = job?.state === "running" || job?.state === "stopping";
  const blocked = disabled || action.busy || running || !job;
  const poll = !job || running;
  useEffect(() => {
    if (!poll) return;
    let live = true;
    let timer: number | undefined;
    async function refresh() {
      try {
        const next = await api.translation.qwenStatus(projectId);
        if (!live) return;
        setJob(next);
        if (next.state !== "running" && next.state !== "stopping") return;
      } catch (error) {
        if (live) report(error);
      }
      if (live) timer = window.setTimeout(() => void refresh(), 1500);
    }
    void refresh();
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [projectId, poll, report]);
  return (
    <details className="scenario-text">
      <summary>Automatic TXT translation · Qwen 4</summary>
      <p>
        Set Japanese or English → Russian in Options. Starting sends extracted
        lines and context to the local server only. Choose a separate output
        folder to start. Originals stay unchanged.
      </p>
      <ActionList compact>
        <ActionRow title="Scenario files" description={source}>
          <Button
            disabled={blocked}
            onClick={() =>
              void action.run(async () => {
                const folder = await window.dazedtl.chooseFolder();
                if (folder) setSource(folder);
              })
            }
          >
            Choose TXT folder…
          </Button>
        </ActionRow>
        <ActionRow
          title="Character references"
          description={vndb || "Optional local VNDB export"}
        >
          <Button
            disabled={blocked}
            onClick={() =>
              void action.run(async () => {
                const file = await window.dazedtl.chooseTranslationFile();
                if (file) setVndb(file);
              })
            }
          >
            Choose JSON…
          </Button>
          {vndb && (
            <Button disabled={blocked} onClick={() => setVndb("")}>
              Clear
            </Button>
          )}
        </ActionRow>
        <ActionRow title="Model ID">
          <input
            aria-label="Local Qwen model"
            size={28}
            disabled={blocked}
            value={model}
            onChange={(e) => setModel(e.target.value)}
          />
        </ActionRow>
        <ActionRow
          title="Local API port"
          description="127.0.0.1 · /v1/chat/completions"
        >
          <input
            aria-label="Local API port"
            type="number"
            min={1}
            max={65535}
            value={port}
            disabled={blocked}
            onChange={(e) => setPort(e.target.value)}
          />
        </ActionRow>
        <ActionRow
          title={
            running ? job.stage : "Glossary, translation, editing and review"
          }
          description={
            running
              ? job.requests +
                " local requests · stop takes effect between requests"
              : "Rebuilt files go into a new restored folder."
          }
        >
          {running ? (
            <Button
              disabled={action.busy || job.state === "stopping"}
              onClick={() =>
                void action.run(async () =>
                  setJob(await api.translation.qwenStop(projectId)),
                )
              }
            >
              {job.state === "stopping" ? "Stopping…" : "Stop"}
            </Button>
          ) : (
            <Button
              variant="primary"
              disabled={
                blocked ||
                !source ||
                !model.trim() ||
                !Number.isInteger(+port) ||
                +port < 1 ||
                +port > 65535
              }
              onClick={() =>
                void action.run(async () => {
                  const destination = await window.dazedtl.chooseFolder();
                  if (destination)
                    setJob(
                      await api.translation.qwenStart({
                        project_id: projectId,
                        source,
                        destination,
                        vndb,
                        port: +port,
                        model,
                        confirmed: true,
                      }),
                    );
                })
              }
            >
              Choose output and start…
            </Button>
          )}
        </ActionRow>
      </ActionList>
      {action.error && <Notice tone="warning">{action.error}</Notice>}
      {job && job.state !== "idle" && !running && (
        <>
          <p>
            {job.stage} · {job.requests} local requests
          </p>
          <p>
            <code>{job.folder}</code>
          </p>
          {job.state === "done" && (
            <>
              <p>
                {job.count} {job.count === 1 ? "line" : "lines"} flagged for
                review. See warnings.json for all flags and preview.html for
                skipped files.
              </p>
              {job.warnings.map((row) => (
                <details key={row.id}>
                  <summary>
                    {row.reason} · {row.source}
                  </summary>
                  <p>Draft · {row.draft}</p>
                  <p>Final · {row.final}</p>
                  <code>{row.id}</code>
                </details>
              ))}
              <Button
                disabled={blocked}
                onClick={() => load(job.folder + "/final.json")}
              >
                Load final translation
              </Button>
            </>
          )}
        </>
      )}
    </details>
  );
}
