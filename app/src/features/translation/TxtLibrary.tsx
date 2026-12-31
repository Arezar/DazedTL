import { useState } from "react";
import type { TxtProfile, TxtPage, TxtRun, TxtTerm } from "../../api/contracts";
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
          }),
        );
        choose(empty);
      },
      drop ? "Term removed" : "Term saved for future translations",
    );
  return (
    <details className="scenario-text">
      <summary>
        Project glossary · {profile.language} → Russian · {profile.terms.length}{" "}
        {profile.terms.length === 1 ? "term" : "terms"} · {profile.scenes}{" "}
        {profile.scenes === 1 ? "summary" : "summaries"}
      </summary>
      <p>
        Saved spellings take priority in new translations. The last three
        summaries from earlier files provide context.{" "}
        {profile.terms.filter((t) => t.alternative).length} alternative
        spellings to review.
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
              Alternatives only
            </label>
          }
        >
          <input
            aria-label="Find a term"
            value={search}
            onChange={(e) => {
              filter(e.target.value);
              more(20);
            }}
          />
        </ActionRow>
        {terms.slice(0, limit).map((t) => (
          <ActionRow
            key={t.source}
            title={t.source + " → " + t.translation}
            description={
              t.alternative ? "Alternative · " + t.alternative : t.note
            }
          >
            <Button disabled={blocked} onClick={() => choose(t)}>
              Edit term
            </Button>
          </ActionRow>
        ))}
        {terms.length > limit && (
          <ActionRow title={terms.length + " matches"}>
            <Button onClick={() => more(limit + 20)}>Show more</Button>
          </ActionRow>
        )}
        <ActionRow title="Original">
          <input
            aria-label="Original term"
            disabled={blocked}
            value={item.source}
            onChange={(e) =>
              choose({
                ...item,
                source: e.target.value,
                alternative: "",
                note: "",
              })
            }
          />
        </ActionRow>
        <ActionRow title="Russian" description={item.note}>
          <input
            aria-label="Russian term"
            disabled={blocked}
            value={item.translation}
            onChange={(e) => choose({ ...item, translation: e.target.value })}
          />
        </ActionRow>
        <ActionRow title="Category">
          <select
            aria-label="Term category"
            disabled={blocked}
            value={item.category}
            onChange={(e) => choose({ ...item, category: e.target.value })}
          >
            <option value="character">Character</option>
            <option value="location">Location</option>
            <option value="term">Term</option>
          </select>
        </ActionRow>
        {item.alternative && (
          <ActionRow title={"Alternative · " + item.alternative}>
            <Button
              disabled={blocked}
              onClick={() => choose({ ...item, translation: item.alternative })}
            >
              Use alternative
            </Button>
          </ActionRow>
        )}
        <ActionRow
          title={existing ? "Update project term" : "New project term"}
        >
          {existing && (
            <Button
              disabled={blocked}
              onClick={() => (removing ? save(true) : remove(true))}
            >
              {removing ? "Confirm removal" : "Remove"}
            </Button>
          )}
          <Button disabled={blocked} onClick={() => choose(empty)}>
            Clear
          </Button>
          <Button
            disabled={
              blocked || !item.source.trim() || !item.translation.trim()
            }
            onClick={() => save(false)}
          >
            Save term
          </Button>
        </ActionRow>
      </ActionList>
      {action.error && <Notice tone="warning">{action.error}</Notice>}
      {action.notice && <p role="status">{action.notice}</p>}
    </details>
  );
}

