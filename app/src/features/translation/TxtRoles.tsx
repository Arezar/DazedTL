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
  const [passed, setPassed] = useState("");
  const blocked = disabled || action.busy;
  const saved = settings.connections.filter(
    (c) =>
      c.protocol === "openai" && !c.needsSetup && (c.has_secret || c.keyless),
  );
  const selected = saved.find((c) => c.id === value.connection_id);
  const update = (patch: Partial<TxtRole>) => {
    setPassed("");
    action.clear();
    change({ ...value, ...patch });
  };
  return (
    <>
      <ActionList compact>
        <ActionRow
          title="Connection"
          description={
            value.connection_id
              ? destination(value, settings)
              : "Save reusable keys in Settings."
          }
        >
          <select
            aria-label={title + " connection"}
            disabled={blocked}
            value={value.connection_id}
            onChange={(e) => {
              const c = saved.find((x) => x.id === e.target.value);
              update({
                connection_id: c?.id ?? "",
                secret: "",
                endpoint: c ? "" : local.endpoint,
                model: c?.model || local.model,
              });
            }}
          >
            <option value="">Custom API · this session</option>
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
              title="Base URL"
              description="HTTPS or local HTTP. Include /v1 if required."
            >
              <input
                aria-label={title + " base URL"}
                size={30}
                type="url"
                disabled={blocked}
                value={value.endpoint}
                onChange={(e) =>
                  update({ endpoint: e.target.value, secret: "" })
                }
              />
            </ActionRow>
            <ActionRow
              title="API key"
              description="Optional. Changing the URL clears the key."
            >
              <input
                aria-label={title + " API key"}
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
        <ActionRow title="Model ID">
          <input
            aria-label={title + " model"}
            size={30}
            disabled={blocked}
            value={value.model}
            list={"txt-models-" + value.role}
            onChange={(e) => update({ model: e.target.value })}
          />
          <datalist id={"txt-models-" + value.role}>
            {selected?.models.map((model) => (
              <option key={model} value={model} />
            ))}
          </datalist>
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
              Request JSON mode
            </label>
          }
        >
          <Button
            disabled={
              blocked || !value.model.trim() || !destination(value, settings)
            }
            onClick={() =>
              void action.run(async () => {
                setPassed("");
                const result = await api.translation.txtProbe(
                  {
                    ...value,
                    role: value.role === "default" ? "translator" : value.role,
                  },
                  settings.revision,
                );
                setPassed(result.message);
              })
            }
          >
            Test API
          </Button>
        </ActionRow>
      </ActionList>
      {action.error && <Notice tone="warning">{action.error}</Notice>}
      {passed && <p role="status">{passed}</p>}
    </>
  );
}
