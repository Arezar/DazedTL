import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { destination as address, local, roles, RoleFields } from "./TxtRoles";
import type { Settings, TxtRole, QwenStatus } from "../../api/contracts";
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
  const [settings, setSettings] = useState<Settings>();
  const [base, setBase] = useState(local);
  const [overrides, setOverrides] = useState<Record<string, TxtRole>>({});
  const [approved, approve] = useState(false);
  const selected = roles.map(([role]) => ({
    ...(overrides[role] ?? base),
    role,
  }));
  const custom = selected.some(
    (value) =>
      value.connection_id || address(value) !== local.endpoint || value.secret,
  );
  const refreshSettings = () =>
    void action.run(async () => {
      approve(false);
      setSettings(await api.settings());
    });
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
    <details
      className="scenario-text"
      onToggle={(e) => {
        if (e.currentTarget.open && !settings) refreshSettings();
      }}
    >
      <summary>Automatic TXT translation · OpenAI-compatible APIs</summary>
      <p>
        Set Japanese or English → Russian in Options. Qwen 4 runs locally by
        default. Each role can use a separate Chat Completions API. Choose a
        separate output folder to start. Originals stay unchanged.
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

        <ActionRow
          title="API settings"
          description="Test API sends a small JSON request without game data. Providers may charge for tests and translation."
        >
          <Button disabled={blocked} onClick={refreshSettings}>
            Refresh connections
          </Button>
        </ActionRow>
      </ActionList>
      {settings && (
        <>
          <details open className="scenario-text">
            <summary>Default for all roles · {base.model}</summary>
            <RoleFields
              title="Default"
              value={base}
              disabled={blocked}
              settings={settings}
              change={(v) => {
                approve(false);
                setBase(v);
              }}
            />
          </details>
          {roles.map(([role, title], i) => {
            const own = overrides[role];
            const value = selected[i];
            return (
              <details key={role} className="scenario-text">
                <summary>
                  {title} · {own ? "" : "Default · "}
                  {value.model}
                </summary>
                <p>{address(value, settings)}</p>
                <label>
                  <input
                    disabled={blocked}
                    type="checkbox"
                    checked={!!own}
                    onChange={(e) => {
                      approve(false);
                      const next = { ...overrides };
                      if (e.target.checked)
                        next[role] = { ...base, role, secret: "" };
                      else delete next[role];
                      setOverrides(next);
                    }}
                  />{" "}
                  Configure separately
                </label>
                {own && (
                  <RoleFields
                    title={title}
                    settings={settings}
                    disabled={blocked}
                    value={own}
                    change={(v) => {
                      approve(false);
                      setOverrides({ ...overrides, [role]: v });
                    }}
                  />
                )}
              </details>
            );
          })}
          {custom && (
            <Notice tone="warning">
              <p>
                Extracted lines, glossary, character references and drafts may
                be sent to these APIs. No cost estimate is available.
              </p>
              {selected.map((v, i) => (
                <div key={v.role}>
                  {roles[i][1]} · {address(v, settings)} · {v.model}
                </div>
              ))}
              <label>
                <input
                  type="checkbox"
                  disabled={blocked}
                  checked={approved}
                  onChange={(e) => approve(e.target.checked)}
                />{" "}
                Allow this translation using the listed APIs
              </label>
            </Notice>
          )}
        </>
      )}
      <ActionList compact>
        <ActionRow
          title={
            running ? job.stage : "Glossary, translation, editing and review"
          }
          description={
            running
              ? job.requests + " requests · stop takes effect between requests"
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
                !settings ||
                (custom && !approved) ||
                selected.some((v) => !v.model.trim() || !address(v, settings))
              }
              onClick={() =>
                void action.run(async () => {
                  if (!settings) return;
                  const destination = await window.dazedtl.chooseFolder();
                  if (destination)
                    setJob(
                      await api.translation.qwenStart({
                        project_id: projectId,
                        source,
                        destination,
                        vndb,
                        roles: selected,
                        revision: settings.revision,
                        confirmed: true,
                      }),
                    );
                  approve(false);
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
            {job.stage} · {job.requests} requests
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
