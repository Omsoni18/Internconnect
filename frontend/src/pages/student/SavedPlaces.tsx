import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useToast } from "../../components/toast";
import { Empty, ErrorState, Loading, LogoBox } from "../../components/ui";
import { api } from "../../lib/api";
import { useApi, useDocumentTitle } from "../../lib/hooks";
import { clearViewed, loadViewed } from "../../lib/recent";

/** Saved companies, lists and routes (synced with the student's account) + recently viewed (this device). */

const TRAVEL_LABEL: Record<string, string> = { car: "Drive", bike: "Cycle", foot: "Walk" };

function NoteEditor({ value, onSave }: { value: string; onSave: (v: string) => Promise<void> }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(value);
  if (!editing) {
    return (
      <button type="button" className="btn btn-link btn-sm p-0 text-start text-decoration-none" onClick={() => { setText(value); setEditing(true); }}>
        {value ? <span className="text-body"><i className="bi bi-sticky me-1 text-muted" />{value}</span> : <span className="text-muted"><i className="bi bi-plus me-1" />Add a note</span>}
      </button>
    );
  }
  return (
    <form className="d-flex gap-1 mt-1" onSubmit={async (e) => { e.preventDefault(); await onSave(text.trim()); setEditing(false); }}>
      <input className="form-control form-control-sm" autoFocus maxLength={500} value={text} onChange={(e) => setText(e.target.value)} aria-label="Note" />
      <button className="btn btn-primary btn-sm">Save</button>
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(false)}>Cancel</button>
    </form>
  );
}

export function FavouriteCompanies() {
  const { data, error, reload } = useApi<{ results: any[] }>("/student/favourites/");
  const [viewed, setViewed] = useState(loadViewed);
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!data) return <Loading />;
  return (
    <>
      {data.results.length ? (
        <div className="card mb-4">
          {data.results.map((f) => (
            <div className="list-row align-items-start" key={f.company.slug}>
              <LogoBox src={f.company.logo} name={f.company.name} />
              <div className="flex-grow-1 min-w-0">
                <Link className="fw-semibold" to={`/companies/${f.company.slug}`}>{f.company.name}</Link>
                <div className="small text-muted">{f.company.city_name}</div>
                <NoteEditor value={f.note} onSave={async (note) => { await api(`/student/favourites/${f.company.slug}/`, { method: "PATCH", body: { note } }); reload(); }} />
              </div>
              <Link className="btn btn-outline-primary btn-sm" to={`/map?company=${f.company.slug}`}><i className="bi bi-map me-1" />Map</Link>
              <button className="btn btn-ghost btn-sm" aria-label={`Remove ${f.company.name} from favourites`} onClick={async () => { await api(`/student/favourites/${f.company.slug}/`, { method: "DELETE" }); reload(); }}><i className="bi bi-x-lg" /></button>
            </div>
          ))}
        </div>
      ) : (
        <div className="card mb-4"><Empty icon="heart" title="No favourite companies yet" text="Tap Favourite on a company on the map to keep it here." action={<Link className="btn btn-accent" to="/map">Explore the map</Link>} /></div>
      )}
      {viewed.length > 0 && (
        <>
          <div className="d-flex justify-content-between align-items-center mb-2">
            <h2 className="h6 mb-0">Recently viewed on this device</h2>
            <button type="button" className="btn btn-link btn-sm" onClick={() => { clearViewed(); setViewed([]); }}>Clear</button>
          </div>
          <div className="card">
            {viewed.map((v, i) => (
              <Link key={i} className="list-row text-decoration-none" to={v.slug ? `/map?company=${v.slug}` : `/map`}>
                <i className="bi bi-clock-history text-muted" /><span className="flex-grow-1"><b>{v.name}</b> <span className="small text-muted">{v.label}</span></span>
              </Link>
            ))}
          </div>
        </>
      )}
    </>
  );
}

