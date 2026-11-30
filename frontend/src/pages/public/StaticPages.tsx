import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { PageHeader } from "../../components/ui";
import { useDocumentTitle } from "../../lib/hooks";

function Page({ title, sub, children }: { title: string; sub: string; children: ReactNode }) {
  useDocumentTitle(title);
  return (
    <>
      <PageHeader title={title} sub={sub} />
      <div className="container pull-up pb-5">
        <div className="card mw-760 mx-auto"><div className="card-body p-4 p-lg-5 prose">{children}</div></div>
      </div>
    </>
  );
}

export function About() {
  return (
    <Page title="About InternConnect" sub="Connecting students, freshers and companies across India.">
      <p>InternConnect is a local internship discovery and recruitment platform. We help college students and freshers from every academic stream find internships close to where they live, and help companies of every size find motivated interns.</p>
      <h2 className="h5 mt-4">What makes us different</h2>
      <ul>
        <li><strong>Every field.</strong> Engineering, computer science, commerce, finance, management, HR, marketing, pharmacy, healthcare, law, science, design, architecture, hospitality and more.</li>
        <li><strong>Local first.</strong> Distance-aware search across Indian cities, plus remote and hybrid roles.</li>
        <li><strong>Verified companies.</strong> Employers submit registration documents before their listings go live.</li>
        <li><strong>Free for students.</strong> Students never pay to apply.</li>
      </ul>
    </Page>
  );
}

export function Safety() {
  return (
    <Page title="Trust & safety" sub="How we keep InternConnect safe for students.">
      <h2 className="h5">Company verification</h2>
      <p>Before a company can publish an internship it submits its legal name, GSTIN or CIN, an official domain email and a government registration document. Our team reviews each submission manually.</p>
      <h2 className="h5 mt-4">Students never pay</h2>
      <p>No genuine internship asks for a registration, training or security fee. If a company asks you for money, use the <strong>Report</strong> button on the listing or company page. Listings with several open reports are hidden automatically for review.</p>
      <h2 className="h5 mt-4">Your data</h2>
      <p>Resumes are stored privately. Only you, companies you have applied to, and InternConnect administrators can download them, and every company download is logged.</p>
    </Page>
  );
}

export function Privacy() {
  return (
    <Page title="Privacy policy" sub="What we collect and why.">
      <p className="text-muted small">Template policy. Review with legal counsel before launch, including obligations under India's Digital Personal Data Protection Act, 2023.</p>
      <h2 className="h5">Information we collect</h2>
      <ul><li>Account details: name, email, mobile number, and Google profile basics if you sign in with Google.</li><li>Profile details you add: education, skills, projects, experience, preferences and resumes.</li><li>Activity: applications, interviews, notifications and security logs (IP address, sign-in events).</li></ul>
      <h2 className="h5 mt-4">How we use it</h2>
      <p>To run the service: matching you with internships, sharing your application with the companies you apply to, sending notifications, preventing fraud and keeping the platform secure.</p>
      <h2 className="h5 mt-4">Sharing</h2>
      <p>Your profile and resume are shared only with companies you apply to. We use processors for hosting, email, SMS and file storage. We do not sell personal data.</p>
      <h2 className="h5 mt-4">Your choices</h2>
      <p>You can edit your profile, turn off email notifications, or deactivate your account at any time from Settings.</p>
    </Page>
  );
}

export function Terms() {
  return (
    <Page title="Terms of use" sub="The rules for using InternConnect.">
      <p className="text-muted small">Template terms. Review with legal counsel before launch.</p>
      <ol>
        <li>You must provide accurate information in your profile, applications and company listings.</li>
        <li>Companies must not charge candidates any fee and must comply with applicable labour laws and stipend commitments.</li>
        <li>Listings must describe genuine internship opportunities. Misleading, discriminatory or fraudulent listings will be removed and the account suspended.</li>
        <li>Do not scrape, overload or attempt to bypass the platform's security controls.</li>
        <li>InternConnect may suspend accounts that violate these terms or receive credible reports of abuse.</li>
      </ol>
    </Page>
  );
}

export function NotFound() {
  useDocumentTitle("Page not found");
  return (
    <div className="container py-5">
      <div className="empty py-5">
        <div className="ico"><i className="bi bi-compass" /></div>
        <div className="eyebrow">Error 404</div>
        <h1 className="h3 mt-2">Page not found</h1>
        <p className="text-muted">The page you're looking for doesn't exist or has been removed.</p>
        <Link className="btn btn-primary me-2" to="/">Go home</Link>
        <Link className="btn btn-outline-primary" to="/internships">Browse internships</Link>
      </div>
    </div>
  );
}
