import { t } from "../../ui/locale";
import { useState } from "react";
import type { Settings, TxtRole } from "../../api/contracts";
import { api } from "../../api/client";
import { useAction } from "../../state/useAction";
import { ActionList, ActionRow } from "../../ui/ActionList";
import { Button } from "../../ui/Button";
import { Notice } from "../../ui/Notice";

export const roles = [
  ["analyst", "Glossary and context"],
  ["translator", "Translation"],
  ["editor", "Editing"],
  ["checker", "Meaning check"],
  ["arbiter", "Comparing alternatives"],
] as const;

export const local: TxtRole = {
  role: "default",
  connection_id: "",
  endpoint: "http://127.0.0.1:47831/v1",
  secret: "",
  model: "qwen4-35b-a3b-ud-iq4_xs",
  json_mode: true,
  input_rate: "",
  output_rate: "",
};

export function destination(value: TxtRole, settings?: Settings) {
  if (!value.connection_id) return value.endpoint;
  const c = settings?.connections.find((x) => x.id === value.connection_id);
  return (
    c?.endpoint ||
    settings?.providers.find((x) => x.id === c?.provider)?.defaultEndpoint ||
    ""
  );
}

export function RoleFields({
  title,
  value,
  settings,
  disabled,
  change,
}: {
  title: string;
  value: TxtRole;
  settings: Settings;
  disabled: boolean;
  change: (v: TxtRole) => void;
}) {
  const action = useAction();
  const [passed, setPassed] = useState<{
    message: string;
    revision: Settings["revision"];
  }>();
  const blocked = disabled || action.busy;
  const saved = settings.connections.filter(
    (c) =>
      c.protocol === "openai" && !c.needsSetup && (c.has_secret || c.keyless),
  );
  const selected = saved.find((c) => c.id === value.connection_id);
  const update = (patch: Partial<TxtRole>) => {
    setPassed(undefined);
    action.clear();
    change({ ...value, ...patch });
  };
  return (
    <>
      <ActionList compact>
        <ActionRow
          title={t("Connection")}
          description={
            value.connection_id
              ? destination(value, settings)
              : t("Save reusable keys in Settings.")
          }
        >
          <select
            aria-label={title + " · " + t("Connection")}
            disabled={blocked}
            value={value.connection_id}
            onChange={(e) => {
              const c = saved.find((x) => x.id === e.target.value);
              update({
                connection_id: c?.id ?? "",
                secret: "",
                endpoint: c ? "" : local.endpoint,
                model: c?.model || local.model,
                input_rate: "",
                output_rate: "",
              });
            }}
          >
            <option value="">{t("Custom API · this session")}</option>
            {saved.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </ActionRow>
        {!value.connection_id && (
          <>
            <ActionRow
              title={t("Base URL")}
              description={t("HTTPS or local HTTP. Include /v1 if required.")}
            >
              <input
                aria-label={title + " · " + t("Base URL")}
                size={30}
                type="url"
                disabled={blocked}
                value={value.endpoint}
                onChange={(e) =>
                  update({
                    endpoint: e.target.value,
                    secret: "",
                    input_rate: "",
                    output_rate: "",
                  })
                }
              />
            </ActionRow>
            <ActionRow
              title={t("API key")}
              description={t("Optional. Changing the URL clears the key.")}
            >
              <input
                aria-label={title + " · " + t("API key")}
                autoComplete="off"
                type="password"
                size={30}
                disabled={blocked}
                value={value.secret}
                onChange={(e) => update({ secret: e.target.value })}
              />
            </ActionRow>
          </>
        )}
        <ActionRow title={t("Model ID")}>
          <input
            aria-label={title + " · " + t("Model")}
            size={30}
            disabled={blocked}
            value={value.model}
            list={"txt-models-" + value.role}
            onChange={(e) =>
              update({ model: e.target.value, input_rate: "", output_rate: "" })
            }
          />
          <datalist id={"txt-models-" + value.role}>
            {selected?.models.map((model) => (
              <option key={model} value={model} />
            ))}
          </datalist>
        </ActionRow>
        <ActionRow
          title={t("Rates in USD per million tokens")}
          description={t(
            "Input / output. Leave blank for saved rates where available. Enter two zeros for a free model.",
          )}
        >
          <input
            type="number"
            step="any"
            min={0}
            aria-label={title + " · " + t("Input")}
            placeholder={t("Input")}
            className="txt-rate"
            value={value.input_rate ?? ""}
            disabled={blocked}
            onChange={(e) => update({ input_rate: e.target.value })}
          />
          <input
            type="number"
            step="any"
            min={0}
            aria-label={title + " · " + t("Output")}
            placeholder={t("Output")}
            className="txt-rate"
            value={value.output_rate ?? ""}
            disabled={blocked}
            onChange={(e) => update({ output_rate: e.target.value })}
          />
        </ActionRow>
        <ActionRow
          label={
            <label>
              <input
                disabled={blocked}
                type="checkbox"
                checked={value.json_mode}
                onChange={(e) => update({ json_mode: e.target.checked })}
              />{" "}
              {t("Request JSON mode")}
            </label>
          }
        >
          <Button
            disabled={
              blocked || !value.model.trim() || !destination(value, settings)
            }
            onClick={() =>
              void action.run(async () => {
                setPassed(undefined);
                const result = await api.translation.txtProbe(
                  {
                    ...value,
                    role: value.role === "default" ? "translator" : value.role,
                  },
                  settings.revision,
                );
                setPassed({
                  message: result.message,
                  revision: settings.revision,
                });
              })
            }
          >
            {t("Check model")}
          </Button>
        </ActionRow>
      </ActionList>
      {action.error && <Notice tone="warning">{t(action.error)}</Notice>}
      {selected &&
        (selected.check.status === "verified" ||
          selected.check.status === "reachable") && (
          <p className="muted">
            {t("Last connection check")} ·{" "}
            {selected.check.status === "verified"
              ? t("Authentication verified")
              : t("Server reachable")}
          </p>
        )}
      {!action.error && (
        <p className="muted" role="status">
          {action.busy
            ? t("Checking API…")
            : passed && passed.revision === settings.revision
              ? t("Model returned valid JSON") + " · " + value.model
              : t("Model not checked in this session")}
        </p>
      )}
    </>
  );
}
