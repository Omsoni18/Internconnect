import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import PlaceField from "./PlaceField";
import { useToast } from "./toast";
import Turnstile from "./Turnstile";

/**
 * Suggest a change to the map. Nothing changes until an admin reviews it.
 * - on a company / office: wrong location, wrong information, or a new branch (company only)
 * - from the map sidebar: a missing company or office
 */
type About = { company?: string; place?: string; name: string } | null;
type Kind = "location" | "incorrect" | "branch" | "missing_company";

const LABELS: Record<Kind, string> = {
  location: "The pin is in the wrong place",
  incorrect: "Information is wrong or outdated",
  branch: "Add another office / branch",
  missing_company: "A company or office is missing",
};

export default function SuggestEdit({ about, onDone }: { about: About; onDone?: () => void }) {
  const { user } = useAuth();
  const toast = useToast();
  const kinds: Kind[] = about ? (about.company ? ["location", "incorrect", "branch"] : ["location", "incorrect"]) : ["missing_company"];
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<Kind>(kinds[0]);
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [website, setWebsite] = useState("");
  const [details, setDetails] = useState("");
  const [spot, setSpot] = useState<{ label: string; lat: number; lng: number } | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [tsKey, setTsKey] = useState(0);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});

  if (!user) {
    return <Link className="btn btn-link btn-sm p-0" to="/login"><i className="bi bi-pencil-square me-1" />Sign in to suggest an edit</Link>;
  }
  if (!open) {
    return (
      <button type="button" className="btn btn-link btn-sm p-0" onClick={() => setOpen(true)}>
        <i className="bi bi-pencil-square me-1" />{about ? "Suggest an edit" : "Suggest a missing company"}
      </button>
    );
  }
  const needsSpot = kind !== "incorrect";
  const needsName = kind === "branch" || kind === "missing_company";

  const submit = async () => {
    setBusy(true);
    setErrors({});
    try {
      await api("/map/contributions/", { body: {
        kind, company: about?.company || null, place: about?.place || null, name: needsName ? name.trim() : "",
        address: address.trim(), website: website.trim(), details: details.trim(),
        latitude: spot ? spot.lat.toFixed(6) : null, longitude: spot ? spot.lng.toFixed(6) : null, turnstile_token: token,
      } });
      toast("Thanks! An admin will review your suggestion.");
      setOpen(false);
      onDone?.();
    } catch (e: any) {
      const d = e.data || {};
      setErrors(Object.fromEntries(Object.entries(d).filter(([k]) => k !== "code").map(([k, v]) => [k, Array.isArray(v) ? v.join(" ") : String(v)])));
      if (!Object.keys(d).length) toast(e.message, "danger");
      setTsKey((n) => n + 1);
    } finally { setBusy(false); }
  };

  return (
    <form className="suggest-edit card card-body p-3 mt-2" noValidate onSubmit={(e) => { e.preventDefault(); submit(); }} aria-label="Suggest an edit">
      <div className="fw-semibold mb-2">{about ? `Suggest an edit to ${about.name}` : "Suggest a missing company"}</div>
      {kinds.length > 1 && (
        <div className="mb-2" role="radiogroup" aria-label="What's wrong?">
          {kinds.map((k) => (
            <div className="form-check" key={k}>
              <input className="form-check-input" type="radio" id={`sg-${k}`} checked={kind === k} onChange={() => setKind(k)} />
              <label className="form-check-label small" htmlFor={`sg-${k}`}>{LABELS[k]}</label>
            </div>
          ))}
        </div>
      )}
      {needsName && (
        <div className="mb-2">
          <label className="form-label small" htmlFor="sg-name">{kind === "branch" ? "Office name" : "Company name"}</label>
          <input id="sg-name" className={`form-control form-control-sm ${errors.name ? "is-invalid" : ""}`} maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
          {errors.name && <div className="invalid-feedback">{errors.name}</div>}
        </div>
      )}
      {needsSpot && (
        <div className="mb-2">
          <PlaceField label={kind === "location" ? "Where it really is" : "Where it is"} withMapResults value=""
            placeholder="Search the address, area or landmark" error={errors.latitude}
            onChange={(_id, p) => setSpot(p ? { label: p.name, lat: p.lat, lng: p.lng } : null)} />
          {spot && <div className="small text-muted">Selected: {spot.label} ({spot.lat.toFixed(5)}, {spot.lng.toFixed(5)})</div>}
        </div>
      )}
      {needsName && (
        <>
          <div className="mb-2"><label className="form-label small" htmlFor="sg-addr">Address (optional)</label>
            <input id="sg-addr" className="form-control form-control-sm" maxLength={255} value={address} onChange={(e) => setAddress(e.target.value)} /></div>
          <div className="mb-2"><label className="form-label small" htmlFor="sg-web">Website (optional)</label>
            <input id="sg-web" type="url" className={`form-control form-control-sm ${errors.website ? "is-invalid" : ""}`} value={website} onChange={(e) => setWebsite(e.target.value)} placeholder="https://" />
            {errors.website && <div className="invalid-feedback">{errors.website}</div>}</div>
        </>
      )}
      <div className="mb-2">
        <label className="form-label small" htmlFor="sg-details">{kind === "incorrect" ? "What's wrong?" : "Anything else (optional)"}</label>
        <textarea id="sg-details" className={`form-control form-control-sm ${errors.details ? "is-invalid" : ""}`} rows={2} maxLength={1000} value={details} onChange={(e) => setDetails(e.target.value)} />
        {errors.details && <div className="invalid-feedback">{errors.details}</div>}
      </div>
      <Turnstile action="contribution" onToken={setToken} resetKey={tsKey} />
      {errors.detail && <div className="small text-danger mb-2">{errors.detail}</div>}
      <div className="d-flex gap-2">
        <button className="btn btn-primary btn-sm" disabled={busy}>{busy && <span className="spinner-border spinner-border-sm me-1" />}Send suggestion</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  );
}
