import { useEffect, useEffectEvent, useRef, useState } from "react";
import { api } from "../../api/client";
import { destination as address, local, roles, RoleFields } from "./TxtRoles";
import { TxtPlanning, Comparison, Usage, costLabel } from "./TxtPlanning";
import { ReviewLibrary, ProjectGlossary } from "./TxtLibrary";
import type {
  TxtVndb,
  TxtEstimate,
  TxtProfile,
  Settings,
  TxtRole,
  QwenStatus,
} from "../../api/contracts";
import { registerLeaveGuard } from "../../state/leaveGuards";
import { useRead } from "../../state/useRead";
import { useAction } from "../../state/useAction";
import { ActionList, ActionRow } from "../../ui/ActionList";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";

import { ActionBar } from "../../ui/ActionBar";
import { PageBody } from "../../ui/PageLayout";
import { t } from "../../ui/locale";
import { GameLanguagesRow } from "../project/GameLanguages";
import { useLanguages } from "../../app/LanguagesProvider";

const steps = [
  "Sources",
  "Context",
  "Models",
  "Cost",
  "Translation",
  "Review and rebuild",
] as const;
type Step = (typeof steps)[number];
function readPaths(key: string) {
  try {
    const saved = JSON.parse(localStorage.getItem(key) || "{}");
    const path = (v: unknown) => (typeof v === "string" ? v : "");
    return {
      source: path(saved.source),
      destination: path(saved.destination),
      vndb: path(saved.vndb),
    };
  } catch {
    return { source: "", destination: "", vndb: "" };
  }
}

function stageLabel(stage: string) {
  return stage
    .split(" · ")
    .map((value) => {
      const comparing = /^Comparing ([A-D])$/.exec(value);
      if (comparing) return t("Comparison") + " · " + comparing[1];
      const lines = /^(\d+) lines$/.exec(value);
      const skipped = /^(\d+) skipped files$/.exec(value);
      const comparison = /^(\d+) of (\d+) succeeded$/.exec(value);
      if (comparison)
        return (
          t("Successful models") + " · " + comparison[1] + " / " + comparison[2]
        );
      if (lines) return t("Lines") + " · " + lines[1];
      if (skipped) return t("Skipped files") + " · " + skipped[1];
      return t(value);
    })
    .join(" · ");
}

function Progress({ job }: { job: QwenStatus }) {
  const progress = job.progress;
  const total = progress?.lines ?? progress?.files;
  const done = progress?.lines_done ?? progress?.files_done ?? 0;
  const stage = stageLabel(job.stage);
  return (
    <div className="txt-progress">
      <div>
        <strong>{stage}</strong>
        {progress?.files !== undefined && (
          <>
            {" "}
            · {t("Files")} {done}/{progress.files} · {t("Skipped files")}{" "}
            {progress.skipped ?? 0}
          </>
        )}
        {progress?.scenes !== undefined && (
          <>
            {" "}
            · {t("Scenes")} {progress.scenes_done}/{progress.scenes} ·{" "}
            {t("Lines")} {done}/{progress.lines}
          </>
        )}
      </div>
      {!!total && <progress aria-label={stage} value={done} max={total} />}
      {progress?.file && (
        <div className="txt-progress-path" title={progress.file}>
          {progress.file}
        </div>
      )}
      <div className="muted">
        {t("Requests")} {job.requests} ·{" "}
        {job.usage?.length ? costLabel(job.usage) + " · " : ""}
        {job.state === "stopping"
          ? t("Stopping…")
          : t("Stops between requests")}
      </div>
    </div>
  );
}

// Compare only settings that can be saved. Temporary credentials never enter the snapshot.
function roleKey(values: TxtRole[]) {
  return JSON.stringify(
    [...values]
      .sort((a, b) => a.role.localeCompare(b.role))
      .map((r) => [
        r.role,
        r.connection_id,
        r.endpoint,
        r.model,
        r.json_mode,
        r.input_rate ?? "",
        r.output_rate ?? "",
      ]),
  );
}

