import { useState } from "react";
import { Link } from "react-router-dom";
import { api, mediaUrl } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDate } from "../lib/format";
import { useApi } from "../lib/hooks";
import Turnstile from "./Turnstile";
import { useToast } from "./toast";
import { Stars } from "./ui";

interface Review {
  id: string;
  rating: number;
  title: string;
  body: string;
  categories: Record<string, number | null>;
  author: string;
  association: "applied" | "interviewed" | "selected";
  association_label: string;
  helpful_count: number;
  voted: boolean;
  created_at: string;
  edited_at: string | null;
  is_author: boolean;
  can_edit: boolean;
  response: { body: string; created_at: string; updated_at: string } | null;
  photos?: { id: number; url: string }[];
}
interface Summary {
  average: number | null;
  count: number;
  distribution: Record<string, number>;
  categories: { key: string; label: string; average: number | null }[];
}
interface ReviewPage {
  count: number;
  page: number;
  num_pages: number;
  results: Review[];
  summary: Summary;
  mine: Review | null;
  can_review: boolean;
  is_owner: boolean;
}

const CATS: [string, string][] = [
  ["work_environment", "Work environment"],
  ["internship_experience", "Internship / job experience"],
  ["mentorship", "Mentorship & guidance"],
  ["pay_transparency", "Stipend & salary transparency"],
  ["learning", "Learning opportunities"],
  ["recruitment", "Recruitment & interview experience"],
];
const REASONS = [
  ["fake", "Fake or not a real experience"], ["abusive", "Abusive, hateful or harassing"],
  ["personal", "Shares personal information"], ["spam", "Spam or advertising"],
  ["off_topic", "Not about this company"], ["other", "Something else"],
];
const ASSOC_ICON: Record<string, string> = { selected: "patch-check-fill", interviewed: "chat-square-text", applied: "send-check" };

export function StarInput({ value, onChange, label, size = "" }: { value: number; onChange: (n: number) => void; label: string; size?: "" | "lg" }) {
  const [hover, setHover] = useState(0);
  return (
    <span className={`star-input ${size}`} role="radiogroup" aria-label={label} onMouseLeave={() => setHover(0)}>
      {[1, 2, 3, 4, 5].map((n) => (
        <button key={n} type="button" role="radio" aria-checked={value === n} aria-label={`${n} star${n > 1 ? "s" : ""}`}
          className={(hover || value) >= n ? "on" : ""} onMouseEnter={() => setHover(n)} onClick={() => onChange(value === n ? 0 : n)}>
          <i className={`bi bi-star${(hover || value) >= n ? "-fill" : ""}`} />
        </button>
      ))}
    </span>
  );
}

