import { t } from "../../ui/locale";
import { useState } from "react";
import { api } from "../../api/client";
import type {
  Connection,
  EffortCheck,
  EffortLevel,
  ModelOptions,
  Settings,
  ThinkingEffort,
} from "../../api/contracts";
import { useAction } from "../../state/useAction";
import { ActionControl } from "../../ui/ActionControl";
import { Section } from "../../ui/Section";
import { FieldRow } from "../../ui/FieldRow";
import { Button } from "../../ui/Button";
import { StatusIcon } from "../../ui/StatusIcon";
import { useModelDefaults } from "./useModelDefaults";

const automatic: ModelOptions = {
  entriesPerRequest: null,
  batchInputTokens: null,
  pricing: "automatic",
  inputRate: null,
  outputRate: null,
};
const amount = (value: number) =>
  new Intl.NumberFormat("en-US", { maximumFractionDigits: 6 }).format(value);

/**
 * The thinking effort new runs send for this model. Only the levels the
 * model takes are offered (settings/effort), from the provider's model list
 * where its last check read one, or from checks on this connection, which a
 * quiet line names with how to refresh them; a saved level it no longer
 * takes reads as the provider default and stays listed until another is
 * chosen.
 */
function ThinkingEffortField({
  effort,
  value,
  change,
}: {
  effort?: ThinkingEffort;
  value: EffortLevel | null;
  change: (value: EffortLevel | null) => void;
}) {
  const options = effort?.options;
  const offered = options ?? [{ value: null, label: "Provider default" }];
  const known = offered.length > 1;
  const stale =
    !!options &&
    value !== null &&
    !offered.some((item) => item.value === value);
  // Listed, so choosing another option clears it.
  const choices = stale
    ? [...offered, { value, label: "Saved effort, not offered" }]
    : offered;
  return (
    <FieldRow
      id="thinking-effort"
      label={t("Thinking effort")}
      help={
        stale
          ? effort?.check
            ? t(
                "No check on this connection has passed the saved effort, so new runs use the provider default.",
              )
            : t(
                "The saved effort isn't one this model takes, so new runs use the provider default.",
              )
          : !options
            ? undefined
            : known
              ? t(
                  "Higher effort can help with hard lines but uses more output tokens, which cost more. Used by new runs.",
                )
              : effort?.check
                ? t(
                    "DazedTL doesn't know which efforts this server takes. Check one below; runs can send it once the server accepts it.",
                  )
                : effort?.source
                  ? t(
                      "The provider's model list shows no effort to choose for this model, so runs leave it to the provider.",
                    )
                  : t(
                      "DazedTL doesn't know which efforts this model takes, so runs leave it to the provider.",
                    )
      }
      note={known ? effort?.source : undefined}
    >
      {(control) => (
        <select
          {...control}
          disabled={!options || (!known && !stale)}
          value={value ?? ""}
          onChange={(event) =>
            change((event.target.value || null) as EffortLevel | null)
          }
        >
          {choices.map((item) => (
            <option key={item.value ?? ""} value={item.value ?? ""}>
              {item.label}
            </option>
          ))}
        </select>
      )}
    </FieldRow>
  );
}

/**
 * Checks one effort on this connection's server for a model nothing else
 * describes: one short paid request, sent only on the click, which the
 * line under it describes first. A level the server accepts joins the
 * Thinking effort choices; each saved outcome stays listed below.
 */
