import { t, locale } from "../../ui/locale";
import { useState } from "react";
import type {
  QwenStatus,
  Settings,
  TxtComparison,
  TxtEstimate,
  TxtRole,
  TxtUsage,
} from "../../api/contracts";
import { api } from "../../api/client";
import { useAction } from "../../state/useAction";
import { ActionList, ActionRow } from "../../ui/ActionList";
import { Notice } from "../../ui/Notice";
import { Button } from "../../ui/Button";
import { destination, local, RoleFields } from "./TxtRoles";

const names: Record<string, string> = {
  analyst: "Glossary",
  translator: "Translation",
  editor: "Editing",
  checker: "Check",
  arbiter: "Arbitration",
};
const money = (n: number | null) =>
  n === null
    ? t("Rate unknown")
    : n === 0
      ? "$0"
      : n < 0.000001
        ? "< $0.000001"
        : "$" + n.toFixed(6);
const number = (n: number) => n.toLocaleString(locale());

export function Usage({
  items,
  plan = false,
}: {
  items: TxtUsage[];
  plan?: boolean;
}) {
  if (!items.length) return null;
  const partial = items.some((i) => i.cost === null && i.requests > 0);
  const total = items.reduce((sum, i) => sum + (i.cost ?? 0), 0);
  const missing = items.reduce((sum, i) => sum + i.estimated, 0);
  return (
    <details className="scenario-text" open={plan}>
      <summary>
        {plan ? t("Preliminary estimate") : t("Run usage")} ·{" "}
        {number(items.reduce((sum, i) => sum + i.incoming + i.outgoing, 0))}{" "}
        {t("tokens ·")}{" "}
        {partial
          ? total
            ? money(total) + " " + t("+ unknown rates")
            : t("Cost unknown")
          : money(total)}
      </summary>
      <div className="txt-scroll">
        <table className="txt-grid">
          <thead>
            <tr>
              <th>{t("Stage and model")}</th>
              <th>{t("Requests")}</th>
              <th>{t("Input")}</th>
              <th>{t("Output")}</th>
              <th>USD</th>
            </tr>
          </thead>
          <tbody>
            {items.map((i) => (
              <tr key={i.role}>
                <td>
                  {t(names[i.role] ?? i.role)}
                  <br />
                  <small>{i.model}</small>
                </td>
                <td>{i.requests}</td>
                <td>{number(i.incoming)}</td>
                <td>{number(i.outgoing)}</td>
                <td title={i.input_rate + " / " + i.output_rate}>
                  {i.requests ? money(i.cost) : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <small>
        {plan
          ? t(
              "Estimate for the whole folder, including possible arbitration. Response length and edit count may vary.",
            )
          : missing
            ? t("Requests estimated without usage data") + " · " + missing + "."
            : t("Token counts reported by the API.")}{" "}
        {t("Based on input and output rates before discounts and surcharges.")}
      </small>
    </details>
  );
}

export function costLabel(items: TxtUsage[]) {
  if (!items.length || items.some((i) => i.cost === null && i.requests > 0))
    return t("Cost unknown");
  return money(items.reduce((sum, i) => sum + (i.cost ?? 0), 0));
}

type Props = {
  onEstimate: (plan?: TxtEstimate) => void;
  plan?: TxtEstimate;
  projectId: string;
  settings: Settings;
  source: string;
  vndb: string;
  selected: TxtRole[];
  blocked: boolean;
  started: (job: QwenStatus) => void;
};
export function TxtPlanning({
  onEstimate,
  plan,
  projectId,
  settings,
  source,
  vndb,
  selected,
  blocked,
  started,
}: Props) {
  const action = useAction();

  const [file, choose] = useState("");
  const [others, change] = useState<TxtRole[]>([
    { ...local, role: "candidate-B", model: "" },
  ]);
  const [consent, agree] = useState("");
  const configs = selected.map((r) => ({ ...r, secret: "" }));
  const key = JSON.stringify([source, settings.revision, vndb, configs]);

  const scene = plan?.scenes.find((s) => s.file === file);
  const models = [
    selected.find((r) => r.role === "translator") ?? local,
    ...others,
  ];
  const stamp = JSON.stringify([
    key,
    scene?.signature,
    models.map((m) => [
      m.connection_id,
      m.endpoint,
      m.model,
      m.json_mode,
      m.input_rate,
      m.output_rate,
    ]),
  ]);
  const disabled = blocked || action.busy;
  const comparisonCosts = models.map((m, i) => {
    const saved =
      i === 0 ? plan?.usage.find((v) => v.role === "translator") : undefined;
    const input = m.input_rate ? Number(m.input_rate) : saved?.input_rate;
    const output = m.output_rate ? Number(m.output_rate) : saved?.output_rate;
    if (!scene || input == null || output == null) return null;
    return (scene.incoming * input + scene.outgoing * output) / 1_000_000;
  });
  return (
    <>
      <ActionList compact>
        <ActionRow
          title={t("Estimate and scene selection")}
          description={t(
            "Calculated locally for the selected folder. Text and keys are not sent to models.",
          )}
        >
          <Button
            disabled={disabled || !source}
            onClick={() =>
              void action.run(async () => {
                agree("");
                onEstimate(undefined);
                const value = await api.translation.txtEstimate({
                  project_id: projectId,
                  source,
                  roles: configs,
                  revision: settings.revision,
                  vndb,
                });
                onEstimate(value);
                choose(value.scenes[0]?.file ?? "");
              })
            }
          >
            {t("Estimate")}
          </Button>
        </ActionRow>
      </ActionList>
      {plan && (
        <>
          <p>
            {t("Scenes")} · {plan.scenes.length} · {t("Lines")} ·{" "}
            {number(plan.scenes.reduce((n, s) => n + s.lines, 0))} ·{" "}
            {t("Skipped files")} · {plan.skipped}
          </p>
          <Usage items={plan.usage} plan />
          {vndb && (
            <details className="scenario-text">
              <summary>
                {t("VNDB matches ·")}{" "}
                {plan.speakers.filter((s) => s.name).length} {t("of")}{" "}
                {plan.speakers.length} {t("speakers")}
              </summary>
              {plan.speakers.map((s) => (
                <p key={s.speaker}>
                  {s.speaker} → {s.name || t("no exact match")} · {s.lines}
                </p>
              ))}
            </details>
          )}
          <details className="scenario-text">
            <summary>{t("Compare translations of one scene")}</summary>
            <p>
              {t(
                "Model A is the translator. Choose one to three more models. All will translate the same file with shared context and glossary, without editing. This leaves the main translation unchanged.",
              )}
            </p>
            <select
              aria-label={t("Scene to compare")}
              className="txt-scene-picker"
              value={file}
              disabled={disabled}
              onChange={(e) => {
                choose(e.target.value);
                agree("");
              }}
            >
              {plan.scenes.map((s) => (
                <option key={s.file} value={s.file}>
                  {s.file} · {s.lines} {t("lines")}
                </option>
              ))}
            </select>
            {scene && (
              <p>
                {t("Per model ·")} {number(scene.incoming)} {t("input and")}{" "}
                {number(scene.outgoing)} {t("output tokens.")}
              </p>
            )}
            {others.map((model, i) => (
              <details key={i} open={i === 0} className="scenario-text">
                <summary>
                  {t("Model")} {"BCD"[i]} · {model.model || t("choose")}
                </summary>
                <RoleFields
                  title={t("Model") + " " + "BCD"[i]}
                  settings={settings}
                  value={model}
                  disabled={disabled}
                  change={(v) => {
                    agree("");
                    change(others.map((old, j) => (j === i ? v : old)));
                  }}
                />
              </details>
            ))}
            <ActionList compact>
              <ActionRow title={t("Comparison models")}>
                {others.length < 3 && (
                  <Button
                    disabled={disabled}
                    onClick={() => {
                      agree("");
                      change([
                        ...others,
                        {
                          ...local,
                          model: "",
                          role: "candidate-" + "BCD"[others.length],
                        },
                      ]);
                    }}
                  >
                    {t("Add")}
                  </Button>
                )}
                {others.length > 1 && (
                  <Button
                    disabled={disabled}
                    onClick={() => {
                      agree("");
                      change(others.slice(0, -1));
                    }}
                  >
                    {t("Remove last")}
                  </Button>
                )}
              </ActionRow>
            </ActionList>
            <Notice tone="warning">
              {models.map((m, i) => (
                <div key={i}>
                  {"ABCD"[i]} · {m.model || t("Model not selected")} ·{" "}
                  {destination(m, settings)} · ~ {money(comparisonCosts[i])}
                </div>
              ))}
              {comparisonCosts.every((v) => v !== null) && (
                <p>
                  {t("Estimated comparison cost ·")}{" "}
                  {money(
                    comparisonCosts.reduce<number>(
                      (sum, n) => sum + (n ?? 0),
                      0,
                    ),
                  )}
                </p>
              )}
              <label>
                <input
                  disabled={disabled}
                  type="checkbox"
                  checked={consent === stamp}
                  onChange={(e) => agree(e.target.checked ? stamp : "")}
                />{" "}
                {t(
                  "Send this scene, glossary and context to these APIs. Charges may apply.",
                )}
              </label>
            </Notice>
            <Button
              disabled={
                disabled ||
                consent !== stamp ||
                !scene ||
                models.some((m) => !m.model.trim() || !destination(m, settings))
              }
              onClick={() =>
                void action.run(async () => {
                  if (!scene) return;
                  const folder = await window.dazedtl.chooseFolder();
                  if (!folder) return;
                  agree("");
                  started(
                    await api.translation.qwenStart({
                      project_id: projectId,
                      source,
                      destination: folder,
                      vndb,
                      scene: scene.file,
                      signature: scene.signature,
                      revision: settings.revision,
                      roles: models.map((m) => ({ ...m, role: "translator" })),
                      confirmed: true,
                    }),
                  );
                })
              }
            >
              {t("Choose folder and compare")}
            </Button>
          </details>
        </>
      )}
      {action.error && <Notice tone="warning">{t(action.error)}</Notice>}
    </>
  );
}

export function Comparison({ report }: { report: TxtComparison }) {
  const [offset, page] = useState(0);
  return (
    <section className="scenario-text">
      <strong>
        {t("Comparison ·")} {report.file}
      </strong>
      {report.models.map((m) => (
        <p key={m.label}>
          {m.label} · {m.model} · {m.seconds} {t("s ·")}{" "}
          {t(m.error) || t("Lines with warnings") + " · " + m.flagged}
        </p>
      ))}
      <div className="txt-scroll">
        <table className="txt-grid txt-samples">
          <thead>
            <tr>
              <th>{t("Original")}</th>
              {report.models.map((m) => (
                <th key={m.label}>
                  {m.label} · {m.model}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {report.rows.slice(offset, offset + 15).map((r, n) => (
              <tr key={offset + n}>
                <td>
                  <strong>{r.speaker}</strong> {r.source}
                </td>
                {r.translations.map((translation, i) => (
                  <td key={i}>
                    {translation || "—"}
                    {r.flags[i] && (
                      <p>
                        <small>
                          {r.flags[i].split(", ").map(t).join(", ")}
                        </small>
                      </p>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ActionList compact>
        <ActionRow
          title={
            offset +
            1 +
            "–" +
            Math.min(offset + 15, report.rows.length) +
            " " +
            t("of") +
            " " +
            report.rows.length
          }
        >
          <Button disabled={!offset} onClick={() => page(offset - 15)}>
            {t("Previous")}
          </Button>
          <Button
            disabled={offset + 15 >= report.rows.length}
            onClick={() => page(offset + 15)}
          >
            {t("Next")}
          </Button>
        </ActionRow>
      </ActionList>
    </section>
  );
}
