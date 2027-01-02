import { registerLeaveGuard } from "../../state/leaveGuards";
import {
  useShortcut,
  taskKey,
  saveKey,
  shortcutLabel,
} from "../../state/useShortcut";
import { t } from "../../ui/locale";
import { useState, useRef, useEffect } from "react";
import type {
  TxtPreview,
  TxtProfile,
  TxtPage,
  TxtRun,
  TxtTerm,
} from "../../api/contracts";
import { api } from "../../api/client";
import { useAction } from "../../state/useAction";
import { ActionList, ActionRow } from "../../ui/ActionList";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";

type Props = {
  projectId: string;
  profile: TxtProfile;
  disabled: boolean;
  update: (next: TxtProfile) => void;
};
const empty = {
  card: {
    gender: "unknown",
    role: "",
    address: "",
    relationships: "",
    note: "",
  },
  source: "",
  translation: "",
  category: "character",
  note: "",
  alternative: "",
};

export function ProjectGlossary({
  projectId,
  profile,
  disabled,
  update,
}: Props) {
  const action = useAction();
  const [item, select] = useState<TxtTerm>(empty);
  const [search, filter] = useState("");
  const [conflicts, onlyConflicts] = useState(false);
  const [limit, more] = useState(20);
  const [removing, remove] = useState(false);
  const blocked = disabled || action.busy;
  const terms = profile.terms.filter(
    (t) =>
      (!conflicts || !!t.alternative) &&
      [t.source, t.translation, t.alternative].some((v) =>
        v.toLowerCase().includes(search.trim().toLowerCase()),
      ),
  );
  const existing = profile.terms.some((t) => t.source === item.source.trim());
  const choose = (t: TxtTerm) => {
    select(t);
    remove(false);
    action.clear();
  };
  const save = (drop: boolean) =>
    void action.run(
      async () => {
        update(
          await api.translation.txtTerm({
            project_id: projectId,
            source: item.source,
            translation: item.translation,
            category: item.category,
            remove: drop,
            card: item.card,
          }),
        );
        choose(empty);
      },
      drop ? t("Term removed") : t("Term saved for future translations"),
    );
  return (
    <details open className="scenario-text">
      <summary>
        {t("Project glossary")} · {t(profile.language)} → {t("Russian")} ·{" "}
        {t("Terms")} {profile.terms.length} · {t("Summaries")} {profile.scenes}
      </summary>
      <p>
        {t(
          "Saved spellings take priority. The last three scene summaries provide context.",
        )}{" "}
        {t("Alternatives to review")} ·{" "}
        {profile.terms.filter((term) => term.alternative).length}
      </p>
      <ActionList compact>
        <ActionRow
          label={
            <label>
              <input
                type="checkbox"
                checked={conflicts}
                onChange={(e) => {
                  onlyConflicts(e.target.checked);
                  more(20);
                }}
              />{" "}
              {t("Alternatives only")}
            </label>
          }
        >
          <input
            aria-label={t("Find a term")}
            value={search}
            onChange={(e) => {
              filter(e.target.value);
              more(20);
            }}
          />
        </ActionRow>
        {terms.slice(0, limit).map((term) => (
          <ActionRow
            key={term.source}
            title={term.source + " → " + term.translation}
            description={
              term.alternative
                ? t("Alternative") + " · " + term.alternative
                : term.note
            }
          >
            <Button disabled={blocked} onClick={() => choose(term)}>
              {t("Edit term")}
            </Button>
          </ActionRow>
        ))}
        {terms.length > limit && (
          <ActionRow title={t("Matches") + " · " + terms.length}>
            <Button onClick={() => more(limit + 20)}>{t("Show more")}</Button>
          </ActionRow>
        )}
        <ActionRow title={t("Original")}>
          <input
            aria-label={t("Original term")}
            disabled={blocked}
            value={item.source}
            onChange={(e) =>
              choose({
                ...item,
                source: e.target.value,
                card: empty.card,
                alternative: "",
                note: "",
              })
            }
          />
        </ActionRow>
        <ActionRow title={t("Russian")} description={item.note}>
          <input
            aria-label={t("Russian term")}
            disabled={blocked}
            value={item.translation}
            onChange={(e) => choose({ ...item, translation: e.target.value })}
          />
        </ActionRow>
        <ActionRow title={t("Category")}>
          <select
            aria-label={t("Term category")}
            disabled={blocked}
            value={item.category}
            onChange={(e) => choose({ ...item, category: e.target.value })}
          >
            <option value="character">{t("Character")}</option>
            <option value="location">{t("Location")}</option>
            <option value="term">{t("Term")}</option>
          </select>
        </ActionRow>
        {item.category === "character" && (
          <ActionRow title={t("Character gender")}>
            <select
              disabled={blocked}
              aria-label={t("Character gender")}
              value={item.card.gender}
              onChange={(e) =>
                choose({
                  ...item,
                  card: { ...item.card, gender: e.target.value },
                })
              }
            >
              <option value="unknown">{t("Unknown")}</option>
              <option value="male">{t("Male")}</option>
              <option value="female">{t("Female")}</option>
            </select>
          </ActionRow>
        )}
        {(
          [
            ["role", "Role and titles"],
            ["address", "Forms of address"],
            ["relationships", "Relationships"],
            ["note", "Glossary note"],
          ] as const
        ).map(
          ([k, label]) =>
            (item.category === "character" || k === "note") && (
              <ActionRow key={k} title={t(label)}>
                <input
                  maxLength={400}
                  aria-label={t(label)}
                  disabled={blocked}
                  value={item.card[k]}
                  onChange={(e) =>
                    choose({
                      ...item,
                      card: { ...item.card, [k]: e.target.value },
                    })
                  }
                />
              </ActionRow>
            ),
        )}
        {item.alternative && (
          <ActionRow title={t("Alternative") + " · " + item.alternative}>
            <Button
              disabled={blocked}
              onClick={() => choose({ ...item, translation: item.alternative })}
            >
              {t("Use alternative")}
            </Button>
          </ActionRow>
        )}
        <ActionRow
          title={existing ? t("Update project term") : t("New project term")}
        >
          {existing && (
            <Button
              disabled={blocked}
              onClick={() => (removing ? save(true) : remove(true))}
            >
              {removing ? t("Confirm removal") : t("Remove")}
            </Button>
          )}
          <Button disabled={blocked} onClick={() => choose(empty)}>
            {t("Clear")}
          </Button>
          <Button
            disabled={
              blocked || !item.source.trim() || !item.translation.trim()
            }
            onClick={() => save(false)}
          >
            {t("Save term")}
          </Button>
        </ActionRow>
      </ActionList>
      {action.error && <Notice tone="warning">{t(action.error)}</Notice>}
      {action.notice && <p role="status">{t(action.notice)}</p>}
    </details>
  );
}