function ListView({ id, onBack }: { id: string; onBack: () => void }) {
  const toast = useToast();
  const { data, error, reload } = useApi<any>(`/student/lists/${id}/`);
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!data) return <Loading />;
  const shareUrl = data.share_token ? `${window.location.origin}/lists/${data.share_token}` : "";
  const setShared = async (share: boolean) => { await api(`/student/lists/${id}/`, { method: "PATCH", body: { share } }); reload(); };
  return (
    <div className="card">
      <div className="card-header d-flex align-items-center gap-2 flex-wrap">
        <button type="button" className="btn btn-ghost btn-icon" onClick={onBack} aria-label="Back to lists"><i className="bi bi-arrow-left" /></button>
        <span className="fw-semibold flex-grow-1">{data.name}</span>
        {data.shared ? (
          <>
            <button type="button" className="btn btn-outline-primary btn-sm" onClick={async () => { await navigator.clipboard?.writeText(shareUrl); toast("Share link copied."); }}><i className="bi bi-link-45deg me-1" />Copy link</button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShared(false)}>Stop sharing</button>
          </>
        ) : (
          <button type="button" className="btn btn-outline-primary btn-sm" onClick={() => setShared(true)}><i className="bi bi-share me-1" />Share (read-only link)</button>
        )}
        <button type="button" className="btn btn-ghost btn-sm text-danger" onClick={async () => {
          if (!window.confirm(`Delete the list "${data.name}"?`)) return;
          await api(`/student/lists/${id}/`, { method: "DELETE" });
          onBack();
        }}>Delete list</button>
      </div>
      {data.items.length ? data.items.map((i: any) => (
        <div className="list-row align-items-start" key={i.id}>
          <i className={`bi bi-${i.kind === "company" ? "building" : i.kind === "opportunity" ? "briefcase" : "geo-alt"} text-muted mt-1`} />
          <div className="flex-grow-1 min-w-0">
            {i.kind === "company" ? <Link className="fw-semibold" to={`/companies/${i.company.slug}`}>{i.title}</Link>
              : i.kind === "opportunity" ? <Link className="fw-semibold" to={`/internships/${i.opportunity.id}/${i.opportunity.slug}`}>{i.title}</Link>
              : <span className="fw-semibold">{i.title}</span>}
            {i.kind === "opportunity" && <div className="small text-muted">{i.opportunity.company}{!i.opportunity.is_live && <span className="chip chip-red ms-2">Closed</span>}</div>}
            <NoteEditor value={i.note} onSave={async (note) => { await api(`/student/lists/${id}/items/${i.id}/`, { method: "PATCH", body: { note } }); reload(); }} />
          </div>
          {(i.company?.location || i.location) && (
            <Link className="btn btn-outline-primary btn-sm" to={i.company ? `/map?company=${i.company.slug}` : `/map?place=geo:${i.location.lat},${i.location.lng}`}><i className="bi bi-map" /><span className="visually-hidden">Show on map</span></Link>
          )}
          <button className="btn btn-ghost btn-sm" aria-label={`Remove ${i.title}`} onClick={async () => { await api(`/student/lists/${id}/items/${i.id}/`, { method: "DELETE" }); reload(); }}><i className="bi bi-x-lg" /></button>
        </div>
      )) : <div className="card-body text-muted small">This list is empty. Use "Save to list" on the map or a company page.</div>}
    </div>
  );
}

export function SavedLists() {
  const { data, error, reload } = useApi<{ results: any[] }>("/student/lists/");
  const [open, setOpen] = useState<string | null>(null);
  const [name, setName] = useState("");
  const toast = useToast();
  if (open) return <ListView id={open} onBack={() => { setOpen(null); reload(); }} />;
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!data) return <Loading />;
  return (
    <>
      <form className="d-flex gap-2 mb-3" onSubmit={async (e) => {
        e.preventDefault();
        try { await api("/student/lists/", { body: { name: name.trim() } }); setName(""); reload(); } catch (err: any) { toast(err.message, "danger"); }
      }}>
        <input className="form-control" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} placeholder="New list, e.g. Near my college" aria-label="New list name" />
        <button className="btn btn-primary text-nowrap" disabled={!name.trim()}>Create list</button>
      </form>
      {data.results.length ? (
        <div className="card">
          {data.results.map((l) => (
            <button key={l.id} type="button" className="list-row text-start border-0 bg-transparent w-100" onClick={() => setOpen(l.id)}>
              <i className="bi bi-list-ul text-muted" />
              <span className="flex-grow-1"><b>{l.name}</b> <span className="small text-muted">{l.item_count} saved</span></span>
              {l.shared && <span className="chip">Shared</span>}
              <i className="bi bi-chevron-right text-muted" />
            </button>
          ))}
        </div>
      ) : <div className="card"><Empty icon="list-ul" title="No lists yet" text="Group companies, roles and places, add notes, and share a read-only link with friends." /></div>}
    </>
  );
}

