// What a combo field's list shows. Opened with a value in the field, it shows every option (the
// value is only marked), so another one can be picked without clearing the field; after the
// person types, it shows the options that have every typed word (in the value or its label).
/** `sep`: a thin line above the option (the start of another group). */
export type ComboOption = { value: string; label?: string; sep?: boolean };

export function comboShown(options: ComboOption[], text: string, typed: boolean): ComboOption[] {
  const words = typed ? text.toLowerCase().split(/\s+/).filter(Boolean) : [];
  if (!words.length) return options;
  return options.filter((o) => {
    const hay = `${o.value} ${o.label ?? ""}`.toLowerCase();
    return words.every((w) => hay.includes(w));
  });
}