export function ReviewLibrary(
  props: Props & {
    onDirty: (value: boolean) => void;
    load?: (path: string) => void;
  },
) {
  const [id, select] = useState("");
  const [dirty, setDirty] = useState(false);
  const runs = props.profile.runs;
  const run = runs.find((r) => r.id === id) ?? runs[0];
  if (!run) return null;
  return (
    <section className="scenario-text">
      <ActionList compact>
        <ActionRow
          title={t("Completed translations")}
          description={t(
            "Choose a completed run to review. Changes stay in this view until you rebuild.",
          )}
        >
          <select
            aria-label={t("Completed translations")}
            disabled={dirty || props.disabled}
            value={run.id}
            onChange={(e) => select(e.target.value)}
          >
            {runs.map((r, i) => (
              <option key={r.id} value={r.id}>
                #{runs.length - i} · {r.root.split(/[\\/]/).pop()} · {r.count}{" "}
                {t("flagged")}
              </option>
            ))}
          </select>
        </ActionRow>
      </ActionList>
      <LineEditor
        key={run.id}
        {...props}
        run={run}
        dirty={(value) => {
          select(run.id);
          setDirty(value);
          props.onDirty(value);
        }}
      />
    </section>
  );
}

function LineEditor({
  projectId,
  run,
  disabled,
  update,
  load,
  dirty,
}: Props & {
  run: TxtRun;
  load?: (path: string) => void;
  dirty: (changed: boolean) => void;
}) {
  const action = useAction();
  const [page, setPage] = useState<TxtPage>();
  const [offset, setOffset] = useState(0);
  const [flagged, only] = useState(run.count > 0);
  const [query, search] = useState("");
  const [changes, setChanges] = useState<Record<string, string>>({});
  const count = Object.keys(changes).length;
  const root = useRef<HTMLDivElement>(null);
  const [discard, confirmDiscard] = useState(false);
  const focusAfterLoad = useRef<"first" | "last" | null>(null);
  useEffect(() => {
    if (count)
      return registerLeaveGuard(async () => {
        throw new Error(t("Rebuild or discard your review changes first."));
      });
  }, [count]);
  useEffect(() => {
    if (!page || !focusAfterLoad.current) return;
    const rows = root.current?.querySelectorAll("textarea");
    if (rows?.length)
      rows[focusAfterLoad.current === "first" ? 0 : rows.length - 1].focus();
    focusAfterLoad.current = null;
  }, [page]);
  const blocked = disabled || action.busy;
  const edit = (next: Record<string, string>) => {
    confirmDiscard(false);
    setChanges(next);
    dirty(Object.keys(next).length > 0);
    action.clear();
  };
  const browse = (start: number, focus: "first" | "last" | null = null) =>
    void action.run(async () => {
      const result = await api.translation.txtPage({
        project_id: projectId,
        run_id: run.id,
        query,
        flagged,
        offset: start,
      });
      if (result.revision !== run.revision)
        throw new Error(
          t("Refresh the project before editing a newer revision."),
        );
      focusAfterLoad.current = focus;
      setPage(result);
      setOffset(start);
    });
  const move = (direction: 1 | -1) => {
    if (!page || blocked) return;
    const rows = Array.from(root.current?.querySelectorAll("textarea") ?? []);
    const current = rows.findIndex((row) => row === document.activeElement);
    const index =
      current === -1
        ? direction === 1
          ? 0
          : rows.length - 1
        : current + direction;
    if (rows[index]) rows[index].focus();
    else if (direction === 1 && offset + page.size < page.count)
      browse(offset + page.size, "first");
    else if (direction === -1 && offset > 0) browse(offset - page.size, "last");
  };
  const cannotRebuild =
    blocked || !count || Object.values(changes).some((v) => !v.trim());
  const [version, setVersion] = useState("edited");
  const rebuild = (stage = "current") =>
    void action.run(async () => {
      const next = await api.translation.txtRebuild({
        project_id: projectId,
        run_id: run.id,
        revision: run.revision,
        changes,
        version: stage,
      });
      update(next);
      edit({});
      setPage(undefined);
      search("");
      only(false);
    }, t("New copy saved in the revision folder."));
  useShortcut(taskKey("back"), page ? () => move(-1) : null, root, {
    inFields: true,
  });
  useShortcut(taskKey("next"), page ? () => move(1) : null, root, {
    inFields: true,
  });
  useShortcut(saveKey, cannotRebuild ? null : () => rebuild(), root, {
    inFields: true,
  });
  return (
    <div ref={root}>
      <p>
        {t("Revision")} {run.revision} · {t("Flagged")} {run.count} ·{" "}
        <code>{run.folder}</code>
      </p>
      {!load && !count && (
        <PlanPreview
          key={run.id + ":" + run.revision}
          run={run}
          projectId={projectId}
          disabled={blocked}
        />
      )}
      {!!run.versions.length && (
        <ActionList compact>
          <ActionRow
            title={t("Rebuild a saved version")}
            description={t(
              "Creates a separate copy of all files. The existing folder stays unchanged.",
            )}
          >
            <select
              aria-label={t("Saved version")}
              disabled={blocked || !!count}
              value={version}
              onChange={(e) => setVersion(e.target.value)}
            >
              {run.versions.map((v) => (
                <option key={v} value={v}>
                  {v === "draft"
                    ? t("Draft")
                    : v === "edited"
                      ? t("After editing")
                      : t("Original automatic result")}
                </option>
              ))}
            </select>
            <Button
              disabled={blocked || !!count || !run.versions.includes(version)}
              onClick={() => rebuild(version)}
            >
              {t("Build this version")}
            </Button>
          </ActionRow>
        </ActionList>
      )}
      <p className="muted">
        {shortcutLabel.back} / {shortcutLabel.next} · {t("Move between lines")}{" "}
        · {shortcutLabel.save} · {t("Rebuild copy")}
      </p>
      <ActionList compact>
        <ActionRow
          label={
            <label>
              <input
                type="checkbox"
                disabled={blocked}
                checked={flagged}
                onChange={(e) => {
                  only(e.target.checked);
                  setPage(undefined);
                }}
              />{" "}
              {t("Flagged lines only")}
            </label>
          }
        >
          <input
            aria-label={t("Search translated lines")}
            placeholder={t("Text, speaker or file")}
            disabled={blocked}
            value={query}
            onChange={(e) => {
              search(e.target.value);
              setPage(undefined);
            }}
          />
          <Button disabled={blocked} onClick={() => browse(0)}>
            {t("Review lines")}
          </Button>
        </ActionRow>
      </ActionList>
      {page && (
        <>
          <p>
            {t("Matches")} · {page.count} · {offset + Number(page.count > 0)}–
            {offset + page.rows.length}
          </p>
          {page.rows.map((row) => {
            const pending = row.id in changes;
            return (
              <section className="scenario-text" key={row.id}>
                <strong>
                  {row.file} · {row.speaker || t("Narration")}
                </strong>
                <p>
                  <code>{row.id}</code>
                </p>
                {row.reason && (
                  <Notice tone="warning">
                    {row.reason.split(", ").map(t).join(", ")}
                  </Notice>
                )}
                {row.previous && (
                  <small>
                    {t("Before ·")} {row.previous}
                  </small>
                )}
                <div className="txt-review-grid">
                  <div>
                    <strong>{t("Original")}</strong>
                    <p>{row.source}</p>
                    <strong>{t("Draft")}</strong>
                    <p>{row.draft}</p>
                    {row.edited !== row.draft && row.edited !== row.final && (
                      <>
                        <strong>{t("After editing")}</strong>
                        <p>{row.edited}</p>
                      </>
                    )}
                  </div>
                  <div>
                    <strong>{t("Current translation")}</strong>
                    <p>{row.final}</p>
                    <textarea
                      className="txt-review-translation"
                      aria-label={t("Translation") + " " + row.id}
                      rows={3}
                      cols={46}
                      disabled={blocked}
                      value={changes[row.id] ?? row.final}
                      onChange={(e) =>
                        edit({ ...changes, [row.id]: e.target.value })
                      }
                    />
                  </div>
                </div>
                {row.following && (
                  <p>
                    <small>
                      {t("After ·")} {row.following}
                    </small>
                  </p>
                )}
                <ActionList compact>
                  <ActionRow
                    title={
                      pending
                        ? t("Reviewed · pending rebuild")
                        : t("Review decision")
                    }
                  >
                    <Button
                      disabled={blocked}
                      onClick={() => edit({ ...changes, [row.id]: row.draft })}
                    >
                      {t("Use draft")}
                    </Button>
                    {row.suggestion && row.suggestion !== row.final && (
                      <Button
                        disabled={blocked}
                        onClick={() =>
                          edit({ ...changes, [row.id]: row.suggestion })
                        }
                      >
                        {t("Use semantic suggestion")}
                      </Button>
                    )}
                    <Button
                      disabled={blocked}
                      onClick={() => edit({ ...changes, [row.id]: row.final })}
                    >
                      {t("Keep current")}
                    </Button>
                    <Button
                      disabled={blocked || !pending}
                      onClick={() => {
                        const next = { ...changes };
                        delete next[row.id];
                        edit(next);
                      }}
                    >
                      {t("Undo")}
                    </Button>
                  </ActionRow>
                </ActionList>
              </section>
            );
          })}
          {page.count > page.size && (
            <ActionList compact>
              <ActionRow title={t("Pages")}>
                <Button
                  disabled={blocked || offset === 0}
                  onClick={() => browse(offset - page.size)}
                >
                  {t("Previous")}
                </Button>
                <Button
                  disabled={blocked || offset + page.size >= page.count}
                  onClick={() => browse(offset + page.size)}
                >
                  {t("Next")}
                </Button>
              </ActionRow>
            </ActionList>
          )}
        </>
      )}
      <div className="txt-rebuild">
        <ActionList compact>
          <ActionRow
            title={t("Pending decisions") + " · " + count}
            description={t(
              "Rebuild checks the originals and writes a new copy without calling any API.",
            )}
          >
            <Button
              disabled={blocked}
              onClick={() =>
                void window.dazedtl
                  .openFolder("output", run.folder)
                  .catch(action.report)
              }
            >
              {t("Open result folder")}
            </Button>
            {count > 0 && (
              <Button
                disabled={blocked}
                onClick={() => (discard ? edit({}) : confirmDiscard(true))}
              >
                {discard ? t("Confirm discard") : t("Discard changes")}
              </Button>
            )}
            <Button
              disabled={blocked || !!count}
              onClick={() => {
                if (load) return load(run.folder + "/final.json");
                void action.run(async () => {
                  const { prompt } = await api.translation.txtHandoff({
                    project_id: projectId,
                    run_id: run.id,
                    revision: run.revision,
                  });
                  await window.dazedtl.copyText(prompt);
                }, t("Task copied. Paste it into the assistant chat."));
              }}
            >
              {load
                ? t("Load final translation")
                : t("Copy result task for assistant")}
            </Button>
            <Button
              variant="primary"
              disabled={cannotRebuild}
              onClick={() => rebuild()}
            >
              {t("Rebuild copy")}
            </Button>
          </ActionRow>
        </ActionList>
        {action.error && <Notice tone="warning">{t(action.error)}</Notice>}
        {action.notice && <p role="status">{t(action.notice)}</p>}
      </div>
    </div>
  );
}

