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
  analyst: "Глоссарий",
  translator: "Перевод",
  editor: "Редактура",
  checker: "Проверка",
  arbiter: "Арбитраж",
};
const money = (n: number | null) =>
  n === null
    ? "Тариф неизвестен"
    : n === 0
      ? "$0"
      : n < 0.000001
        ? "< $0.000001"
        : "$" + n.toFixed(6);
const number = (n: number) => n.toLocaleString("ru-RU");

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
        {plan ? "Предварительная оценка" : "Расход за запуск"} ·{" "}
        {number(items.reduce((sum, i) => sum + i.incoming + i.outgoing, 0))}{" "}
        токенов ·{" "}
        {partial
          ? total
            ? money(total) + " + неизвестные тарифы"
            : "Стоимость неизвестна"
          : money(total)}
      </summary>
      <div className="txt-scroll">
        <table className="txt-grid">
          <thead>
            <tr>
              <th>Этап и модель</th>
              <th>Запросы</th>
              <th>Вход</th>
              <th>Выход</th>
              <th>USD</th>
            </tr>
          </thead>
          <tbody>
            {items.map((i) => (
              <tr key={i.role}>
                <td>
                  {names[i.role] ?? i.role}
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
          ? "Ориентир для всей папки, включая возможный арбитраж. Длина ответа и число правок могут отличаться."
          : missing
            ? "Без usage оценено запросов: " + missing + "."
            : "Токены по данным API."}{" "}
        Расчёт по тарифам входа и выхода без скидок и доплат.
      </small>
    </details>
  );
}

type Props = {
  projectId: string;
  settings: Settings;
  source: string;
  vndb: string;
  selected: TxtRole[];
  blocked: boolean;
  started: (job: QwenStatus) => void;
};
export function TxtPlanning({
  projectId,
  settings,
  source,
  vndb,
  selected,
  blocked,
  started,
}: Props) {
  const action = useAction();
  const [estimate, save] = useState<{ key: string; value: TxtEstimate }>();
  const [file, choose] = useState("");
  const [others, change] = useState<TxtRole[]>([
    { ...local, role: "candidate-B", model: "" },
  ]);
  const [consent, agree] = useState("");
  const configs = selected.map((r) => ({ ...r, secret: "" }));
  const key = JSON.stringify([source, settings.revision, vndb, configs]);
  const plan = estimate?.key === key ? estimate.value : undefined;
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
          title="Смета и выбор сцены"
          description="Локальный расчёт по выбранной папке. Текст и ключи не отправляются моделям."
        >
          <Button
            disabled={disabled || !source}
            onClick={() =>
              void action.run(async () => {
                agree("");
                save(undefined);
                const value = await api.translation.txtEstimate({
                  project_id: projectId,
                  source,
                  roles: configs,
                  revision: settings.revision,
                  vndb,
                });
                save({ key, value });
                choose(value.scenes[0]?.file ?? "");
              })
            }
          >
            Рассчитать
          </Button>
        </ActionRow>
      </ActionList>
      {plan && (
        <>
          <p>
            Сцен: {plan.scenes.length} · строк:{" "}
            {number(plan.scenes.reduce((n, s) => n + s.lines, 0))} · пропущено
            файлов: {plan.skipped}
          </p>
          <Usage items={plan.usage} plan />
          {vndb && (
            <details className="scenario-text">
              <summary>
                Совпадения VNDB · {plan.speakers.filter((s) => s.name).length}{" "}
                из {plan.speakers.length} говорящих
              </summary>
              {plan.speakers.map((s) => (
                <p key={s.speaker}>
                  {s.speaker} → {s.name || "нет точного совпадения"} · {s.lines}
                </p>
              ))}
            </details>
          )}
          <details className="scenario-text">
            <summary>Сравнить перевод одной сцены</summary>
            <p>
              Модель A берётся из роли переводчика. Выбери ещё от одной до трёх
              моделей. Каждая переведёт один и тот же файл с общим словарём и
              контекстом, без редактуры. Основной перевод не изменится.
            </p>
            <select
              aria-label="Сцена для сравнения"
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
                  {s.file} · {s.lines} строк
                </option>
              ))}
            </select>
            {scene && (
              <p>
                Ориентир на модель · {number(scene.incoming)} входных и{" "}
                {number(scene.outgoing)} выходных токенов.
              </p>
            )}
            {others.map((model, i) => (
              <details key={i} open={i === 0} className="scenario-text">
                <summary>
                  Модель {"BCD"[i]} · {model.model || "выбрать"}
                </summary>
                <RoleFields
                  title={"Модель " + "BCD"[i]}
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
              <ActionRow title="Модели сравнения">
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
                    Добавить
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
                    Убрать последнюю
                  </Button>
                )}
              </ActionRow>
            </ActionList>
            <Notice tone="warning">
              {models.map((m, i) => (
                <div key={i}>
                  {"ABCD"[i]} · {m.model || "Модель не выбрана"} ·{" "}
                  {destination(m, settings)} · ~ {money(comparisonCosts[i])}
                </div>
              ))}
              {comparisonCosts.every((v) => v !== null) && (
                <p>
                  Ориентировочная стоимость сравнения ·{" "}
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
                Отправить сцену, словарь и контекст этим API. Возможны расходы.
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
              Выбрать папку и сравнить
            </Button>
          </details>
        </>
      )}
      {action.error && <Notice tone="warning">{action.error}</Notice>}
    </>
  );
}

export function Comparison({ report }: { report: TxtComparison }) {
  const [offset, page] = useState(0);
  return (
    <section className="scenario-text">
      <strong>Сравнение · {report.file}</strong>
      {report.models.map((m) => (
        <p key={m.label}>
          {m.label} · {m.model} · {m.seconds} с ·{" "}
          {m.error || "строк с предупреждениями: " + m.flagged}
        </p>
      ))}
      <div className="txt-scroll">
        <table className="txt-grid txt-samples">
          <thead>
            <tr>
              <th>Оригинал</th>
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
                {r.translations.map((t, i) => (
                  <td key={i}>
                    {t || "—"}
                    {r.flags[i] && (
                      <p>
                        <small>{r.flags[i]}</small>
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
            " из " +
            report.rows.length
          }
        >
          <Button disabled={!offset} onClick={() => page(offset - 15)}>
            Назад
          </Button>
          <Button
            disabled={offset + 15 >= report.rows.length}
            onClick={() => page(offset + 15)}
          >
            Далее
          </Button>
        </ActionRow>
      </ActionList>
    </section>
  );
}