export function SavedRoutes() {
  const { data, error, reload } = useApi<{ results: any[] }>("/student/routes/");
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!data) return <Loading />;
  return data.results.length ? (
    <div className="card">
      {data.results.map((r) => {
        const q = new URLSearchParams(r.target || "");
        q.set("dir", "1");
        q.set("from", `${Number(r.from_lat).toFixed(5)},${Number(r.from_lng).toFixed(5)}`);
        q.set("mode", r.mode);
        return (
          <div className="list-row" key={r.id}>
            <i className="bi bi-signpost-split text-muted" />
            <div className="flex-grow-1 min-w-0">
              <div className="fw-semibold text-truncate">{r.name}</div>
              <div className="small text-muted">{TRAVEL_LABEL[r.mode]} · {r.from_label} → {r.to_label}</div>
            </div>
            {r.target && <Link className="btn btn-outline-primary btn-sm" to={`/map?${q.toString()}`}>Open</Link>}
            <button className="btn btn-ghost btn-sm" aria-label={`Delete route ${r.name}`} onClick={async () => { await api(`/student/routes/${r.id}/`, { method: "DELETE" }); reload(); }}><i className="bi bi-x-lg" /></button>
          </div>
        );
      })}
    </div>
  ) : <div className="card"><Empty icon="signpost-split" title="No saved routes" text="On the map, open Directions and tap Save route." /></div>;
}

/** Public, read-only view of a list someone shared. */
export function SharedList() {
  const { token } = useParams();
  const { data, error } = useApi<any>(`/lists/shared/${token}/`);
  useDocumentTitle(data ? `${data.name} · shared list` : "Shared list");
  if (error) return <div className="container py-5"><Empty icon="link-45deg" title="This list isn't shared any more" text="Ask the person who sent it for a new link." /></div>;
  if (!data) return <Loading />;
  return (
    <div className="container py-4" style={{ maxWidth: 760 }}>
      <div className="small text-muted">Shared by {data.owner}</div>
      <h1 className="h3 mb-1">{data.name}</h1>
      {data.description && <p className="text-muted">{data.description}</p>}
      <div className="card mt-3">
        {data.items.map((i: any) => (
          <div className="list-row align-items-start" key={i.id}>
            <i className={`bi bi-${i.kind === "company" ? "building" : i.kind === "opportunity" ? "briefcase" : "geo-alt"} text-muted mt-1`} />
            <div className="flex-grow-1 min-w-0">
              {i.kind === "company" ? <Link className="fw-semibold" to={`/companies/${i.company.slug}`}>{i.title}</Link>
                : i.kind === "opportunity" ? <Link className="fw-semibold" to={`/internships/${i.opportunity.id}/${i.opportunity.slug}`}>{i.title}</Link>
                : <span className="fw-semibold">{i.title}</span>}
              {i.note && <div className="small"><i className="bi bi-sticky me-1 text-muted" />{i.note}</div>}
            </div>
            {(i.company?.location || i.location) && (
              <Link className="btn btn-outline-primary btn-sm" to={i.company ? `/map?company=${i.company.slug}` : `/map?place=geo:${i.location.lat},${i.location.lng}`}>Map</Link>
            )}
          </div>
        ))}
        {!data.items.length && <div className="card-body text-muted small">Nothing in this list yet.</div>}
      </div>
    </div>
  );
}
