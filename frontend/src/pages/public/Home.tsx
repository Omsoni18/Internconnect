import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import InternshipCard from "../../components/InternshipCard";
import { Empty } from "../../components/ui";
import { useApi, useDocumentTitle } from "../../lib/hooks";
import type { Category, InternshipCard as Card } from "../../lib/types";

interface HomeData {
  stats: { internships: number; companies: number; remote: number; fields: number };
  categories: (Category & { live_count: number })[];
  latest: Card[];
  top_cities: { id: number; name: string; count: number }[];
}

export default function Home() {
  useDocumentTitle("");
  const { data } = useApi<HomeData>("/home/");
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [loc, setLoc] = useState("");
  const n = (v?: number) => (v ?? 0).toLocaleString("en-IN");

  return (
    <>
      <section className="hero pt-5 pb-5">
        <div className="hero-grid" />
        <div className="container position-relative py-lg-4">
          <div className="row align-items-center g-5">
            <div className="col-lg-7">
              <span className="hero-pill mb-3"><i className="bi bi-patch-check-fill text-warning" /> Every company is document-verified</span>
              <h1 className="mb-3">Your first step into a career, <span className="accent-word">close to home.</span></h1>
              <p className="lead mb-4">Discover internships from verified companies near your city, in every academic stream: engineering, commerce, law, pharmacy, design, hospitality and more.</p>
              <form className="hero-search" role="search" onSubmit={(e) => { e.preventDefault(); nav(`/internships?${new URLSearchParams({ ...(q && { q }), ...(loc && { location: loc }) })}`); }}>
                <div className="d-flex flex-column flex-md-row align-items-stretch">
                  <label className="visually-hidden" htmlFor="hero-q">Search internships</label>
                  <div className="d-flex align-items-center flex-grow-1 ps-2"><i className="bi bi-search text-muted" />
                    <input id="hero-q" className="form-control" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Title, skill or company" />
                  </div>
                  <div className="divider d-none d-md-block" />
                  <label className="visually-hidden" htmlFor="hero-loc">Location</label>
                  <div className="d-flex align-items-center ps-2"><i className="bi bi-geo-alt text-muted" />
                    <input id="hero-loc" className="form-control" value={loc} onChange={(e) => setLoc(e.target.value)} placeholder="City or 'remote'" />
                  </div>
                  <button className="btn btn-accent btn-lg m-1" type="submit">Search</button>
                </div>
              </form>
              <div className="d-flex flex-wrap gap-2 mt-3">
                <Link className="hero-pill hero-pill-accent" to="/map"><i className="bi bi-map" /> Explore companies on map</Link>
                <Link className="hero-pill" to="/internships?work_mode=remote"><i className="bi bi-house" /> Work from home</Link>
                <Link className="hero-pill" to="/internships?paid=paid&sort=stipend"><i className="bi bi-cash-coin" /> Highest paying</Link>
                <Link className="hero-pill" to="/internships?experience=fresher"><i className="bi bi-stars" /> For freshers</Link>
                <Link className="hero-pill" to="/internships?internship_type=part_time"><i className="bi bi-hourglass-split" /> Part-time</Link>
              </div>
            </div>
            <div className="col-lg-5">
              <div className="row g-3 hero-stats text-center text-lg-start">
                <div className="col-4 col-lg-6"><div className="num">{n(data?.stats?.internships)}</div><div className="lbl">Open internships</div></div>
                <div className="col-4 col-lg-6"><div className="num">{n(data?.stats?.companies)}</div><div className="lbl">Verified companies</div></div>
                <div className="col-4 col-lg-6"><div className="num">{n(data?.stats?.fields)}</div><div className="lbl">Academic fields</div></div>
                <div className="col-6 d-none d-lg-block"><div className="num">{n(data?.stats?.remote)}</div><div className="lbl">Remote roles</div></div>
              </div>
              {!!data?.top_cities.length && (
                <div className="mt-4">
                  <div className="small text-uppercase fw-bold mb-2 text-white-50">Popular cities</div>
                  <div className="d-flex flex-wrap gap-2">
                    {data.top_cities.map((c) => (
                      <Link key={c.id} className="hero-pill" to={`/internships?city=${c.id}`}>{c.name} <span className="opacity-75">· {c.count}</span></Link>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      <section className="container py-5">
        <div className="d-flex justify-content-between align-items-end mb-4">
          <div><div className="eyebrow mb-1">Explore by field</div><h2 className="h3 mb-0">Internships for every stream</h2></div>
          <Link className="d-none d-md-inline fw-semibold" to="/internships">View all <i className="bi bi-arrow-right" /></Link>
        </div>
        <div className="row g-3">
          {(data?.categories || []).map((c) => (
            <div className="col-6 col-md-4 col-xl-3" key={c.id}>
              <Link className="category-tile" to={`/internships?category=${c.slug}`}>
                <span className="ico"><i className={`bi bi-${c.icon}`} /></span>
                <span><span className="name d-block">{c.name}</span><span className="count">{c.live_count} open</span></span>
              </Link>
            </div>
          ))}
          {!data && Array.from({ length: 8 }).map((_, i) => <div key={i} className="col-6 col-md-4 col-xl-3"><div className="skeleton" style={{ height: 78 }} /></div>)}
        </div>
      </section>

      <section className="bg-white border-top border-bottom py-5">
        <div className="container">
          <div className="d-flex justify-content-between align-items-end mb-4">
            <div><div className="eyebrow mb-1">Fresh opportunities</div><h2 className="h3 mb-0">Latest internships</h2></div>
            <Link className="fw-semibold" to="/internships?sort=latest">See more <i className="bi bi-arrow-right" /></Link>
          </div>
          {data && data.latest.length === 0 ? (
            <Empty icon="briefcase" title="New internships are on their way" text="Verified companies are setting up their listings. Create your profile now and apply the moment they go live." action={<Link className="btn btn-accent" to="/signup">Create your profile</Link>} />
          ) : (
            <div className="row g-3">
              {(data?.latest || []).map((i) => <div className="col-md-6 col-lg-4" key={i.id}><InternshipCard i={i} /></div>)}
            </div>
          )}
        </div>
      </section>

      <section className="container py-5">
        <div className="row g-4 align-items-center">
          <div className="col-lg-5">
            <div className="eyebrow mb-1">How it works</div>
            <h2 className="h3 mb-4">From profile to offer in four steps</h2>
            <div className="d-grid gap-3">
              {[
                ["Build your profile", "Education, skills, projects and a resume, once."],
                ["Set your preferences", "Field, city, distance, stipend, duration and work mode."],
                ["Apply in one click", "Track every application from applied to selected."],
                ["Interview & join", "Confirm interview slots and add them to your calendar."],
              ].map(([t, d], i) => (
                <div className="d-flex gap-3" key={t}><span className="step-num">{i + 1}</span><div><strong>{t}</strong><div className="text-muted small">{d}</div></div></div>
              ))}
            </div>
          </div>
          <div className="col-lg-7">
            <div className="row g-3">
              {[
                ["shield-check", "Verified employers only", "Companies submit GST / incorporation documents that our team reviews before any listing goes live."],
                ["geo", "Near you, really", "Distance-based search shows opportunities within 5 to 250 km of your city."],
                ["mortarboard", "Every academic field", "Not just tech. Find roles in law, pharmacy, finance, HR, architecture and hospitality."],
                ["cash-stack", "Never pay to apply", "Listings that ask for fees are removed. Report them in one click."],
              ].map(([ic, t, d]) => (
                <div className="col-sm-6" key={t}><div className="card h-100 feature"><div className="card-body"><div className="ico mb-3"><i className={`bi bi-${ic}`} /></div><h3 className="h6">{t}</h3><p className="text-muted small mb-0">{d}</p></div></div></div>
              ))}
            </div>
          </div>
        </div>
      </section>

      <section className="container pb-5">
        <div className="cta-band p-4 p-lg-5 d-flex flex-column flex-lg-row align-items-lg-center justify-content-between gap-3">
          <div>
            <h2 className="h3 mb-2">Hiring interns?</h2>
            <p className="mb-0">Post free listings, screen applicants, schedule interviews and hire, all from one dashboard.</p>
          </div>
          <Link className="btn btn-accent btn-lg" to="/signup?role=company">Post internships &amp; jobs</Link>
        </div>
      </section>
    </>
  );
}