export function ReviewLibrary(props: Props & { load: (path: string) => void }) {
  const [id, select] = useState("");
  const [dirty, setDirty] = useState(false);
  const runs = props.profile.runs;
  const run = runs.find((r) => r.id === id) ?? runs[0];
  if (!run) return null;
  return (
    <section className="scenario-text">
      <ActionList compact>
        <ActionRow
          title="Completed translations"
          description="Choose a completed run to review. Changes stay in this view until you rebuild."
        >
          <select
            aria-label="Completed translations"
            disabled={dirty || props.disabled}
            value={run.id}
            onChange={(e) => select(e.target.value)}
          >
            {runs.map((r, i) => (
              <option key={r.id} value={r.id}>
                #{runs.length - i} · {r.root.split(/[\\/]/).pop()} · {r.count}{" "}
                flagged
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
  load: (path: string) => void;
  dirty: (changed: boolean) => void;
}) {
  const action = useAction();
  const [page, setPage] = useState<TxtPage>();
  const [offset, setOffset] = useState(0);
  const [flagged, only] = useState(run.count > 0);
  const [query, search] = useState("");
  const [changes, setChanges] = useState<Record<string, string>>({});
  const count = Object.keys(changes).length;
  const blocked = disabled || action.busy;
  const edit = (next: Record<string, string>) => {
    setChanges(next);
    dirty(Object.keys(next).length > 0);
    action.clear();
  };
  const browse = (start: number) =>
    void action.run(async () => {
      const result = await api.translation.txtPage({
        project_id: projectId,
        run_id: run.id,
        query,
        flagged,
        offset: start,
      });
      if (result.revision !== run.revision)
        throw new Error("Refresh the project before editing a newer revision.");
      setPage(result);
      setOffset(start);
    });
  return (
    <>
      <p>
        Revision {run.revision} · {run.count} flagged ·{" "}
        <code>{run.folder}</code>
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
              Flagged lines only
            </label>
          }
        >
          <input
            aria-label="Search translated lines"
            placeholder="Text, speaker or file"
            disabled={blocked}
            value={query}
            onChange={(e) => {
              search(e.target.value);
              setPage(undefined);
            }}
          />
          <Button disabled={blocked} onClick={() => browse(0)}>
            Review lines
          </Button>
        </ActionRow>
      </ActionList>
      {page && (
        <>
          <p>
            {page.count} matches · {offset + Number(page.count > 0)}–
            {offset + page.rows.length}
          </p>
          {page.rows.map((row) => {
            const pending = row.id in changes;
            return (
              <section className="scenario-text" key={row.id}>
                <strong>
                  {row.file} · {row.speaker || "Narration"}
                </strong>
                <p>
                  <code>{row.id}</code>
                </p>
                {row.reason && <Notice tone="warning">{row.reason}</Notice>}
                {row.previous && <small>Before · {row.previous}</small>}
                <p>Original · {row.source}</p>
                <p>Draft · {row.draft}</p>
                <p>Current · {row.final}</p>
                <textarea
                  className="txt-review-translation"
                  aria-label={"Translation " + row.id}
                  rows={3}
                  cols={46}
                  disabled={blocked}
                  value={changes[row.id] ?? row.final}
                  onChange={(e) =>
                    edit({ ...changes, [row.id]: e.target.value })
                  }
                />
                {row.following && (
                  <p>
                    <small>After · {row.following}</small>
                  </p>
                )}
                <ActionList compact>
                  <ActionRow
                    title={
                      pending ? "Reviewed · pending rebuild" : "Review decision"
                    }
                  >
                    <Button
                      disabled={blocked}
                      onClick={() => edit({ ...changes, [row.id]: row.draft })}
                    >
                      Use draft
                    </Button>
                    <Button
                      disabled={blocked}
                      onClick={() => edit({ ...changes, [row.id]: row.final })}
                    >
                      Keep current
                    </Button>
                    <Button
                      disabled={blocked || !pending}
                      onClick={() => {
                        const next = { ...changes };
                        delete next[row.id];
                        edit(next);
                      }}
                    >
                      Undo
                    </Button>
                  </ActionRow>
                </ActionList>
              </section>
            );
          })}
          {page.count > page.size && (
            <ActionList compact>
              <ActionRow title="Pages">
                <Button
                  disabled={blocked || offset === 0}
                  onClick={() => browse(offset - page.size)}
                >
                  Previous
                </Button>
                <Button
                  disabled={blocked || offset + page.size >= page.count}
                  onClick={() => browse(offset + page.size)}
                >
                  Next
                </Button>
              </ActionRow>
            </ActionList>
          )}
        </>
      )}
      <ActionList compact>
        <ActionRow
          title={count + " pending decisions"}
          description="Rebuild checks the originals and writes a new copy without calling any API."
        >
          <Button
            disabled={blocked || !!count}
            onClick={() => load(run.folder + "/final.json")}
          >
            Load final translation
          </Button>
          <Button
            variant="primary"
            disabled={
              blocked || !count || Object.values(changes).some((v) => !v.trim())
            }
            onClick={() =>
              void action.run(async () => {
                const next = await api.translation.txtRebuild({
                  project_id: projectId,
                  run_id: run.id,
                  revision: run.revision,
                  changes,
                });
                update(next);
                edit({});
                setPage(undefined);
                search("");
                only(false);
              }, "New copy saved in the revision folder.")
            }
          >
            Rebuild copy
          </Button>
        </ActionRow>
      </ActionList>
      {action.error && <Notice tone="warning">{action.error}</Notice>}
      {action.notice && <p role="status">{action.notice}</p>}
    </>
  );
}
