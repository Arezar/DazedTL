import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { destination as address, local, roles, RoleFields } from "./TxtRoles";
import { TxtPlanning, Comparison, Usage } from "./TxtPlanning";
import { ReviewLibrary, ProjectGlossary } from "./TxtLibrary";
import type {
  TxtVndb,
  TxtProfile,
  Settings,
  TxtRole,
  QwenStatus,
} from "../../api/contracts";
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
  const [lastVndb, setLastVndb] = useState<TxtVndb>();
  const [novel, setNovel] = useState("");
  const [vndb, setVndb] = useState("");
  const [settings, setSettings] = useState<Settings>();
  const [profile, setProfile] = useState<TxtProfile>();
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
      const next = await api.translation.txtProfile(projectId);
      const connections = await api.settings();
      setLastVndb(next.vndb);
      if (!settings && next.roles.length) {
        setBase(next.roles.find((r) => r.role === "default") ?? local);
        setOverrides(
          Object.fromEntries(
            next.roles
              .filter((r) => r.role !== "default")
              .map((r) => [r.role, r]),
          ),
        );
      }
      setProfile(next);
      setSettings(connections);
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
        if (next.state === "done") {
          const updated = await api.translation.txtProfile(projectId);
          if (!live) return;
          setProfile(updated);
        }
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
                if (folder) {
                  approve(false);
                  setSource(folder);
                }
              })
            }
          >
            Choose TXT folder…
          </Button>
        </ActionRow>
        <ActionRow
          title="Персонажи из VNDB"
          description="На api.vndb.org отправляется только ID новеллы. Список без спойлеров сохранится в проекте."
        >
          <input
            aria-label="Ссылка или ID VNDB"
            placeholder="https://vndb.org/v…/chars"
            disabled={blocked}
            value={novel}
            onChange={(e) => setNovel(e.target.value)}
          />
          <Button
            disabled={blocked || !novel.trim()}
            onClick={() =>
              void action.run(async () => {
                const info = await api.translation.txtVndb(
                  projectId,
                  novel.trim(),
                );
                setVndb(info.path);
                setNovel(info.novel);
                setLastVndb(info);
                approve(false);
              }, "Список VNDB подключён. Нажми «Рассчитать», чтобы увидеть совпадения.")
            }
          >
            Загрузить из VNDB
          </Button>
        </ActionRow>
        <ActionRow
          title="Справочник персонажей"
          description={
            vndb && lastVndb?.path === vndb
              ? lastVndb.novel + " · карточек: " + lastVndb.count
              : vndb || "Можно использовать локальный JSON"
          }
        >
          <Button
            disabled={blocked}
            onClick={() =>
              void action.run(async () => {
                const file = await window.dazedtl.chooseTranslationFile();
                if (file) {
                  approve(false);
                  setVndb(file);
                }
              })
            }
          >
            Выбрать JSON…
          </Button>
          {lastVndb && !vndb && (
            <Button
              disabled={blocked}
              onClick={() => {
                setVndb(lastVndb.path);
                setNovel(lastVndb.novel);
                approve(false);
              }}
            >
              Подключить {lastVndb.novel}
            </Button>
          )}
          {vndb && (
            <Button
              disabled={blocked}
              onClick={() => {
                approve(false);
                setVndb("");
              }}
            >
              Отключить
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
          {profile && (
            <ProjectGlossary
              projectId={projectId}
              profile={profile}
              disabled={blocked}
              update={setProfile}
            />
          )}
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
          <ActionList compact>
            <ActionRow
              title="Project roles"
              description="Save models, role assignments, JSON mode and connections. Re-enter temporary keys after reopening, or use saved connections from Settings."
            >
              <Button
                disabled={blocked}
                onClick={() =>
                  void action.run(async () => {
                    setProfile(
                      await api.translation.txtSaveRoles(
                        projectId,
                        [base, ...Object.values(overrides)].map((r) => ({
                          ...r,
                          secret: "",
                        })),
                      ),
                    );
                  }, "Role settings saved for this project.")
                }
              >
                Save project roles
              </Button>
            </ActionRow>
          </ActionList>
          {action.notice && <p role="status">{action.notice}</p>}
          <TxtPlanning
            projectId={projectId}
            settings={settings}
            source={source}
            selected={selected}
            vndb={vndb}
            blocked={blocked}
            started={(next) => {
              approve(false);
              setJob(next);
            }}
          />
          {custom && (
            <Notice tone="warning">
              <p>
                Extracted lines, project glossary, earlier scene summaries,
                character references and drafts may be sent to these APIs. Rates
                can change.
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
        <p>
          {job.stage} · {job.requests} requests · <code>{job.folder}</code>
        </p>
      )}
      {job?.usage && <Usage key={job.folder} items={job.usage} />}
      {job?.comparison && (
        <Comparison key={job.folder} report={job.comparison} />
      )}
      {profile && (
        <ReviewLibrary
          projectId={projectId}
          key={profile.language}
          profile={profile}
          disabled={blocked}
          update={setProfile}
          load={load}
        />
      )}
    </details>
  );
}
