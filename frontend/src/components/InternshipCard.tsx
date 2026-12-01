import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { daysLeftLabel } from "../lib/format";
import type { InternshipCard as T } from "../lib/types";
import { LogoBox } from "./ui";
import { useToast } from "./toast";

const MODE: Record<string, string> = { onsite: "On-site", hybrid: "Hybrid", remote: "Remote" };

export function internshipPath(i: { id: string; slug: string }) {
  return `/internships/${i.id}/${i.slug}`;
}

export function SaveButton({ id, initial, className = "btn btn-ghost btn-icon", withText = false }: { id: string; initial: boolean; className?: string; withText?: boolean }) {
  const [saved, setSaved] = useState(initial);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  return (
    <button
      type="button"
      className={className}
      aria-pressed={saved}
      aria-label={saved ? "Remove from saved" : "Save internship"}
      disabled={busy}
      onClick={async (e) => {
        e.preventDefault();
        e.stopPropagation();
        setBusy(true);
        try {
          const r = await api<{ saved: boolean }>(`/internships/${id}/save/`, { method: "POST" });
          setSaved(r.saved);
        } catch (err: any) {
          toast(err.message, "danger");
        } finally {
          setBusy(false);
        }
      }}
    >
      <i className={`bi ${saved ? "bi-bookmark-fill" : "bi-bookmark"}${withText ? " me-1" : ""}`} />
      {withText && (saved ? "Saved" : "Save")}
    </button>
  );
}

export default function InternshipCard({ i }: { i: T }) {
  const { user } = useAuth();
  return (
    <article className="card icard">
      <div className="card-body d-flex flex-column">
        <div className="d-flex gap-3 align-items-start mb-3">
          <LogoBox src={i.company.logo} name={i.company.name} />
          <div className="flex-grow-1 min-w-0">
            <Link className="title d-block text-truncate" to={internshipPath(i)}>{i.title}</Link>
            <div className="company text-truncate">
              {i.company.name}
              {i.company.is_verified && (
                <> <i className="bi bi-patch-check-fill verified" title="Verified company" /><span className="visually-hidden">(verified)</span></>
              )}
            </div>
          </div>
          {user?.role === "student" && (
            <div className="save-form">
              <SaveButton id={i.id} initial={!!i.saved} />
            </div>
          )}
        </div>
        <div className="meta mb-3">
          <span><i className="bi bi-geo-alt" />{i.location}{i.distance_km != null && i.city ? ` · ${Math.round(i.distance_km)} km` : ""}</span>
          {i.kind === "job" ? <span><i className="bi bi-briefcase" />{i.type_label}</span>
            : i.duration_months ? <span><i className="bi bi-clock" />{i.duration_months} month{i.duration_months > 1 ? "s" : ""}</span> : null}
          {i.work_mode !== "remote" && <span><i className="bi bi-laptop" />{MODE[i.work_mode]}</span>}
        </div>
        <div className="d-flex flex-wrap gap-1 mb-3">
          {i.kind === "job" && <span className="chip chip-orange">Job</span>}
          <span className="chip chip-blue">{i.category.name}</span>
          {i.kind !== "job" && i.internship_type === "part_time" && <span className="chip">Part-time</span>}
          {i.experience === "fresher" && <span className="chip chip-green">Freshers welcome</span>}
        </div>
        <div className="mt-auto d-flex justify-content-between align-items-center pt-2 border-top">
          <span className="stipend">{i.is_paid ? i.stipend : <span className="text-muted fw-semibold">Unpaid</span>}{i.kind !== "job" && i.is_paid && <small className="text-muted fw-normal"></small>}</span>
          <span className={`small ${i.days_left <= 3 ? "text-danger fw-semibold" : "text-muted"}`}>{daysLeftLabel(i.days_left)}</span>
        </div>
      </div>
    </article>
  );
}
