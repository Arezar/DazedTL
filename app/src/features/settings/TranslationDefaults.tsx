import { t } from "../../ui/locale";
import { useRef, useState } from "react";
import ModelOptionsEditor from "./ModelOptionsEditor";
import type {
  Connection,
  Settings,
  PreferenceValues,
  ModelOptions,
} from "../../api/contracts";
import {
  shortcutKeys,
  shortcutLabel,
  useSaveForm,
} from "../../state/useShortcut";
import { PageBody } from "../../ui/PageLayout";
import { LanguageFields } from "../project/GameLanguages";
import { ActionBar } from "../../ui/ActionBar";
import { Feedback } from "../../ui/Feedback";
import { Button } from "../../ui/Button";

/**
 * What new translations start with: the languages new games translate
 * between and per-model request options. The model itself is chosen on the connection panel.
 */
export default function TranslationDefaults({
  config,
  connection,
  dirty,
  busy,
  running,
  error,
  notice,
  edit,
  editModelOptions,
  save,
  revert,
}: {
  config: Settings;
  connection?: Connection;
  dirty: boolean;
  busy: boolean;
  running: boolean;
  error: string;
  notice: string;
  edit: (key: keyof PreferenceValues, value: string) => void;
  editModelOptions: (model: string, value: ModelOptions) => void;
  save: () => void;
  revert: () => void;
}) {
  const [advanced, setAdvanced] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  useSaveForm(form);
  return (
    <form
      ref={form}
      className="editor-form"
      onSubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      <PageBody>
        <fieldset disabled={busy}>
          <LanguageFields
            id="default-languages"
            source={config.values.sourceLanguage}
            target={String(config.values.language)}
            sourceHelp={t(
              "These languages apply to new games. Existing games have their own settings.",
            )}
            onSource={(value) => edit("sourceLanguage", value)}
            onTarget={(value) => edit("language", value)}
          />
          <details
            className="settings-advanced"
            onToggle={(event) => setAdvanced(event.currentTarget.open)}
          >
            <summary>{t("Advanced model options")}</summary>
            {advanced && (
              <ModelOptionsEditor
                saved={!dirty && !running}
                config={config}
                connection={connection}
                edit={editModelOptions}
              />
            )}
          </details>
        </fieldset>
      </PageBody>
      <ActionBar
        feedback={
          <Feedback
            error={error}
            pending={busy}
            dirty={dirty}
            notice={
              running && dirty
                ? t("Save defaults after the current run finishes.")
                : notice
            }
          />
        }
      >
        <Button disabled={!dirty || busy} onClick={revert}>
          {t("Revert")}
        </Button>
        <Button
          type="submit"
          variant="primary"
          title={`${t("Save defaults")} (${shortcutLabel.save})`}
          aria-keyshortcuts={shortcutKeys.save}
          disabled={!dirty || busy || running}
        >
          {t("Save defaults")}
        </Button>
      </ActionBar>
    </form>
  );
}
