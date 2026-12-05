import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";
import { fmtKm, type LatLng, type Route, type TravelMode } from "../lib/maps";
import { bearing, buildTrack, offRouteLimit, progress, shouldReroute, snap, spokenPrompt } from "../lib/navigation";

/**
 * Live turn-by-turn navigation inside InternConnect.
 *
 * Privacy: the browser's GPS is watched only between "Start" and "Exit" (or arrival); positions
 * stay in this tab except for the start point of a reroute request. Times are the router's typical
 * estimates scaled to what's left: there is no live traffic.
 */
export type NavFix = { at: LatLng; heading: number | null };

const fmtMin = (s: number) => (s < 60 ? "<1 min" : s < 3600 ? `${Math.round(s / 60)} min` : `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min`);
const clock = (s: number) => new Date(Date.now() + s * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const canSpeak = () => typeof window !== "undefined" && "speechSynthesis" in window;

export default function NavigationPanel({ route: initial, mode, target, icon, onRoute, onFix, onExit }: {
  route: Route; mode: TravelMode; target: { name: string; location: LatLng };
  icon: (type: string, modifier: string) => string;
  onRoute: (r: Route) => void;           // reroutes replace the drawn route
  onFix: (f: NavFix | null) => void;     // camera follows the user; null when navigation ends
  onExit: () => void;
}) {
  const [route, setRoute] = useState(initial);
  const track = useMemo(() => buildTrack(route), [route]);
  const [along, setAlong] = useState(0);
  const [status, setStatus] = useState<"locating" | "on" | "off" | "rerouting" | "arrived" | "denied" | "error">("locating");
  const [msg, setMsg] = useState("");
  const [voice, setVoice] = useState(canSpeak());
  const live = useRef({ track, voice, offCount: 0, lastReroute: 0, spoken: new Set<string>(), prev: null as LatLng | null });
  live.current.track = track;
  live.current.voice = voice;
  const p = progress(track, along);
  const step = track.steps[p.next];

  const say = (text: string) => {
    if (!live.current.voice || !canSpeak()) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = "en-IN";
    window.speechSynthesis.speak(u);
  };

  useEffect(() => {
    if (!("geolocation" in navigator)) { setStatus("error"); setMsg("This browser can't share its location, so live navigation isn't available."); return; }
    let wake: any = null;
    (navigator as any).wakeLock?.request?.("screen").then((w: any) => { wake = w; }).catch(() => { /* optional */ });
    say("Starting navigation");
    const id = navigator.geolocation.watchPosition(async (pos) => {
      const L = live.current;
      const at = { lat: pos.coords.latitude, lng: pos.coords.longitude };
      const s = snap(L.track, at);
      const pr = progress(L.track, s.along);
      const heading = pos.coords.heading ?? (L.prev ? bearing(L.prev, at) : null);
      L.prev = at;
      onFix({ at, heading: heading !== null && !Number.isNaN(heading) ? heading : null });
      if (pr.arrived) {
        setAlong(s.along);
        setStatus("arrived");
        say(`You have arrived at ${target.name}`);
        navigator.geolocation.clearWatch(id);
        return;
      }
      const limit = offRouteLimit(mode, pos.coords.accuracy);
      L.offCount = s.offBy > limit ? L.offCount + 1 : 0;
      if (shouldReroute(s.offBy, limit, L.offCount, Date.now() - L.lastReroute)) {
        L.lastReroute = Date.now();
        setStatus("rerouting");
        say("Rerouting");
        try {
          const r = await api<Route>("/geo/route/", { params: { from: `${at.lat},${at.lng}`, to: `${target.location.lat},${target.location.lng}`, mode } });
          L.spoken.clear();
          L.offCount = 0;
          setRoute(r);
          onRoute({ ...r, alternatives: [] });
          setAlong(0);
          setStatus("on");
        } catch {
          setStatus("off");
          setMsg("Couldn't get a new route. Head back to the blue line, or try again in a moment.");
        }
        return;
      }
      setAlong(s.along);
      setStatus(s.offBy > limit ? "off" : "on");
      // Voice prompts at fixed distances before each turn, each said once.
      const st = L.track.steps[pr.next];
      const bands = mode === "car" ? [1000, 300, 60] : [200, 50, 15];
      const band = bands.find((b, i) => pr.toNext <= b && pr.toNext > (bands[i + 1] ?? 0));
      if (st && band !== undefined && st.type !== "depart") {
        const key = `${pr.next}:${band}`;
        if (!L.spoken.has(key)) { L.spoken.add(key); say(spokenPrompt(st, pr.toNext)); }
      }
    }, (err) => {
      if (err.code === err.PERMISSION_DENIED) {
        setStatus("denied");
        setMsg("Location permission was denied, so live navigation can't follow you. Allow location for this site in your browser settings, or open the route in your maps app.");
      } else {
        setStatus("error");
        setMsg("Can't get a GPS fix right now. Move to open sky or try again.");
      }
    }, { enableHighAccuracy: true, maximumAge: 2000, timeout: 20000 });
    return () => {
      navigator.geolocation.clearWatch(id);
      wake?.release?.().catch?.(() => { /* ignore */ });
      if (canSpeak()) window.speechSynthesis.cancel();
      onFix(null);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const exit = () => onExit();

  if (status === "denied" || status === "error") {
    return (
      <div className="nav-panel" role="region" aria-label="Navigation">
        <div className="alert alert-warning small mb-3">{msg}</div>
        <button type="button" className="btn btn-outline-primary w-100" onClick={exit}>Back to route</button>
      </div>
    );
  }

  return (
    <div className="nav-panel" role="region" aria-label="Navigation">
      {status === "arrived" ? (
        <div className="nav-next arrived" role="status">
          <i className="bi bi-flag-fill" aria-hidden="true" />
          <div><div className="nav-next-dist">You've arrived</div><div className="nav-next-text">{target.name}</div></div>
        </div>
      ) : (
        <div className="nav-next" role="status" aria-live="polite">
          <i className={`bi bi-${step ? icon(step.type, step.modifier) : "arrow-up"}`} aria-hidden="true" />
          <div className="min-w-0">
            <div className="nav-next-dist">{status === "locating" ? "Finding you…" : fmtKm(p.toNext / 1000)}</div>
            <div className="nav-next-text">{status === "rerouting" ? "Finding a new route…" : step?.instruction}</div>
          </div>
        </div>
      )}
      {status === "off" && <div className="small text-danger mt-2"><i className="bi bi-exclamation-triangle me-1" />{msg || "You're off the route. Rerouting if you keep going this way."}</div>}
      {status !== "arrived" && (
        <>
          <div className="nav-stats">
            <div><b>{fmtMin(p.remaining_s)}</b><span>left</span></div>
            <div><b>{fmtKm(p.remaining_m / 1000)}</b><span>to go</span></div>
            <div><b>{clock(p.remaining_s)}</b><span>arrival</span></div>
          </div>
          <div className="progress nav-progress" role="progressbar" aria-label="Route progress" aria-valuenow={Math.round(p.fraction * 100)} aria-valuemin={0} aria-valuemax={100}>
            <div className="progress-bar" style={{ width: `${p.fraction * 100}%` }} />
          </div>
          {track.steps[p.next + 1] && step?.type !== "arrive" && (
            <div className="small text-muted mt-2 text-truncate"><i className="bi bi-arrow-return-right me-1" />Then: {track.steps[p.next + 1].instruction}</div>
          )}
        </>
      )}
      <div className="d-flex gap-2 mt-3">
        {canSpeak() && (
          <button type="button" className="btn btn-outline-primary" aria-pressed={voice} onClick={() => { setVoice(!voice); if (voice && canSpeak()) window.speechSynthesis.cancel(); }}
            aria-label={voice ? "Mute voice guidance" : "Turn on voice guidance"}>
            <i className={`bi bi-volume-${voice ? "up" : "mute"}`} />
          </button>
        )}
        <button type="button" className="btn btn-danger flex-grow-1" onClick={exit}>{status === "arrived" ? "Done" : "Exit navigation"}</button>
      </div>
      <div className="small text-muted mt-2">Typical times from OpenStreetMap routing; no live traffic. Your location is used only while navigating.</div>
    </div>
  );
}