function ReviewForm({ slug, initial, onDone, onCancel }: { slug: string; initial?: Review | null; onDone: () => void; onCancel?: () => void }) {
  const toast = useToast();
  const [v, setV] = useState({
    rating: initial?.rating || 0, title: initial?.title || "", body: initial?.body || "",
    ...Object.fromEntries(CATS.map(([k]) => [k, initial?.categories[k] || 0])),
  } as Record<string, any>);
  const [err, setErr] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [ts, setTs] = useState<string | null>(null);
  const [tsKey, setTsKey] = useState(0);
  return (
    <form className="review-form" noValidate onSubmit={async (e) => {
      e.preventDefault();
      if (!v.rating) { setErr({ rating: "Choose an overall rating." }); return; }
      setBusy(true);
      const body = { ...v, ...Object.fromEntries(CATS.map(([k]) => [k, v[k] || null])) };
      try {
        if (initial) await api(`/reviews/${initial.id}/`, { method: "PATCH", body });
        else await api(`/companies/${slug}/reviews/`, { body: { ...body, turnstile_token: ts } });
        toast(initial ? "Review updated." : "Thanks for your review!");
        onDone();
      } catch (ex: any) { setErr(ex.fields || {}); if (!ex.fields || !Object.keys(ex.fields).length) toast(ex.message, "danger"); setTsKey((k) => k + 1); }
      finally { setBusy(false); }
    }}>
      <div className="mb-3">
        <div className="form-label">Overall rating <span className="text-danger">*</span></div>
        <StarInput size="lg" label="Overall rating" value={v.rating} onChange={(n) => setV({ ...v, rating: n })} />
        {err.rating && <div className="invalid-feedback d-block">{err.rating}</div>}
      </div>
      <div className="row g-2 mb-3">
        {CATS.map(([k, label]) => (
          <div className="col-sm-6 d-flex justify-content-between align-items-center small" key={k}>
            <span>{label}</span><StarInput label={label} value={v[k]} onChange={(n) => setV({ ...v, [k]: n })} />
          </div>
        ))}
        <div className="col-12 form-text">Category ratings are optional – rate only what you experienced.</div>
      </div>
      <div className="mb-3">
        <label className="form-label" htmlFor="rv-title">Title <span className="text-danger">*</span></label>
        <input id="rv-title" className={`form-control ${err.title ? "is-invalid" : ""}`} maxLength={120} value={v.title} onChange={(e) => setV({ ...v, title: e.target.value })} />
        {err.title && <div className="invalid-feedback">{err.title}</div>}
      </div>
      <div className="mb-3">
        <label className="form-label" htmlFor="rv-body">Your experience <span className="text-danger">*</span></label>
        <textarea id="rv-body" className={`form-control ${err.body ? "is-invalid" : ""}`} rows={4} maxLength={2000} value={v.body} onChange={(e) => setV({ ...v, body: e.target.value })}
          placeholder="What was the work, the team and the hiring process like? Don't share personal contact details." />
        {err.body && <div className="invalid-feedback">{err.body}</div>}
      </div>
      {!initial && <Turnstile action="review" onToken={setTs} resetKey={tsKey} />}
      <div className="d-flex gap-2">
        <button className="btn btn-primary" disabled={busy}>{initial ? "Save changes" : "Post review"}</button>
        {onCancel && <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

function ReviewItem({ r, slug, isOwner, reload }: { r: Review; slug: string; isOwner: boolean; reload: () => void }) {
  const { user } = useAuth();
  const toast = useToast();
  const [voted, setVoted] = useState(r.voted);
  const [helpful, setHelpful] = useState(r.helpful_count);
  const [reporting, setReporting] = useState(false);
  const [reason, setReason] = useState("");
  const [replying, setReplying] = useState(false);
  const [reply, setReply] = useState(r.response?.body || "");
  const [editing, setEditing] = useState(false);
  const cats = CATS.filter(([k]) => r.categories[k]);
  if (editing) return <div className="list-row d-block"><ReviewForm slug={slug} initial={r} onDone={() => { setEditing(false); reload(); }} onCancel={() => setEditing(false)} /></div>;
  return (
    <article className="review-item">
      <div className="d-flex justify-content-between align-items-start gap-2 flex-wrap">
        <div><Stars value={r.rating} /> <b className="ms-1">{r.title}</b></div>
        <span className={`assoc assoc-${r.association}`}><i className={`bi bi-${ASSOC_ICON[r.association]}`} /> {r.association_label}</span>
      </div>
      <p className="small text-pre-line my-2">{r.body}</p>
      <ReviewPhotos r={r} reload={reload} />
      {cats.length > 0 && (
        <div className="review-cats">{cats.map(([k, label]) => <span key={k}>{label} <b>{r.categories[k]}</b><i className="bi bi-star-fill" /></span>)}</div>
      )}
      <div className="small text-muted mt-2">{r.author} · {fmtDate(r.created_at, { day: "numeric", month: "short", year: "numeric" })}{r.edited_at && " · edited"}</div>
      {r.response && !replying && (
        <div className="review-response">
          <div className="small fw-semibold"><i className="bi bi-reply me-1" />Response from the company</div>
          <div className="small text-pre-line">{r.response.body}</div>
        </div>
      )}
      <div className="d-flex gap-2 mt-2 flex-wrap align-items-center">
        {user && !r.is_author && (
          <button type="button" className={`btn btn-sm ${voted ? "btn-primary" : "btn-outline-primary"}`} aria-pressed={voted} onClick={async () => {
            try { const x = await api<{ voted: boolean; helpful_count: number }>(`/reviews/${r.id}/helpful/`, { method: "POST" }); setVoted(x.voted); setHelpful(x.helpful_count); }
            catch (e: any) { toast(e.message, "danger"); }
          }}><i className="bi bi-hand-thumbs-up me-1" />Helpful{helpful ? ` (${helpful})` : ""}</button>
        )}
        {!user && helpful > 0 && <span className="small text-muted">{helpful} found this helpful</span>}
        {user && !r.is_author && !isOwner && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setReporting(!reporting)}><i className="bi bi-flag me-1" />Report</button>}
        {r.can_edit && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(true)}><i className="bi bi-pencil me-1" />Edit</button>}
        {r.is_author && <button type="button" className="btn btn-ghost btn-sm text-danger" onClick={async () => {
          if (!window.confirm("Delete your review? You can write a new one later.")) return;
          try { await api(`/reviews/${r.id}/`, { method: "DELETE" }); toast("Review deleted."); reload(); } catch (e: any) { toast(e.message, "danger"); }
        }}><i className="bi bi-trash me-1" />Delete</button>}
        {isOwner && !replying && <button type="button" className="btn btn-outline-primary btn-sm" onClick={() => setReplying(true)}><i className="bi bi-reply me-1" />{r.response ? "Edit reply" : "Reply publicly"}</button>}
      </div>
      {reporting && (
        <form className="d-flex gap-2 mt-2 flex-wrap" onSubmit={async (e) => {
          e.preventDefault();
          try { const x = await api<{ detail: string }>(`/reviews/${r.id}/report/`, { body: { reason } }); toast(x.detail); setReporting(false); }
          catch (ex: any) { toast(ex.message, "danger"); }
        }}>
          <select className="form-select form-select-sm w-auto" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Reason" required>
            <option value="">Why are you reporting this?</option>
            {REASONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          <button className="btn btn-sm btn-outline-danger" disabled={!reason}>Send report</button>
        </form>
      )}
      {replying && (
        <form className="mt-2" onSubmit={async (e) => {
          e.preventDefault();
          try { await api(`/reviews/${r.id}/response/`, { method: "PUT", body: { body: reply } }); toast("Reply posted."); setReplying(false); reload(); }
          catch (ex: any) { toast(ex.fields?.body || ex.message, "danger"); }
        }}>
          <textarea className="form-control form-control-sm mb-2" rows={3} maxLength={1500} value={reply} onChange={(e) => setReply(e.target.value)} placeholder="Thank the reviewer or explain what you've changed. Replies are public." aria-label="Reply" />
          <div className="d-flex gap-2">
            <button className="btn btn-primary btn-sm" disabled={!reply.trim()}>Post reply</button>
            {r.response && <button type="button" className="btn btn-ghost btn-sm text-danger" onClick={async () => { await api(`/reviews/${r.id}/response/`, { method: "DELETE" }); setReplying(false); reload(); }}>Remove reply</button>}
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setReplying(false)}>Cancel</button>
          </div>
        </form>
      )}
    </article>
  );
}

export default function CompanyReviews({ slug }: { slug: string }) {
  const { user } = useAuth();
  const [sort, setSort] = useState("recent");
  const [stars, setStars] = useState("");
  const [page, setPage] = useState(1);
  const { data, reload } = useApi<ReviewPage>(`/companies/${slug}/reviews/`, { sort, stars, page });
  const [writing, setWriting] = useState(false);
  if (!data) return <div className="card" id="reviews"><div className="card-body small text-muted">Loading reviews…</div></div>;
  const s = data.summary;
  const max = Math.max(1, ...Object.values(s.distribution));
  return (
    <div className="card" id="reviews">
      <div className="card-header d-flex justify-content-between align-items-center flex-wrap gap-2">
        <span>InternConnect reviews</span>
        <span className="small text-muted fw-normal"><i className="bi bi-shield-check me-1" />Only from students who applied here</span>
      </div>
      <div className="card-body">
        {s.count > 0 ? (
          <div className="row g-4 align-items-center">
            <div className="col-sm-4 text-center">
              <div className="review-avg">{s.average!.toFixed(1)}</div>
              <Stars value={s.average!} />
              <div className="small text-muted">{s.count} review{s.count > 1 ? "s" : ""}</div>
            </div>
            <div className="col-sm-8">
              {["5", "4", "3", "2", "1"].map((n) => (
                <button type="button" key={n} className={`dist-row ${stars === n ? "active" : ""}`} onClick={() => { setStars(stars === n ? "" : n); setPage(1); }} aria-pressed={stars === n}>
                  <span>{n}<i className="bi bi-star-fill" /></span>
                  <span className="dist-bar"><span style={{ width: `${(s.distribution[n] / max) * 100}%` }} /></span>
                  <span className="text-muted">{s.distribution[n]}</span>
                </button>
              ))}
            </div>
            {s.categories.some((c) => c.average != null) && (
              <div className="col-12">
                <div className="row g-2">
                  {s.categories.filter((c) => c.average != null).map((c) => (
                    <div className="col-sm-6" key={c.key}>
                      <div className="d-flex justify-content-between small"><span>{c.label}</span><b>{c.average!.toFixed(1)}</b></div>
                      <div className="dist-bar thin"><span style={{ width: `${(c.average! / 5) * 100}%` }} /></div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : <p className="small text-muted mb-0">No reviews yet.</p>}
      </div>

      {data.can_review && (
        <div className="card-body border-top">
          {writing ? <ReviewForm slug={slug} onDone={() => { setWriting(false); reload(); }} onCancel={() => setWriting(false)} />
            : <button type="button" className="btn btn-accent" onClick={() => setWriting(true)}><i className="bi bi-star me-1" />Write a review</button>}
        </div>
      )}
      {!user && <div className="card-body border-top small"><Link to={`/login?next=/companies/${slug}`}>Sign in</Link> as a student who applied here to write a review.</div>}
      {data.mine && <div className="border-top"><div className="px-3 pt-3 small fw-semibold text-muted">Your review</div><ReviewItem r={data.mine} slug={slug} isOwner={false} reload={reload} /></div>}

      {s.count > 0 && (
        <>
          <div className="card-body border-top d-flex gap-2 flex-wrap align-items-center py-2">
            <label className="small text-muted" htmlFor="rv-sort">Sort</label>
            <select id="rv-sort" className="form-select form-select-sm w-auto" value={sort} onChange={(e) => { setSort(e.target.value); setPage(1); }}>
              <option value="recent">Most recent</option>
              <option value="helpful">Most helpful</option>
              <option value="highest">Highest rated</option>
              <option value="lowest">Lowest rated</option>
            </select>
            {stars && <button type="button" className="chip chip-blue border-0" onClick={() => setStars("")}>{stars}★ only <i className="bi bi-x" /></button>}
          </div>
          {data.results.filter((r) => !r.is_author).map((r) => <ReviewItem key={r.id} r={r} slug={slug} isOwner={data.is_owner} reload={reload} />)}
          {data.num_pages > 1 && (
            <div className="card-body d-flex justify-content-between align-items-center">
              <button className="btn btn-sm btn-outline-primary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
              <span className="small text-muted">Page {data.page} of {data.num_pages}</span>
              <button className="btn btn-sm btn-outline-primary" disabled={page >= data.num_pages} onClick={() => setPage(page + 1)}>Next</button>
            </div>
          )}
        </>
      )}
    </div>
  );
}


/** Workplace photos on a review: shown to everyone, added/removed by the author (up to 4, metadata stripped). */
function ReviewPhotos({ r, reload }: { r: Review; reload: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const photos = r.photos || [];
  if (!photos.length && !r.is_author) return null;
  const upload = async (file: File) => {
    const body = new FormData();
    body.append("image", file);
    setBusy(true);
    try { await api(`/reviews/${r.id}/photos/`, { body }); reload(); }
    catch (e: any) { toast(e.message, "danger"); }
    finally { setBusy(false); }
  };
  return (
    <div className="review-photos mb-2">
      {photos.map((p) => (
        <span key={p.id} className="review-photo">
          <a href={mediaUrl(p.url) || p.url} target="_blank" rel="noopener noreferrer"><img src={mediaUrl(p.url) || p.url} alt="Workplace photo from this review" loading="lazy" /></a>
          {r.is_author && (
            <button type="button" className="review-photo-remove" aria-label="Remove photo" onClick={async () => { await api(`/reviews/${r.id}/photos/${p.id}/`, { method: "DELETE" }); reload(); }}>
              <i className="bi bi-x" />
            </button>
          )}
        </span>
      ))}
      {r.is_author && photos.length < 4 && (
        <label className="review-photo-add btn btn-outline-primary btn-sm">
          {busy ? <span className="spinner-border spinner-border-sm" /> : <><i className="bi bi-camera me-1" />Add photo</>}
          <input type="file" accept="image/jpeg,image/png,image/webp" hidden disabled={busy}
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) upload(f); }} />
        </label>
      )}
    </div>
  );
}
