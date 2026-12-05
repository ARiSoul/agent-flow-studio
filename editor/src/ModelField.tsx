// The model field of every level (agent, flow, workspace, studio): the list of models (each with
// what it runs on), an "inherit" row that says what the level inherits, and under an empty field
// the model it uses and where it comes from. The field has a row of its own, so the placeholder
// (an exact model id) is never cut.
import { ComboInput } from "./ComboInput.tsx";
import { useI18n } from "./i18n";
import { modelOptions, modelText, modelWords, type CliModels, type ModelFrom, type ModelOf } from "./modelSource.ts";

export function ModelField({ value, onChange, above, here, models, providers, cli, keepInherit = false, disabled, label }: {
  value: string; onChange: (v: string) => void;
  /** The field's name (also the list's); default "Model". */
  label?: string;
  /** What this level uses when it sets no model (the level above, or Claude Code's). */
  above: ModelOf; here: ModelFrom;
  models: string[]; providers?: { name: string; title?: string | null; kind?: string }[];
  cli?: CliModels | null;
  /** The agent keeps "inherit" as its value (the flow's model); the other levels clear the field. */
  keepInherit?: boolean; disabled?: boolean;
}) {
  const { t } = useI18n();
  const uses = modelWords(above, t, here, cli);
  const unset = !value || value === "inherit";
  return (
    <>
      <ComboInput value={value} label={label ?? t("insp.model")} disabled={disabled} emptyIs="inherit"
        placeholder={above.name ? modelText(above.name, cli) : uses}
        options={modelOptions(models, providers, true, cli, t("model.inheritOption", { model: uses }))}
        onChange={(v) => onChange(v === "inherit" && !keepInherit ? "" : v)} />
      {unset && <span className="field-hint model-uses">{t("model.unsetUses", { model: uses })}</span>}
    </>
  );
}
