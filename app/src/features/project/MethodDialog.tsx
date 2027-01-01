import { t } from "../../ui/locale";
import { useState } from "react";
import type { Project, TranslationMethod } from "../../api/contracts";
import { ActionBar } from "../../ui/ActionBar";
import { Button } from "../../ui/Button";
import { DialogBody, DialogHeader } from "../../ui/Dialog";
import { engineLabel } from "../../ui/displayText";
import { Modal } from "../../ui/Modal";
import { OptionCards } from "../../ui/OptionCards";
import { PathText } from "../../ui/PathText";

export const methodLabels: Record<TranslationMethod, string> = {
  guided: "Guided steps",
  len: "Assistant-led",
  manual: "Manual",
};
export const guidedEngines = ["MVMZ", "ACE"];
const methods: TranslationMethod[] = ["guided", "len", "manual"];

/**
 * Chooses how a game is translated. A new game asks once; the Project page
 * can switch later, and the other method's saved work stays for a switch back.
 */
export function MethodDialog({
  project,
  busy,
  choose,
  close,
}: {
  project: Project;
  busy: boolean;
  choose: (method: TranslationMethod) => void;
  close: () => void;
}) {
  const guidedSupported = guidedEngines.includes(project.engine);
  const recommended: TranslationMethod = guidedSupported ? "guided" : "len";
  const current = project.method;
  // Changing starts on the first other method the game can use; a first
  // choice on the recommended one.
  const [method, setMethod] = useState<TranslationMethod>(
    current
      ? methods.find(
          (other) =>
            other !== current && (other !== "guided" || guidedSupported),
        )!
      : recommended,
  );
  // The current method is marked and can't be chosen again.
  const badge = (value: TranslationMethod) =>
    value === current
      ? t("Current")
      : value === recommended
        ? t("Recommended")
        : undefined;
  return (
    <Modal
      label={t("Choose a translation method")}
      size="md"
      dismissible={!busy}
      onDismiss={close}
    >
      <DialogHeader
        title={t("Translation") + " · " + project.name}
        description={
          <span className="path-line">
            <span>{engineLabel(project.engine_label || project.engine)} ·</span>
            <PathText path={project.source} />
          </span>
        }
      />
      <DialogBody>
        <OptionCards
          label={t("Translation method")}
          value={method}
          autoFocus
          disabled={busy}
          onChange={setMethod}
          options={[
            {
              value: "guided",
              title: t(methodLabels.guided),
              badge: badge("guided"),
              disabled: !guidedSupported || current === "guided",
              description: guidedSupported
                ? t(
                    "Prepare, translate, apply and release in stages, with an estimate before any paid work.",
                  )
                : t("Available for RPG Maker MV, MZ and Ace games."),
            },
            {
              value: "len",
              title: t(methodLabels.len),
              badge: badge("len"),
              disabled: current === "len",
              description: t(
                "Your coding assistant translates through the app from one starting prompt, using Len's game-translation skills. Any engine.",
              ),
            },
            {
              value: "manual",
              title: t(methodLabels.manual),
              badge: badge("manual"),
              disabled: current === "manual",
              description: t(
                "Translate TXT scenarios automatically or import an extracted file. Use a local model or your API.",
              ),
            },
          ]}
        />
      </DialogBody>
      <ActionBar
        feedback={
          <span className="method-note">
            {current
              ? t("Switching methods preserves your previous work.")
              : t("You can change this later on the Project page.")}
          </span>
        }
      >
        <Button disabled={busy} onClick={close}>
          {t("Cancel")}
        </Button>
        <Button variant="primary" pending={busy} onClick={() => choose(method)}>
          {current
            ? t("Switch method")
            : t("Start") + " · " + t(methodLabels[method])}
        </Button>
      </ActionBar>
    </Modal>
  );
}