export function AutomaticTxt({
  projectId,
  disabled,
  load,
  assistantSource,
}: {
  projectId: string;
  disabled: boolean;
  assistantSource?: string;
  load?: (path: string) => void;
}) {
  const action = useAction();
  const { report } = action;
  const [job, setJob] = useState<QwenStatus>();
  const preferenceKey = "dazedtl.txt.paths." + projectId;
  const [saved] = useState(() => readPaths(preferenceKey));
  const [source, setSource] = useState(saved.source);
  const [destination, setDestination] = useState(saved.destination);
  const [step, setStep] = useState<Step>("Sources");
  const [dirty, setDirty] = useState(false);
  const [separate, setSeparate] = useState(false);
  const body = useRef<HTMLDivElement>(null);
  const languages = useLanguages();
  const validPair =
    ["Japanese", "English"].includes(languages.source) &&
    languages.target === "Russian";
  const [estimate, saveEstimate] = useState<{
    key: string;
    value: TxtEstimate;
  }>();
  const [lastVndb, setLastVndb] = useState<TxtVndb>();
  const [novel, setNovel] = useState("");
  const [vndb, setVndb] = useState(saved.vndb);
  useEffect(() => {
    try {
      localStorage.setItem(
        preferenceKey,
        JSON.stringify({ source, destination, vndb }),
      );
    } catch {
      /* Continue without restoring paths next time. */
    }
  }, [preferenceKey, source, destination, vndb]);
  useEffect(() => {
    body.current?.scrollTo(0, 0);
  }, [step]);
  const [settings, setSettings] = useState<Settings>();
  const [limitDraft, setLimitDraft] = useState<TxtProfile["limits"]>();
  const [profile, setProfile] = useState<TxtProfile>();
  const limits = limitDraft ?? profile?.limits;
  const limitsDirty =
    !!limitDraft &&
    JSON.stringify(limitDraft) !== JSON.stringify(profile?.limits);
  const limitNotice = t("Save or reset the request limits under Models.");
  useEffect(() => {
    if (limitsDirty)
      return registerLeaveGuard(async () => {
        throw new Error(limitNotice);
      });
  }, [limitsDirty, limitNotice]);
  const [base, setBase] = useState(local);
  const [overrides, setOverrides] = useState<Record<string, TxtRole>>({});
  const [approved, approve] = useState(false);
  const [baseline, setBaseline] = useState(() => roleKey([local]));
  const [temporary, allowTemporary] = useState("");
  const assignment = [base, ...(separate ? Object.values(overrides) : [])];
  const current = roleKey(assignment);
  const unsaved = current !== baseline && current !== temporary;
  useEffect(() => {
    if (unsaved)
      return registerLeaveGuard(async () => {
        throw new Error(
          t(
            "Save your model settings or select session only on the Models step.",
          ),
        );
      });
  }, [unsaved]);
  const paths = useRead(
    JSON.stringify([projectId, source, destination, vndb]),
    () => api.translation.txtPaths(projectId, source, destination, vndb),
  );
  const problem = paths.error
    ? t("Could not check the selected paths.")
    : paths.value?.source
      ? t("The source folder is unavailable. Select it again.")
      : paths.value?.vndb
        ? t("Choose a different VNDB file or disconnect it in Context.")
        : paths.value?.destination
          ? t(
              "Choose an existing output folder outside the game and source folders.",
            )
          : "";
  const checkReason = paths.pending ? t("Checking folders…") : problem;
  const targetStep =
    paths.value?.vndb && !paths.value.source ? "Context" : "Sources";
  const selected = roles.map(([role]) => ({
    ...((separate && overrides[role]) || base),
    role,
  }));
  const translator = selected.find((r) => r.role === "translator") ?? base;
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
      if (!settings && next.vndb?.path === vndb) setNovel(next.vndb.novel);
      if (!settings && next.roles.length) {
        setBaseline(roleKey(next.roles));
        setBase(next.roles.find((r) => r.role === "default") ?? local);
        setSeparate(next.roles.some((r) => r.role !== "default"));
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
  const initialize = useEffectEvent(refreshSettings);
  useEffect(() => {
    initialize();
  }, [projectId, languages.source, languages.target]);
  const running = job?.state === "running" || job?.state === "stopping";
  const blocked = disabled || action.busy || running || !job;
  const initial = !job;
  const poll = initial || running;
  useEffect(() => {
    if (!poll) return;
    let live = true;

    let timer: number | undefined;
    async function refresh() {
      try {
        const next = await api.translation.qwenStatus(projectId);
        if (!live) return;
        if (next.state === "done" && !initial) {
          try {
            const updated = await api.translation.txtProfile(projectId);
            if (!live) return;
            setProfile(updated);
          } catch (error) {
            if (!live) return;
            report(error);
          }
        }
        if (initial && (next.state === "running" || next.state === "stopping"))
          setStep("Translation");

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
  }, [projectId, initial, poll, report]);

  const estimateKey = JSON.stringify([
    profile?.limits,
    profile?.terms,
    source,
    languages.source,
    languages.target,
    settings?.revision,
    vndb,
    selected.map(({ secret: _secret, ...r }) => r),
  ]);
  const plan = estimate?.key === estimateKey ? estimate.value : undefined;
  const reason = limitsDirty
    ? limitNotice
    : dirty
      ? t("Rebuild or discard your review changes first.")
      : !validPair
        ? t("Select Japanese or English and set the target to Russian.")
        : !source
          ? t("Choose a TXT folder.")
          : !destination
            ? t("Choose a separate output folder.")
            : checkReason
              ? checkReason
              : !settings
                ? t("Refresh connections on the Models step.")
                : selected.some(
                      (v) => !v.model.trim() || !address(v, settings).trim(),
                    )
                  ? t("Check the API address and model for each role.")
                  : disabled
                    ? t("Wait for the current operation to finish.")
                    : custom && !approved
                      ? t("Confirm the API list before starting.")
                      : "";
  const index = steps.indexOf(step);
  const start = () =>
    void action.run(async () => {
      if (!settings || reason || blocked) return;
      approve(false);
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
    });
  const price = plan ? costLabel(plan.usage) : t("Not estimated");
  return (
    <>
      <nav className="txt-steps frame-row" aria-label={t("Automatic TXT")}>
        {steps.map((name, i) => (
          <button
            type="button"
            key={name}
            aria-current={step === name ? "step" : undefined}
            onClick={() => setStep(name)}
          >
            <span>{i + 1}</span> {t(name)}
          </button>
        ))}
      </nav>
      <PageBody ref={body} className="txt-workspace">
        {problem && !running && (
          <Notice tone="warning">
            <span>{problem}</span>
            {step !== targetStep && (
              <Button variant="link" onClick={() => setStep(targetStep)}>
                {t(targetStep)}
              </Button>
            )}
            <Button variant="link" onClick={paths.retry}>
              {t("Check again")}
            </Button>
          </Notice>
        )}
        {unsaved && (
          <Notice>
            <span>{t("Unsaved model settings")}</span>
            {step !== "Models" && (
              <Button variant="link" onClick={() => setStep("Models")}>
                {t("Models")}
              </Button>
            )}
            <Button
              variant="link"
              title={t(
                "Your changes will be lost when you leave this workspace.",
              )}
              onClick={() => {
                allowTemporary(current);
                action.clear();
              }}
            >
              {t("Use for this session only")}
            </Button>
          </Notice>
        )}
        {action.error && <Notice tone="warning">{t(action.error)}</Notice>}
        {action.notice && <p role="status">{t(action.notice)}</p>}
        <section hidden={step !== "Sources"}>
          <p>
            {t(
              "Choose folders for the original TXT files and the translated copies. Originals stay unchanged.",
            )}
          </p>
          {assistantSource && (
            <ActionList compact>
              <ActionRow
                title={t("Prepare TXT with the assistant")}
                description={t(
                  "Use a separate folder of supported scenarios. Confirm translation here only once. After review, copy the result task back to the same assistant chat.",
                )}
              >
                <Button
                  disabled={blocked}
                  onClick={() =>
                    void action.run(async () => {
                      await window.dazedtl.copyText(
                        `For the DazedTL project at ${assistantSource}, prepare input for Automatic TXT only. Follow the project preparation and investigation safeguards. Do not start translation, invoke providers, change the game or advance phases. Find UTF-8 CRLF scenario TXT with literal \\text and \\endtext blocks. If supported, copy the original files byte-for-byte into a new isolated folder outside the game, keeping relative paths. Report its path, unsupported files and any uncertainty. Do not convert other formats or include unrelated files. Wait for the user to run Automatic TXT and provide the verified result task here.`,
                      );
                    }, t("Task copied. Paste it into the assistant chat."))
                  }
                >
                  {t("Copy preparation task")}
                </Button>
              </ActionRow>
            </ActionList>
          )}
          <GameLanguagesRow projectId={projectId} disabled={blocked || dirty} />
          {!validPair && (
            <Notice tone="warning">
              {t("Select Japanese or English and set the target to Russian.")}
            </Notice>
          )}
          <ActionList compact>
            <ActionRow title={t("Scenario files")} description={source}>
              <Button
                disabled={blocked}
                onClick={() =>
                  void action.run(async () => {
                    const folder = await window.dazedtl.chooseFolder();
                    if (folder) {
                      approve(false);
                      setSource(folder);
                      paths.retry();
                    }
                  })
                }
              >
                {t("Choose TXT folder…")}
              </Button>
            </ActionRow>

            <ActionRow title={t("Output folder")} description={destination}>
              <Button
                disabled={blocked}
                onClick={() =>
                  void action.run(async () => {
                    const folder = await window.dazedtl.chooseFolder();
                    if (folder) {
                      approve(false);
                      setDestination(folder);
                      paths.retry();
                    }
                  })
                }
              >
                {t("Choose output folder…")}
              </Button>
            </ActionRow>
            <ActionRow
              title={t("Translator")}
              description={
                translator.model + " · " + address(translator, settings)
              }
            >
              <Button onClick={() => setStep("Models")}>
                {t("Configure models")}
              </Button>
            </ActionRow>
          </ActionList>
        </section>
        <section hidden={step !== "Context"}>
          <ActionList compact>
            <ActionRow
              title={t("VNDB characters")}
              description={t(
                "Only the novel ID is sent to api.vndb.org. The spoiler-free list is saved in this project.",
              )}
            >
              <input
                aria-label={t("VNDB URL or ID")}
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
                  }, t("VNDB list attached. Calculate the estimate to see matches."))
                }
              >
                {t("Load from VNDB")}
              </Button>
            </ActionRow>
            <ActionRow
              title={t("Character reference")}
              description={
                vndb && lastVndb?.path === vndb
                  ? lastVndb.novel +
                    " · " +
                    t("Characters") +
                    " " +
                    lastVndb.count
                  : vndb || t("Use a local JSON file if available.")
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
                      paths.retry();
                    }
                  })
                }
              >
                {t("Choose JSON…")}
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
                  {t("Attach")} {lastVndb.novel}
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
                  {t("Disconnect")}
                </Button>
              )}
            </ActionRow>
          </ActionList>
          {profile && (
            <ProjectGlossary
              key={profile.language}
              projectId={projectId}
              profile={profile}
              disabled={blocked}
              update={setProfile}
            />
          )}
        </section>
        <section hidden={step !== "Models"}>
          {limits && (
            <details open className="scenario-text">
              <summary>{t("Scene context and request limits")}</summary>
              <p>
                {t(
                  "Each role receives the scene and glossary when space permits. For different servers use the smallest context window. Semantic suggestions require review.",
                )}
              </p>
              <ActionList compact>
                {(
                  [
                    ["batch", "Lines per request", 1, 128],
                    ["window", "Context window in tokens", 2048, 1048576],
                    ["output", "Answer limit in tokens", 128, 65536],
                  ] as const
                ).map(([field, label, min, max]) => (
                  <ActionRow
                    key={field}
                    title={t(label)}
                    description={min + " – " + max}
                  >
                    <input
                      aria-label={t(label)}
                      type="number"
                      min={min}
                      max={max}
                      disabled={blocked}
                      value={limits[field] || ""}
                      onChange={(e) =>
                        setLimitDraft({
                          ...limits,
                          [field]: Number(e.target.value),
                        })
                      }
                    />
                  </ActionRow>
                ))}
                <ActionRow title={t("Project limits")}>
                  <Button
                    disabled={blocked || !limitsDirty}
                    onClick={() => setLimitDraft(undefined)}
                  >
                    {t("Undo")}
                  </Button>
                  <Button
                    disabled={blocked || !limitsDirty}
                    onClick={() =>
                      void action.run(async () => {
                        setProfile(
                          await api.translation.txtLimits(projectId, limits),
                        );
                        setLimitDraft(undefined);
                        approve(false);
                        saveEstimate(undefined);
                      }, t("Limits saved"))
                    }
                  >
                    {t("Save limits")}
                  </Button>
                </ActionRow>
              </ActionList>
            </details>
          )}
          <ActionList compact>
            <ActionRow
              title={t("API settings")}
              description={t(
                "Test API sends a small JSON request without game data. Providers may charge for tests and translation.",
              )}
            >
              <Button disabled={blocked} onClick={refreshSettings}>
                {t("Refresh connections")}
              </Button>
            </ActionRow>
          </ActionList>
          {settings && (
            <>
              <details open className="scenario-text">
                <summary>
                  {t("Default for all roles ·")} {base.model}
                </summary>
                <RoleFields
                  title={t("Default")}
                  value={base}
                  disabled={blocked}
                  settings={settings}
                  change={(v) => {
                    approve(false);
                    setBase(v);
                  }}
                />
              </details>
              <label className="txt-toggle">
                <input
                  type="checkbox"
                  checked={separate}
                  disabled={blocked}
                  onChange={(e) => {
                    setSeparate(e.target.checked);
                    approve(false);
                  }}
                />{" "}
                {t("Use different models for individual roles")}
              </label>
              {!separate &&
                profile?.roles.some((r) => r.role !== "default") && (
                  <Notice tone="warning">
                    {t(
                      "Saving now replaces the project's individual role settings with the common model.",
                    )}
                  </Notice>
                )}
              {separate &&
                roles.map(([role, title], i) => {
                  const own = overrides[role];
                  const value = selected[i];
                  return (
                    <details key={role} className="scenario-text">
                      <summary>
                        {t(title)} · {own ? "" : t("Default") + " · "}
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
                        {t("Configure separately")}
                      </label>
                      {own && (
                        <RoleFields
                          title={t(title)}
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
                  title={t("Project roles")}
                  description={t(
                    "Save models, role assignments, JSON mode and connections. Re-enter temporary keys after reopening, or use saved connections from Settings.",
                  )}
                >
                  <Button
                    disabled={blocked}
                    onClick={() =>
                      void action.run(async () => {
                        setProfile(
                          await api.translation.txtSaveRoles(
                            projectId,
                            assignment.map((r) => ({
                              ...r,
                              secret: "",
                            })),
                          ),
                        );
                        setBaseline(current);
                        allowTemporary("");
                      }, t("Role settings saved for this project."))
                    }
                  >
                    {t("Save project roles")}
                  </Button>
                </ActionRow>
              </ActionList>
            </>
          )}
        </section>
        <section hidden={step !== "Cost"}>
          {settings && (
            <TxtPlanning
              plan={plan}
              onEstimate={(value) =>
                saveEstimate(value ? { key: estimateKey, value } : undefined)
              }
              projectId={projectId}
              settings={settings}
              source={source}
              selected={selected}
              vndb={vndb}
              blocked={
                blocked ||
                limitsDirty ||
                dirty ||
                !validPair ||
                paths.pending ||
                !!paths.error ||
                !!paths.value?.source ||
                !!paths.value?.vndb
              }
              started={(next) => {
                approve(false);
                setStep("Translation");
                setJob(next);
              }}
            />
          )}
        </section>
        <section hidden={step !== "Translation"}>
          <ActionList compact>
            <ActionRow
              title={t("Scenario files")}
              description={source || t("Choose a TXT folder.")}
            >
              <Button onClick={() => setStep("Sources")}>{t("Change…")}</Button>
            </ActionRow>
            <ActionRow
              title={t("Output folder")}
              description={destination || t("Choose a separate output folder.")}
            />
            <ActionRow title={t("Estimated cost")} description={price}>
              <Button onClick={() => setStep("Cost")}>{t("Estimate")}</Button>
            </ActionRow>
          </ActionList>
          {!custom && (
            <div>
              <p>
                {t("Local API")} · {local.endpoint}{" "}
                {!separate && " · " + base.model}
              </p>
              {separate &&
                selected.map((v, i) => (
                  <div key={v.role}>
                    {t(roles[i][1])} · {v.model}
                  </div>
                ))}
            </div>
          )}
          {custom && (
            <Notice tone="warning">
              <p>
                {t(
                  "Extracted lines, project glossary, earlier scene summaries, character references and drafts may be sent to these APIs. Rates can change.",
                )}
              </p>
              {selected.map((v, i) => (
                <div key={v.role}>
                  {t(roles[i][1])} · {address(v, settings)} · {v.model}
                </div>
              ))}
              <label>
                <input
                  type="checkbox"
                  disabled={blocked}
                  checked={approved}
                  onChange={(e) => approve(e.target.checked)}
                />{" "}
                {t("Allow this translation using the listed APIs")}
              </label>
            </Notice>
          )}

          {job && !running && job.state !== "idle" && (
            <div className="txt-result">
              <strong>
                {t("Previous run") + " · "}
                {stageLabel(job.stage)}
              </strong>
              {job.state !== "done" && job.progress?.file && (
                <p>{job.progress.file}</p>
              )}
              {job.state === "done" && !job.comparison && (
                <p>
                  {job.progress?.files !== undefined && (
                    <>
                      {t("Files")} {job.progress.files} · {t("Scenes")}{" "}
                      {job.progress.scenes} ·{" "}
                    </>
                  )}
                  {t("Flagged")} · {job.count}
                </p>
              )}
              <p>
                <code>{job.folder}</code>
              </p>
              {job.state === "done" && job.folder && (
                <Button
                  onClick={() =>
                    void window.dazedtl
                      .openFolder("output", job.folder)
                      .catch(report)
                  }
                >
                  {t("Open result folder")}
                </Button>
              )}
            </div>
          )}
          {job?.usage && <Usage key={job.folder} items={job.usage} />}
          {job?.comparison && (
            <Comparison key={job.folder} report={job.comparison} />
          )}
        </section>
        <section hidden={step !== "Review and rebuild"}>
          {!profile?.runs.length && (
            <p>{t("Completed translations will appear here.")}</p>
          )}
          {profile && (
            <ReviewLibrary
              onDirty={setDirty}
              projectId={projectId}
              key={profile.language}
              profile={profile}
              disabled={blocked}
              update={setProfile}
              load={
                load &&
                ((path) => {
                  if (unsaved) {
                    setStep("Models");
                    action.report(
                      new Error(
                        t(
                          "Save your model settings or select session only on the Models step.",
                        ),
                      ),
                    );
                    return;
                  }
                  load(path);
                })
              }
            />
          )}
        </section>
      </PageBody>
      <ActionBar
        feedback={
          <div className="txt-status" role="status">
            {running ? (
              <Progress job={job} />
            ) : dirty ? (
              t("Rebuild or discard your review changes first.")
            ) : step === "Review and rebuild" ? (
              t("Rebuilding uses no API.")
            ) : (
              <>
                {reason || (custom ? t("Selected APIs") : t("Local API"))} ·{" "}
                {price}
              </>
            )}
          </div>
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
            {job.state === "stopping" ? t("Stopping…") : t("Stop")}
          </Button>
        ) : (
          <>
            {index > 0 && (
              <Button onClick={() => setStep(steps[index - 1])}>
                {t("Back")}
              </Button>
            )}
            {step === "Sources" && (
              <Button
                disabled={
                  !source || !destination || !validPair || !!checkReason
                }
                onClick={() => setStep("Translation")}
              >
                {t("Go to launch")}
              </Button>
            )}
            {step === "Translation" ? (
              <>
                {!!profile?.runs.length && (
                  <Button onClick={() => setStep("Review and rebuild")}>
                    {t("Review and rebuild")}
                  </Button>
                )}
                <Button
                  variant="primary"
                  disabled={blocked || !!reason}
                  onClick={start}
                >
                  {t("Start translation")}
                </Button>
              </>
            ) : (
              index < steps.length - 1 && (
                <Button
                  variant="primary"
                  onClick={() => setStep(steps[index + 1])}
                >
                  {t(steps[index + 1])} →
                </Button>
              )
            )}
          </>
        )}
      </ActionBar>
    </>
  );
}
