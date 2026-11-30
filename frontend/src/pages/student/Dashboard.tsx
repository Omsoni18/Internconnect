import { Link } from "react-router-dom";
import InternshipCard from "../../components/InternshipCard";
import { Empty, ErrorState, Loading, LogoBox, StatCard, StatusBadge } from "../../components/ui";
import { useAuth } from "../../lib/auth";
import { dayMonth, fmtDateTime, timeAgo } from "../../lib/format";
import { useApi, useDocumentTitle } from "../../lib/hooks";

export default function StudentDashboard() {
  useDocumentTitle("Dashboard");
  const { user } = useAuth();
  const { data: d, error, loading, reload } = useApi<any>("/student/dashboard/");
  if (loading && !d) return <Loading />;
  if (error || !d) return <ErrorState error={error} retry={reload} />;
  const pct = Math.round(d.completion / 5) * 5;
  return (
    <>
      <div className="card welcome mb-4">
        <div className="card-body p-4 d-flex flex-column flex-md-row gap-4 align-items-md-center">
          <div className="flex-grow-1">
            <h1 className="h3 mb-1">Hi {(user?.full_name || "there").split(" ")[0]} 👋</h1>
            <p className="mb-3">{d.completion < 100 ? "Complete your profile to stand out to recruiters." : "Your profile is complete. Recruiters can see everything they need."}</p>
            <div className="d-flex align-items-center gap-3">
              <div className="progress flex-grow-1 mw-480" role="progressbar" aria-label="Profile completion" aria-valuenow={d.completion} aria-valuemin={0} aria-valuemax={100}>
                <div className={`progress-bar pct-${pct}`} />
              </div>
              <strong>{d.completion}%</strong>
            </div>
          </div>
          <div className="d-flex gap-2 flex-wrap">
            <Link className="btn btn-accent" to="/internships"><i className="bi bi-search me-1" />Find internships</Link>
            {d.completion < 100 && <Link className="btn btn-outline-light" to="/student/profile">Complete profile</Link>}
          </div>
        </div>
      </div>
      <div className="row g-3 mb-4">
        <div className="col-6 col-xl-3"><StatCard to="/applications?status=active" icon="send" num={d.active} label="Active applications" /></div>
        <div className="col-6 col-xl-3"><StatCard to="/applications?status=shortlisted" icon="star" tone="orange" num={d.counts.shortlisted + d.counts.interview} label="Shortlisted" /></div>
        <div className="col-6 col-xl-3"><StatCard to="/interviews" icon="calendar-event" num={d.upcoming_interviews.length} label="Upcoming interviews" /></div>
        <div className="col-6 col-xl-3"><StatCard to="/applications?status=selected" icon="trophy" tone="green" num={d.counts.selected} label="Offers" /></div>
      </div>
      <div className="row g-4">
        <div className="col-xl-7">
          <div className="card h-100">
            <div className="card-header d-flex justify-content-between align-items-center">Recent applications <Link className="small fw-normal" to="/applications">View all</Link></div>
            {d.recent_applications.length ? d.recent_applications.map((a: any) => (
              <Link key={a.id} className="list-row text-decoration-none text-reset" to={`/applications/${a.id}`}>
                <LogoBox src={a.internship.company_logo} name={a.internship.company_name} />
                <div className="flex-grow-1 min-w-0"><div className="fw-semibold text-truncate">{a.internship.title}</div><div className="small text-muted">{a.internship.company_name} · Applied {timeAgo(a.created_at)}</div></div>
                <StatusBadge status={a.status} label={a.status_label} />
              </Link>
            )) : <Empty icon="send" title="No applications yet" text="Find an internship you like and apply in one click." action={<Link className="btn btn-accent" to="/internships">Browse internships</Link>} />}
          </div>
        </div>
        <div className="col-xl-5">
          <div className="card h-100">
            <div className="card-header d-flex justify-content-between align-items-center">Upcoming interviews <Link className="small fw-normal" to="/interviews">All</Link></div>
            {d.upcoming_interviews.length ? d.upcoming_interviews.map((iv: any) => {
              const dm = dayMonth(iv.scheduled_at);
              return (
                <Link key={iv.id} to="/interviews" className="list-row text-decoration-none text-reset">
                  <div className="date-block"><div className="d">{dm.d}</div><div className="m">{dm.m}</div></div>
                  <div className="flex-grow-1 min-w-0"><div className="fw-semibold text-truncate">{iv.internship_title}</div><div className="small text-muted">{fmtDateTime(iv.scheduled_at)} · {iv.mode_label}</div></div>
                  {iv.student_response === "pending" && <span className="chip chip-orange">Respond</span>}
                </Link>
              );
            }) : <Empty icon="calendar" title="Nothing scheduled" text="Interview invitations will appear here." />}
          </div>
        </div>
      </div>
      <div className="d-flex justify-content-between align-items-end mt-5 mb-3">
        <div><div className="eyebrow">Based on your preferences</div><h2 className="h4 mb-0">Recommended for you</h2></div>
        <Link className="small" to="/student/preferences"><i className="bi bi-sliders" /> Edit preferences</Link>
      </div>
      {d.recommended.length ? (
        <div className="row g-3">{d.recommended.map((i: any) => <div className="col-md-6 col-xxl-4" key={i.id}><InternshipCard i={i} /></div>)}</div>
      ) : (
        <div className="card"><Empty icon="stars" title="No matches yet" text="Set your preferred fields, city and work mode to get personalised recommendations." action={<Link className="btn btn-accent" to="/student/preferences">Set preferences</Link>} /></div>
      )}
    </>
  );
}
