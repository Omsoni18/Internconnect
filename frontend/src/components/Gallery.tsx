import { useEffect, useRef, useState } from "react";
import { api, mediaUrl } from "../lib/api";
import { shrinkImage } from "../lib/format";
import { useApi } from "../lib/hooks";
import { useToast } from "./toast";

export interface Photo {
  id: string;
  url: string;
  caption: string;
  kind: string;
  kind_label: string;
}

/** Public gallery grid with a keyboard-friendly lightbox. */
export function PhotoGallery({ photos, title = "Life at the office" }: { photos: Photo[]; title?: string }) {
  const [open, setOpen] = useState<number | null>(null);
  useEffect(() => {
    if (open === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(null);
      if (e.key === "ArrowRight") setOpen((i) => (i! + 1) % photos.length);
      if (e.key === "ArrowLeft") setOpen((i) => (i! - 1 + photos.length) % photos.length);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, photos.length]);
  if (!photos.length) return null;
  const p = open !== null ? photos[open] : null;
  return (
    <div className="card mb-4">
      <div className="card-header d-flex justify-content-between">{title} <span className="small text-muted fw-normal">{photos.length} photo{photos.length > 1 ? "s" : ""}</span></div>
      <div className="card-body">
        <div className="gallery-grid">
          {photos.map((ph, i) => (
            <button type="button" key={ph.id} className={i === 0 ? "wide" : ""} onClick={() => setOpen(i)} aria-label={`Open photo ${i + 1}${ph.caption ? `: ${ph.caption}` : ""}`}>
              <img src={mediaUrl(ph.url)} alt={ph.caption || ph.kind_label} loading="lazy" />
            </button>
          ))}
        </div>
      </div>
      {p && (
        <div className="lightbox" role="dialog" aria-modal="true" aria-label="Photo viewer" onClick={() => setOpen(null)}>
          <button type="button" className="lb-close" aria-label="Close" onClick={() => setOpen(null)}><i className="bi bi-x-lg" /></button>
          {photos.length > 1 && <button type="button" className="lb-prev" aria-label="Previous photo" onClick={(e) => { e.stopPropagation(); setOpen((open! - 1 + photos.length) % photos.length); }}><i className="bi bi-chevron-left" /></button>}
          <figure onClick={(e) => e.stopPropagation()}>
            <img src={mediaUrl(p.url)} alt={p.caption || p.kind_label} />
            <figcaption>{p.caption || p.kind_label} <span className="opacity-75">· {open! + 1} / {photos.length}</span></figcaption>
          </figure>
          {photos.length > 1 && <button type="button" className="lb-next" aria-label="Next photo" onClick={(e) => { e.stopPropagation(); setOpen((open! + 1) % photos.length); }}><i className="bi bi-chevron-right" /></button>}
        </div>
      )}
    </div>
  );
}

const KINDS = [["office", "Office"], ["workplace", "Workplace"], ["team", "Team"], ["event", "Event"]];

/** Company-side: cover image + photo uploads, captions, ordering, delete. */
export function GalleryManager({ cover, onCover }: { cover: string | null; onCover: (profile: any) => void }) {
  const toast = useToast();
  const { data, setData } = useApi<{ results: Photo[] }>("/company/photos/");
  const [busy, setBusy] = useState("");
  const [kind, setKind] = useState("office");
  const filesRef = useRef<HTMLInputElement>(null);
  const coverRef = useRef<HTMLInputElement>(null);
  const photos = data?.results || [];

  const upload = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy("photos");
    let done = 0;
    try {
      for (const f of Array.from(files)) {
        const fd = new FormData();
        fd.append("images", await shrinkImage(f), f.name.replace(/\.\w+$/, "") + ".jpg");
        fd.append("kind", kind);
        setData(await api("/company/photos/", { body: fd }));
        done++;
      }
      toast(`${done} photo${done > 1 ? "s" : ""} added.`);
    } catch (e: any) { toast(e.fields?.images || e.message, "danger"); }
    finally { setBusy(""); if (filesRef.current) filesRef.current.value = ""; }
  };
  const move = async (ph: Photo, dir: -1 | 1) => {
    const i = photos.indexOf(ph), j = i + dir;
    if (j < 0 || j >= photos.length) return;
    const next = [...photos];
    [next[i], next[j]] = [next[j], next[i]];
    setData({ results: next });
    await Promise.all(next.map((p, k) => api(`/company/photos/${p.id}/`, { method: "PATCH", body: { order: k } })));
  };

  return (
    <div className="card mt-4" id="photos">
      <div className="card-header">Cover image &amp; photos</div>
      <div className="card-body">
        <div className="form-label">Cover image</div>
        <div className="cover-preview mb-2" style={cover ? { backgroundImage: `url(${mediaUrl(cover)})` } : undefined}>{!cover && <span className="small text-muted">No cover yet – a wide photo of your office or team works best.</span>}</div>
        <input ref={coverRef} type="file" className="d-none" accept="image/jpeg,image/png,image/webp" aria-label="Upload cover image" onChange={async (e) => {
          const f = e.target.files?.[0];
          if (!f) return;
          setBusy("cover");
          try { const fd = new FormData(); fd.append("image", await shrinkImage(f, 2400), "cover.jpg"); onCover(await api("/company/profile/cover/", { body: fd })); toast("Cover updated."); }
          catch (err: any) { toast(err.fields?.image || err.message, "danger"); } finally { setBusy(""); e.target.value = ""; }
        }} />
        <div className="d-flex gap-2 mb-4">
          <button type="button" className="btn btn-outline-primary btn-sm" disabled={busy === "cover"} onClick={() => coverRef.current?.click()}><i className="bi bi-image me-1" />{busy === "cover" ? "Uploading…" : cover ? "Change cover" : "Upload cover"}</button>
          {cover && <button type="button" className="btn btn-ghost btn-sm" onClick={async () => onCover(await api("/company/profile/cover/", { method: "DELETE" }))}>Remove</button>}
        </div>

        <div className="d-flex justify-content-between align-items-end flex-wrap gap-2 mb-2">
          <div><div className="form-label mb-0">Office &amp; workplace photos</div><div className="form-text mt-0">Up to 24 photos. Location data in photos is removed automatically.</div></div>
          <div className="d-flex gap-2">
            <select className="form-select form-select-sm w-auto" value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Photo type">
              {KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
            <input ref={filesRef} type="file" className="d-none" multiple accept="image/jpeg,image/png,image/webp" aria-label="Upload photos" onChange={(e) => upload(e.target.files)} />
            <button type="button" className="btn btn-primary btn-sm" disabled={busy === "photos" || photos.length >= 24} onClick={() => filesRef.current?.click()}><i className="bi bi-upload me-1" />{busy === "photos" ? "Uploading…" : "Add photos"}</button>
          </div>
        </div>
        {photos.length ? (
          <div className="row g-3">
            {photos.map((ph, i) => (
              <div className="col-6 col-md-4" key={ph.id}>
                <div className="photo-tile">
                  <img src={mediaUrl(ph.url)} alt={ph.caption || ph.kind_label} loading="lazy" />
                  <div className="photo-tools">
                    <button type="button" aria-label="Move earlier" disabled={i === 0} onClick={() => move(ph, -1)}><i className="bi bi-arrow-left" /></button>
                    <button type="button" aria-label="Move later" disabled={i === photos.length - 1} onClick={() => move(ph, 1)}><i className="bi bi-arrow-right" /></button>
                    <button type="button" aria-label="Delete photo" onClick={async () => {
                      if (!window.confirm("Delete this photo?")) return;
                      await api(`/company/photos/${ph.id}/`, { method: "DELETE" });
                      setData({ results: photos.filter((x) => x.id !== ph.id) });
                    }}><i className="bi bi-trash" /></button>
                  </div>
                </div>
                <input className="form-control form-control-sm mt-1" defaultValue={ph.caption} maxLength={140} placeholder="Caption" aria-label={`Caption for photo ${i + 1}`}
                  onBlur={async (e) => { if (e.target.value !== ph.caption) await api(`/company/photos/${ph.id}/`, { method: "PATCH", body: { caption: e.target.value } }); }} />
              </div>
            ))}
          </div>
        ) : <div className="small text-muted">No photos yet. Students trust companies more when they can see the workplace.</div>}
      </div>
    </div>
  );
}
