/** 10th / 12th record only a year of passing; degree is optional for them. */
export const SCHOOL_LEVELS = ["ssc", "hsc"];
export const isSchool = (level?: string) => SCHOOL_LEVELS.includes(level || "");

export function educationTitle(e: any): string {
  if (isSchool(e.level)) return e.degree ? `${e.level_label} · ${e.degree}` : e.level_label;
  return `${e.degree}${e.field_of_study ? ` · ${e.field_of_study}` : ""}`;
}

export function educationMeta(e: any): string {
  const years = isSchool(e.level)
    ? (e.end_year || e.start_year ? `Passed ${e.end_year || e.start_year}` : "")
    : `${e.start_year ?? ""}–${e.is_current ? "Present" : e.end_year || ""}`;
  return [e.institution, years, e.grade && `Result: ${e.grade}`].filter(Boolean).join(" · ");
}
