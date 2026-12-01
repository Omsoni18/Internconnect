import { Link } from "react-router-dom";
import type { ReactNode } from "react";
import { mediaUrl } from "../lib/api";
import { initials, STATUS_BADGE } from "../lib/format";

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="page-loading" role="status">
      <div className="spinner-border" aria-hidden="true" />
      <span className="visually-hidden">{label}</span>
    </div>
  );
}

export function ErrorState({ error, retry }: { error: any; retry?: () => void }) {
  const status = error?.status;
  return (
    <div className="empty">
      <div className="ico"><i className={`bi bi-${status === 404 ? "compass" : status === 403 ? "lock" : "wifi-off"}`} /></div>
      <h2 className="h5">{status === 404 ? "Not found" : status === 403 ? "Access denied" : "Something went wrong"}</h2>
      <p>{error?.message || "Please try again."}</p>
      {retry && <button className="btn btn-outline-primary" onClick={retry}>Try again</button>}
    </div>
  );
}

export function Empty({ icon = "inbox", title, text, action }: { icon?: string; title: string; text?: string; action?: ReactNode }) {
  return (
    <div className="empty">
      <div className="ico"><i className={`bi bi-${icon}`} /></div>
      <h3 className="h5">{title}</h3>
      {text && <p className="mb-3">{text}</p>}
      {action}
    </div>
  );
}

export function StatusBadge({ status, label, className = "" }: { status: string; label: string; className?: string }) {
  return <span className={`badge text-bg-${STATUS_BADGE[status] ?? "secondary"} ${className}`}>{label}</span>;
}

export function LogoBox({ src, name, size = "" }: { src?: string | null; name: string; size?: "" | "lg" }) {
  return (
    <div className={`logo-box ${size}`}>
      {src ? <img src={mediaUrl(src)} alt="" loading="lazy" /> : initials(name)}
    </div>
  );
}

export function Avatar({ src, name, size = "" }: { src?: string | null; name: string; size?: "" | "lg" }) {
  return src ? (
    <img className={`avatar ${size ? "avatar-lg" : ""}`} src={mediaUrl(src)} alt="" />
  ) : (
    <span className={`avatar ${size ? "avatar-lg" : ""}`} aria-hidden="true">{initials(name)}</span>
  );
}

export function Pagination({ page, pages, onPage }: { page: number; pages: number; onPage: (p: number) => void }) {
  if (pages <= 1) return null;
  const nums = Array.from({ length: pages }, (_, i) => i + 1).filter(
    (n) => n === 1 || n === pages || Math.abs(n - page) <= 2,
  );
  const items: (number | "…")[] = [];
  nums.forEach((n, i) => {
    if (i && n - (nums[i - 1] as number) > 1) items.push("…");
    items.push(n);
  });
  return (
    <nav aria-label="Pagination" className="mt-4">
      <ul className="pagination justify-content-center flex-wrap">
        {page > 1 && (
          <li className="page-item"><button className="page-link" onClick={() => onPage(page - 1)} aria-label="Previous page"><i className="bi bi-chevron-left" /></button></li>
        )}
        {items.map((n, i) =>
          n === "…" ? (
            <li key={`e${i}`} className="page-item disabled"><span className="page-link">…</span></li>
          ) : (
            <li key={n} className={`page-item ${n === page ? "active" : ""}`} aria-current={n === page ? "page" : undefined}>
              <button className="page-link" onClick={() => onPage(n)}>{n}</button>
            </li>
          ),
        )}
        {page < pages && (
          <li className="page-item"><button className="page-link" onClick={() => onPage(page + 1)} aria-label="Next page"><i className="bi bi-chevron-right" /></button></li>
        )}
      </ul>
    </nav>
  );
}

export function PillTabs({ items, value, onChange }: { items: { value: string; label: string }[]; value: string; onChange: (v: string) => void }) {
  return (
    <ul className="nav nav-pills mb-3 gap-1 flex-nowrap overflow-auto">
      {items.map((it) => (
        <li className="nav-item" key={it.value}>
          <button className={`nav-link text-nowrap ${value === it.value ? "active" : ""}`} onClick={() => onChange(it.value)} type="button">
            {it.label}
          </button>
        </li>
      ))}
    </ul>
  );
}

export function StatCard({ to, icon, tone = "", num, label }: { to: string; icon: string; tone?: "" | "orange" | "green"; num: ReactNode; label: string }) {
  return (
    <Link className="card stat text-decoration-none h-100" to={to}>
      <div className={`ico ${tone}`}><i className={`bi bi-${icon}`} /></div>
      <div><div className="num">{num}</div><div className="lbl">{label}</div></div>
    </Link>
  );
}

export function PageHeader({ title, sub, children }: { title: ReactNode; sub?: ReactNode; children?: ReactNode }) {
  return (
    <header className="page-header">
      <div className="container">
        {children}
        <h1 className="h2 mb-1">{title}</h1>
        {sub && <p className="mb-0">{sub}</p>}
      </div>
    </header>
  );
}

export function ConfirmButton({ confirm, onConfirm, className, children, disabled }: { confirm: string; onConfirm: () => void; className: string; children: ReactNode; disabled?: boolean }) {
  return (
    <button type="button" className={className} disabled={disabled} onClick={() => window.confirm(confirm) && onConfirm()}>
      {children}
    </button>
  );
}

export function Stars({ value }: { value: number }) {
  return (
    <span className="rating" role="img" aria-label={`${value.toFixed(1)} out of 5 stars`}>
      {[1, 2, 3, 4, 5].map((n) => <i key={n} aria-hidden="true" className={`bi bi-star${value >= n - 0.25 ? "-fill" : value >= n - 0.75 ? "-half" : ""}`} />)}
    </span>
  );
}
