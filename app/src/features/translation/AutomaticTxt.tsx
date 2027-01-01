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
  const [profile, setProfile] = useState<TxtProfile>();
  const [base, setBase] = useState(local);
  const [overrides, setOverrides] = useState<Record<string, TxtRole>>({});
  const [approved, approve] = useState(false);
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
    source,
    languages.source,
    languages.target,
    settings?.revision,
    vndb,
    selected.map(({ secret: _secret, ...r }) => r),
  ]);
  const plan = estimate?.key === estimateKey ? estimate.value : undefined;
  const reason = dirty
    ? t("Rebuild or discard your review changes first.")
    : !validPair
      ? t("Select Japanese or English and set the target to Russian.")
      : !source
        ? t("Choose a TXT folder.")
        : !destination
          ? t("Choose a separate output folder.")
          : source === destination
            ? t("Choose an output folder outside the source.")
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
        {action.error && <Notice tone="warning">{t(action.error)}</Notice>}
        {action.notice && <p role="status">{t(action.notice)}</p>}
        <section hidden={step !== "Sources"}>
          <p>
            {t(
              "Choose folders for the original TXT files and the translated copies. Originals stay unchanged.",
            )}
          </p>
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
                            [
                              base,
                              ...(separate ? Object.values(overrides) : []),
                            ].map((r) => ({
                              ...r,
                              secret: "",
                            })),
                          ),
                        );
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
              blocked={blocked || dirty || !validPair}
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

          {job && job.state !== "idle" && (
            <div className="txt-result">
              <strong>
                {!running && t("Previous run") + " · "}
                {stageLabel(job.stage)}
              </strong>
              {job.state === "done" && !job.comparison && (
                <p>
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
              load={load}
            />
          )}
        </section>
      </PageBody>
      <ActionBar
        feedback={
          <div className="txt-status" role="status">
            {running ? (
              <>
                {stageLabel(job.stage)} · {t("Requests")} {job.requests} ·{" "}
                {job.usage?.length ? costLabel(job.usage) + " · " : ""}
                {t("Stops between requests")}
              </>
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
                disabled={!source || !destination || !validPair}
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