function PlanPreview({
  projectId,
  run,
  disabled,
}: {
  projectId: string;
  run: TxtRun;
  disabled: boolean;
}) {
  const action = useAction();
  const [view, setView] = useState<TxtPreview>();
  const blocked = disabled || action.busy;
  const compare = (offset = 0) =>
    void action.run(async () => {
      setView(undefined);
      const next = await api.translation.txtPreview({
        project_id: projectId,
        run_id: run.id,
        revision: run.revision,
        offset,
      });
      if (offset && next.plan_sha256 !== view?.plan_sha256)
        throw new Error(t("Plan changed. Compare again."));
      setView(next);
    });
  const labels: Record<string, string> = {
    exact: t("Exact match"),
    changed: t("Source differs"),
    language: t("Languages differ"),
    speaker: t("Speaker differs"),
    accepted: t("Request already accepted"),
    ambiguous: t("Duplicate ID in plan"),
    missing: t("ID missing from plan"),
  };
  return (
    <details className="scenario-text">
      <summary>{t("Assistant plan preview")}</summary>
      <p>
        {t(
          "Compare saved TXT with the latest assistant plan. No import or model calls.",
        )}
      </p>
      <Button disabled={blocked} onClick={() => compare()}>
        {t("Compare with latest plan")}
      </Button>
      {action.error && <Notice tone="warning">{t(action.error)}</Notice>}
      {view &&
        (!view.plan_id ? (
          <p role="status">{t("No assistant translation plan found.")}</p>
        ) : (
          <>
            <p role="status">
              {Object.entries(view.counts)
                .map(([k, n]) => labels[k] + " · " + n)
                .join(" | ")}
            </p>
            <details>
              <summary>{view.plan_id}</summary>
              <code>SHA-256 · {view.plan_sha256}</code>
            </details>
            {view.rows.map((row) => (
              <details key={row.id}>
                <summary>
                  {labels[row.status]} · {row.id} · {row.source}
                </summary>
                <p>{row.translation}</p>
                {row.request_id && (
                  <>
                    {row.planned !== row.source && (
                      <p>
                        {t("Source in plan")} · {row.planned}
                      </p>
                    )}
                    <code>
                      {row.request_id} · {row.fingerprint}
                    </code>
                  </>
                )}
              </details>
            ))}
            <p>
              {view.offset + Number(view.total > 0)}–
              {view.offset + view.rows.length} / {view.total}
            </p>
            <Button
              disabled={blocked || !view.offset}
              onClick={() => compare(Math.max(0, view.offset - view.size))}
            >
              {t("Previous")}
            </Button>
            <Button
              disabled={blocked || view.offset + view.rows.length >= view.total}
              onClick={() => compare(view.offset + view.rows.length)}
            >
              {t("Next")}
            </Button>
          </>
        ))}
    </details>
  );
}