function EffortCheckField({
  connectionId,
  model,
  check,
  checksEnabled,
  checked,
}: {
  connectionId: string;
  model: string;
  check: EffortCheck;
  checksEnabled: boolean;
  checked: (value: ThinkingEffort) => void;
}) {
  const action = useAction();
  const [level, setLevel] = useState<EffortLevel>(
    () =>
      check.levels.find(
        (item) => !check.results.some((result) => result.value === item.value),
      )?.value ?? "low",
  );
  const selected = check.levels.find((item) => item.value === level);
  return (
    <FieldRow id="effort-check" label={t("Check an effort")}>
      {(control) => (
        <>
          <div className="effort-check">
            <select
              {...control}
              // The help sits above the outcomes, beside what it describes.
              aria-describedby="effort-check-help"
              value={level}
              onChange={(event) => {
                action.clear();
                setLevel(event.target.value as EffortLevel);
              }}
            >
              {check.levels.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
            <ActionControl
              inline
              label={t("Check")}
              pendingText={t("Checking…")}
              disabled={!checksEnabled || action.busy}
              disabledReason={
                checksEnabled ? "" : t("Unavailable in offline mode.")
              }
              pending={action.busy}
              error={action.error}
              onClick={() =>
                action.run(async () =>
                  checked(await api.checkEffort(connectionId, model, level)),
                )
              }
            />
          </div>
          <small id="effort-check-help">
            {t("Sends one short request with")} {selected?.sends}, its reply cut
            off at {check.replyTokens} tokens.{" "}
            {check.local
              ? t("Free on a local server.")
              : t(
                  "A paid provider bills it as one short request, a fraction of a cent.",
                )}
          </small>
          {check.results.length > 0 && (
            <ul
              className="effort-check-results"
              aria-label={t("Checked efforts")}
            >
              {check.results.map((result) => (
                <li key={result.value}>
                  <StatusIcon
                    size={14}
                    status={result.passed ? "done" : "failed"}
                  />
                  <span>
                    <strong>{result.label}</strong> {result.message}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </FieldRow>
  );
}

function TranslationCheck({
  config,
  endpoint,
}: {
  config: Settings;
  endpoint: string;
}) {
  const action = useAction();
  const [result, setResult] = useState("");
  const { model, sourceLanguage, language } = config.values;
  return (
    <>
      <p className="settings-note">
        {t("One Live request with a fixed")} {sourceLanguage} sample to{" "}
        {endpoint}
      </p>
      <ActionControl
        inline
        label={t("Test translation")}
        pendingText={t("Translating sample…")}
        disabled={!config.checksEnabled || action.busy}
        disabledReason={
          config.checksEnabled ? "" : t("Unavailable in offline mode.")
        }
        pending={action.busy}
        error={action.error}
        onClick={() =>
          action.run(async () => {
            setResult("");
            const reply = await api.translationProbe(
              config.activeConnectionId,
              model.trim(),
              sourceLanguage,
              language,
              config.revision,
            );
            if (reply.status !== "ok") throw new Error(reply.message);
            setResult(
              `${reply.sample} → ${reply.translation} (${reply.profile})`,
            );
          })
        }
      />
      {result && <p role="status">{result}</p>}
    </>
  );
}

export default function ModelOptionsEditor({
  saved,
  config,
  connection,
  edit,
}: {
  saved: boolean;
  config: Settings;
  connection?: Connection;
  edit: (model: string, value: ModelOptions) => void;
}) {
  const model = config.values.model.trim();
  // A changed address clears the connection's effort checks, as a new
  // check changes its model list.
  const basis = JSON.stringify([
    connection?.check.checkedAt,
    connection?.provider,
    connection?.endpoint,
  ]);
  const defaults = useModelDefaults(
    config.activeConnectionId,
    model,
    basis,
    connection?.openrouter_host,
  );
  const openrouter = connection?.provider === "openrouter";
  // An effort check's answer replaces the defaults read before it.
  const effortKey = JSON.stringify([config.activeConnectionId, model, basis]);
  const [checkedEffort, setCheckedEffort] = useState<{
    key: string;
    value: ThinkingEffort;
  }>();
  const value = {
    ...automatic,
    ...(Object.hasOwn(config.modelOptions, model)
      ? config.modelOptions[model]
      : {}),
  };
  const change = (patch: Partial<ModelOptions>) =>
    edit(model, { ...value, ...patch });
  if (!model)
    return (
      <p className="settings-note">
        {t("Choose a model to see its request and pricing options.")}
      </p>
    );
  const resolved = defaults.value;
  const thinkingEffort =
    checkedEffort?.key === effortKey
      ? checkedEffort.value
      : resolved?.thinkingEffort;
  const catalogDate = resolved?.updatedAt
    ? new Date(resolved.updatedAt).toLocaleDateString()
    : "";
  const source =
    resolved?.source === "catalog"
      ? `${openrouter && connection?.openrouter_host ? t("Selected host") : t("Model catalog")}${resolved.stale ? " (outdated cache)" : ""}${catalogDate ? ` · ${catalogDate}` : ""}`
      : resolved?.source === "free"
        ? t("Free on this server")
        : t("Built-in engine rates");
  return (
    <>
      <p className="settings-note model-options-scope">
        {connection
          ? `Saved for ${model} on ${connection.name}.`
          : `Saved for the ${model} estimate model.`}
      </p>
      <Section title={t("Requests")}>
        {connection?.protocol === "openai" && (
          <>
            <FieldRow
              id="translation-profile"
              label={t("Translation profile")}
              guide="api-keys-and-models"
              help={t(
                "Auto recognizes PLaMo 3 Translate and Hy-MT3 1.8B or 7B. These use Live only. Choose General for the usual LLM instructions.",
              )}
            >
              {(control) => (
                <select
                  {...control}
                  value={value.translationProfile ?? "auto"}
                  onChange={(event) =>
                    change({
                      translationProfile: event.target
                        .value as ModelOptions["translationProfile"],
                    })
                  }
                >
                  <option value="auto">{t("Auto")}</option>
                  <option value="general">{t("General")}</option>
                  <option value="plamo3">PLaMo 3 Translate</option>
                  <option value="hy-mt3-dense">Hy-MT3 1.8B / 7B</option>
                </select>
              )}
            </FieldRow>
            {(value.translationProfile === "hy-mt3-dense" ||
              ((!value.translationProfile ||
                value.translationProfile === "auto") &&
                /hy-mt3/i.test(model))) && (
              <p className="settings-note">
                {t(
                  "New Hy-MT3 runs use a dedicated format for Japanese or English into Russian. Saved runs keep their original format.",
                )}
              </p>
            )}
            {connection.probeEndpoint ? (
              <>
                {connection.provider === "custom" &&
                  (value.pricing !== "custom" ||
                    value.inputRate !== 0 ||
                    value.outputRate !== 0) && (
                    <Button
                      onClick={() =>
                        change({
                          pricing: "custom",
                          inputRate: 0,
                          outputRate: 0,
                        })
                      }
                    >
                      {t("Use zero rates for my server")}
                    </Button>
                  )}
                {!saved ? (
                  <p className="settings-note">
                    {t("Save changes and finish active runs before testing.")}
                  </p>
                ) : config.values.language === "Russian" ? (
                  <TranslationCheck
                    key={JSON.stringify([
                      config.revision,
                      model,
                      connection.id,
                    ])}
                    config={config}
                    endpoint={connection.probeEndpoint}
                  />
                ) : (
                  <p className="settings-note">
                    {t(
                      "Choose Russian as the target to test a local translation.",
                    )}
                  </p>
                )}
              </>
            ) : (
              <p className="settings-note">
                {t(
                  "Use Compare to estimate and approve a translation on this server.",
                )}
              </p>
            )}
          </>
        )}
        <FieldRow
          id="request-size-mode"
          label={t("Entries per request")}
          help={t(
            "Use fewer entries for less capable models, or more if your model handles them reliably.",
          )}
        >
          {(control) => (
            <select
              {...control}
              value={value.entriesPerRequest === null ? "default" : "custom"}
              onChange={(event) =>
                change({
                  entriesPerRequest:
                    event.target.value === "default"
                      ? null
                      : config.defaultEntriesPerRequest,
                })
              }
            >
              <option value="default">
                {t("Default (")}
                {config.defaultEntriesPerRequest})
              </option>
              <option value="custom">{t("Custom")}</option>
            </select>
          )}
        </FieldRow>
        {value.entriesPerRequest !== null && (
          <FieldRow id="request-size-custom" label={t("Custom entry limit")}>
            {(control) => (
              <input
                {...control}
                className="short-control"
                type="number"
                min={1}
                max={100}
                step={1}
                required
                value={value.entriesPerRequest ?? ""}
                onChange={(event) =>
                  change({
                    entriesPerRequest:
                      event.target.value === ""
                        ? ""
                        : Number(event.target.value),
                  })
                }
              />
            )}
          </FieldRow>
        )}
        <FieldRow
          id="output-token-allowance"
          label={t("Output token allowance")}
          help={t(
            "Maximum generated tokens per request, including reasoning. Lower model or host limits take precedence. Blank uses the default. Used by new runs.",
          )}
        >
          {(control) => (
            <input
              {...control}
              className="short-control"
              type="number"
              min={1}
              max={Number.MAX_SAFE_INTEGER}
              step={1}
              placeholder={
                config.defaultOutputTokens == null
                  ? "Default"
                  : // The help says blank uses the default; the field shows it.
                    Math.min(
                      config.defaultOutputTokens,
                      resolved?.maxOutputTokens ?? config.defaultOutputTokens,
                    ).toLocaleString()
              }
              value={value.maxOutputTokens ?? ""}
              onPaste={(event) => {
                const pasted = event.clipboardData.getData("text").trim();
                if (!/^\d{1,3}(?:[,\u00a0\u202f ]\d{3})+$/.test(pasted)) return;
                event.preventDefault();
                change({
                  maxOutputTokens: Number(pasted.replace(/[,\s]/g, "")),
                });
              }}
              onChange={(event) =>
                change({
                  maxOutputTokens:
                    event.target.value === ""
                      ? null
                      : Number(event.target.value),
                })
              }
            />
          )}
        </FieldRow>
        <ThinkingEffortField
          effort={thinkingEffort}
          value={value.thinkingEffort ?? null}
          change={(thinkingEffort) => change({ thinkingEffort })}
        />
        {thinkingEffort?.check && (
          <EffortCheckField
            key={effortKey}
            connectionId={config.activeConnectionId}
            model={model}
            check={thinkingEffort.check}
            checksEnabled={config.checksEnabled}
            checked={(next) =>
              setCheckedEffort({ key: effortKey, value: next })
            }
          />
        )}
        {connection?.provider === "openai" && (
          <FieldRow
            id="batch-input-tokens"
            label={t("Batch token allowance")}
            help="Total estimated input tokens across active Batches on this connection and model, Guided and Assistant-led. Available capacity is filled automatically. Leave headroom for other jobs sharing the account. Used by new runs."
          >
            {(control) => (
              <input
                {...control}
                className="short-control"
                type="number"
                min={1}
                max={Number.MAX_SAFE_INTEGER}
                step={1}
                placeholder={
                  config.defaultBatchInputTokens == null
                    ? "Default"
                    : config.defaultBatchInputTokens.toLocaleString()
                }
                value={value.batchInputTokens ?? ""}
                onPaste={(event) => {
                  const pasted = event.clipboardData.getData("text").trim();
                  if (!/^\d{1,3}(?:[,\u00a0\u202f ]\d{3})+$/.test(pasted))
                    return;
                  event.preventDefault();
                  change({
                    batchInputTokens: Number(pasted.replace(/[,\s]/g, "")),
                  });
                }}
                onChange={(event) =>
                  change({
                    batchInputTokens:
                      event.target.value === ""
                        ? null
                        : Number(event.target.value),
                  })
                }
              />
            )}
          </FieldRow>
        )}
      </Section>
      <Section title={t("Pricing")} hint="USD per million tokens">
        <FieldRow id="pricing-mode" label={t("Estimate rates")}>
          {(control) => (
            <select
              {...control}
              value={value.pricing}
              onChange={(event) =>
                change({
                  pricing: event.target.value as ModelOptions["pricing"],
                  inputRate: value.inputRate ?? resolved?.inputRate ?? null,
                  outputRate: value.outputRate ?? resolved?.outputRate ?? null,
                })
              }
            >
              <option value="automatic">{t("Automatic")}</option>
              <option value="custom">{t("Custom rates")}</option>
            </select>
          )}
        </FieldRow>
        {value.pricing === "custom" ? (
          <>
            <div className="custom-rates">
              {(["inputRate", "outputRate"] as const).map((key) => (
                <FieldRow
                  key={key}
                  id={key}
                  label={
                    key === "inputRate"
                      ? openrouter
                        ? t("Live input")
                        : t("Input")
                      : openrouter
                        ? t("Live output")
                        : t("Output")
                  }
                >
                  {(control) => (
                    <input
                      {...control}
                      className="short-control"
                      type="number"
                      min={0}
                      max={1000000}
                      step="0.000001"
                      required
                      value={value[key] ?? ""}
                      onChange={(event) =>
                        change({
                          [key]:
                            event.target.value === ""
                              ? ""
                              : Number(event.target.value),
                        })
                      }
                    />
                  )}
                </FieldRow>
              ))}
            </div>
            <p className="settings-note">
              {t(
                "Custom rates override catalog and engine rates. Use 0 for a free model.",
              )}
            </p>
          </>
        ) : (
          resolved && (
            <div className="effective-rates" role="status">
              {resolved.inputRate !== null && resolved.outputRate !== null ? (
                <>
                  <span>
                    {openrouter ? t("Live input") : t("Input")}{" "}
                    <strong>${amount(resolved.inputRate)}</strong>
                  </span>
                  <span>
                    {openrouter ? t("Live output") : t("Output")}{" "}
                    <strong>${amount(resolved.outputRate)}</strong>
                  </span>
                  <small>{source}</small>
                </>
              ) : (
                <p>
                  {openrouter
                    ? t(
                        "Check the connection to load OpenRouter prices, or enter custom Live rates.",
                      )
                    : t(
                        "No rates are available for this model. Enter custom rates before estimating or translating.",
                      )}
                </p>
              )}
            </div>
          )
        )}
        <p className="settings-note">
          {openrouter
            ? t(
                "Live rates are charged for names and labels translated before a Batch. Actual charges depend on the serving host and account settings.",
              )
            : (resolved?.rateNote ??
              "Base rates before cache and batch adjustments. Custom servers may charge different rates.")}
        </p>
      </Section>
      {openrouter && (
        <Section title={t("Batch pricing")} hint="USD per million tokens">
          {resolved && !resolved.batchSupported && (
            <p className="settings-note">{resolved.batchReason}</p>
          )}
          <FieldRow id="batch-pricing-mode" label={t("Batch estimate rates")}>
            {(control) => (
              <select
                {...control}
                value={value.batchPricing ?? "automatic"}
                onChange={(event) =>
                  change({
                    batchPricing: event.target.value as "automatic" | "custom",
                    batchInputRate:
                      value.batchInputRate ?? resolved?.batchInputRate ?? null,
                    batchOutputRate:
                      value.batchOutputRate ??
                      resolved?.batchOutputRate ??
                      null,
                  })
                }
              >
                <option value="automatic">{t("Automatic")}</option>
                <option value="custom">{t("Custom rates")}</option>
              </select>
            )}
          </FieldRow>
          {value.batchPricing === "custom" ? (
            <div className="custom-rates">
              {(["batchInputRate", "batchOutputRate"] as const).map((key) => (
                <FieldRow
                  key={key}
                  id={key}
                  label={
                    key === "batchInputRate"
                      ? t("Batch input")
                      : t("Batch output")
                  }
                >
                  {(control) => (
                    <input
                      {...control}
                      className="short-control"
                      type="number"
                      min={0}
                      max={1000000}
                      step="0.000001"
                      required
                      value={value[key] ?? ""}
                      onChange={(event) =>
                        change({
                          [key]:
                            event.target.value === ""
                              ? ""
                              : Number(event.target.value),
                        })
                      }
                    />
                  )}
                </FieldRow>
              ))}
            </div>
          ) : (
            resolved?.batchSupported && (
              <div className="effective-rates" role="status">
                {resolved.batchInputRate != null &&
                resolved.batchOutputRate != null ? (
                  <>
                    <span>
                      {t("Batch input")}{" "}
                      <strong>${amount(resolved.batchInputRate)}</strong>
                    </span>
                    <span>
                      {t("Batch output")}{" "}
                      <strong>${amount(resolved.batchOutputRate)}</strong>
                    </span>
                  </>
                ) : (
                  <p>
                    {t(
                      "Batch prices are unavailable. Enter both custom Batch rates before submitting.",
                    )}
                  </p>
                )}
              </div>
            )
          )}
          <p className="settings-note">
            {t(
              "These are the Batch rates; no additional 50% discount is applied. Custom prices do not enable an unsupported model or host.",
            )}
          </p>
        </Section>
      )}
      {defaults.loading && (
        <p className="settings-note" role="status">
          {t("Loading model defaults…")}
        </p>
      )}
      {defaults.error && (
        <div className="model-defaults-error" role="alert">
          <span>{defaults.error}</span>
          <Button onClick={defaults.retry}>{t("Try again")}</Button>
        </div>
      )}
    </>
  );
}
