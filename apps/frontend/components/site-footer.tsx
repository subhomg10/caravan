import Link from "next/link";

export function SiteFooter() {
  return (
    <footer className="site-footer">
      <div className="page-wrap footer-inner">
        <Link href="/" className="footer-logo-plaque" aria-label="Caravan home">
          <img src="/caravan-logo.png" alt="Caravan — Explore, plan, discover" width="180" height="132" />
        </Link>
        <p>Good places. Thoughtful routes. A budget that makes sense.</p>
        <span className="footer-note">Plan less blindly. Go more freely.</span>
      </div>
    </footer>
  );
}
