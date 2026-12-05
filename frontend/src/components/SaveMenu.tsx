import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useToast } from "./toast";

/**
 * "Save" actions on the map for students: favourite a company (heart) and add a company,
 * internship/job or any map place to one of their lists, with an optional note.
 * Stored on their account, so it's the same on every device.
 */
type Target =
  | { kind: "company"; company: string; label: string }
  | { kind: "opportunity"; opportunity: string; label: string }
  | { kind: "place"; label: string; lat: number; lng: number };

type ListRow = { id: string; name: string; item_count: number };

let favCache: Promise<Set<string>> | null = null;
function favourites(): Promise<Set<string>> {
  favCache ||= api<{ slugs: string[] }>("/student/favourites/").then((r) => new Set(r.slugs)).catch(() => new Set<string>());
  return favCache;
}

export default function SaveMenu({ target }: { target: Target }) {
  const { user } = useAuth();
  const toast = useToast();
  const [fav, setFav] = useState(false);
  const [open, setOpen] = useState(false);
  const [lists, setLists] = useState<ListRow[] | null>(null);
  const [newName, setNewName] = useState("");
  const [note, setNote] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const isStudent = user?.role === "student";
  const slug = target.kind === "company" ? target.company : "";

  useEffect(() => {
    if (isStudent && slug) favourites().then((s) => setFav(s.has(slug)));
  }, [isStudent, slug]);
  useEffect(() => {
    if (!open) return;
    api<{ results: ListRow[] }>("/student/lists/").then((r) => setLists(r.results)).catch(() => setLists([]));
    const close = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [open]);

  if (!user) {
    return <Link className="btn btn-outline-primary btn-sm" to="/login"><i className="bi bi-bookmark me-1" />Sign in to save</Link>;
  }
  if (!isStudent) return null;

  const toggleFav = async () => {
    try {
      if (fav) await api(`/student/favourites/${slug}/`, { method: "DELETE" });
      else await api("/student/favourites/", { body: { company: slug } });
      const s = await favourites();
      if (fav) s.delete(slug); else s.add(slug);
      setFav(!fav);
      toast(fav ? "Removed from favourites." : "Added to favourites.");
    } catch (e: any) { toast(e.message, "danger"); }
  };

  const body = () => {
    if (target.kind === "company") return { kind: "company", company: target.company, note };
    if (target.kind === "opportunity") return { kind: "opportunity", opportunity: target.opportunity, note };
    return { kind: "place", label: target.label, lat: target.lat, lng: target.lng, note };
  };
  const addTo = async (listId: string, listName: string) => {
    try {
      await api(`/student/lists/${listId}/items/`, { body: body() });
      toast(`Saved to "${listName}".`);
      setOpen(false);
      setNote("");
    } catch (e: any) { toast(e.message, "danger"); }
  };
  const createAndAdd = async () => {
    const name = newName.trim();
    if (!name) return;
    try {
      const l = await api<ListRow>("/student/lists/", { body: { name } });
      setNewName("");
      await addTo(l.id, l.name);
    } catch (e: any) { toast(e.message, "danger"); }
  };

  return (
    <div className="d-flex gap-2 position-relative" ref={box}>
      {target.kind === "company" && (
        <button type="button" className={`btn btn-sm ${fav ? "btn-danger" : "btn-outline-primary"}`} aria-pressed={fav} onClick={toggleFav}>
          <i className={`bi bi-heart${fav ? "-fill" : ""} me-1`} />{fav ? "Favourite" : "Favourite"}
        </button>
      )}
      <button type="button" className="btn btn-outline-primary btn-sm" aria-expanded={open} onClick={() => setOpen(!open)}>
        <i className="bi bi-bookmark-plus me-1" />Save to list
      </button>
      {open && (
        <div className="save-menu" role="dialog" aria-label={`Save ${target.label} to a list`}>
          <label className="form-label small mb-1" htmlFor="save-note">Note (optional)</label>
          <input id="save-note" className="form-control form-control-sm mb-2" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. Ask about the summer batch" />
          {lists === null ? <div className="small text-muted"><span className="spinner-border spinner-border-sm me-1" />Loading lists…</div> : (
            <div className="d-grid gap-1 mb-2">
              {lists.map((l) => (
                <button key={l.id} type="button" className="btn btn-light btn-sm text-start" onClick={() => addTo(l.id, l.name)}>
                  <i className="bi bi-list-ul me-1" />{l.name} <span className="text-muted small">({l.item_count})</span>
                </button>
              ))}
              {!lists.length && <div className="small text-muted">No lists yet: create one below.</div>}
            </div>
          )}
          <form className="d-flex gap-1" onSubmit={(e) => { e.preventDefault(); createAndAdd(); }}>
            <input className="form-control form-control-sm" maxLength={80} value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="New list name" aria-label="New list name" />
            <button className="btn btn-primary btn-sm text-nowrap" disabled={!newName.trim()}>Create &amp; save</button>
          </form>
        </div>
      )}
    </div>
  );
}
