const IST = "Asia/Kolkata";

export function initials(name?: string | null) {
  const parts = String(name || "?").replace("@", " ").split(/\s+/).filter(Boolean);
  return parts.slice(0, 2).map((p) => p[0]).join("").toUpperCase() || "?";
}

export function fmtDate(v?: string | null, opts: Intl.DateTimeFormatOptions = { day: "2-digit", month: "short", year: "numeric" }) {
  if (!v) return "-";
  return new Date(v.length === 10 ? `${v}T00:00:00+05:30` : v).toLocaleDateString("en-IN", { timeZone: IST, ...opts });
}

export function fmtDateTime(v?: string | null) {
  if (!v) return "-";
  return new Date(v).toLocaleString("en-IN", {
    timeZone: IST, weekday: "short", day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

export function dayMonth(v: string) {
  const d = new Date(v);
  return {
    d: d.toLocaleDateString("en-IN", { timeZone: IST, day: "2-digit" }),
    m: d.toLocaleDateString("en-IN", { timeZone: IST, month: "short" }),
  };
}

export function timeAgo(v: string) {
  const s = Math.max(1, Math.round((Date.now() - new Date(v).getTime()) / 1000));
  const units: [number, string][] = [[31536000, "year"], [2592000, "month"], [86400, "day"], [3600, "hour"], [60, "minute"]];
  for (const [sec, name] of units) {
    const n = Math.floor(s / sec);
    if (n >= 1) return `${n} ${name}${n > 1 ? "s" : ""} ago`;
  }
  return "just now";
}

export function daysLeftLabel(days: number) {
  if (days < 0) return "Closed";
  if (days === 0) return "Closes today";
  if (days === 1) return "1 day left";
  return `${days} days left`;
}

export function fileSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export const STATUS_BADGE: Record<string, string> = {
  applied: "secondary",
  in_review: "info",
  shortlisted: "primary",
  interview: "accent",
  selected: "success",
  rejected: "danger",
  withdrawn: "light",
};

/** datetime-local input value (IST) <-> ISO string */
export function toLocalInput(iso?: string | null) {
  if (!iso) return "";
  const d = new Date(new Date(iso).toLocaleString("en-US", { timeZone: IST }));
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
export function fromLocalInput(v: string) {
  return v ? `${v}:00+05:30` : "";
}

/** Downscale a photo in the browser before upload (keeps uploads small and fast on mobile data). */
export async function shrinkImage(file: File, maxSide = 2000, quality = 0.85): Promise<Blob> {
  if (!file.type.startsWith("image/")) return file;
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: "from-image" } as any);
    const scale = Math.min(1, maxSide / Math.max(bmp.width, bmp.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bmp.width * scale);
    canvas.height = Math.round(bmp.height * scale);
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(bmp, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob | null>((res) => canvas.toBlob(res, "image/jpeg", quality));
    return blob && blob.size < file.size ? blob : file;
  } catch {
    return file; // the server validates and re-encodes anyway
  }
}
