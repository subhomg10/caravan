import Link from "next/link";

export function FeaturePage({
  eyebrow,
  title,
  description,
  phase,
  next,
}: {
  eyebrow: string;
  title: string;
  description: string;
  phase: string;
  next: string;
}) {
  return (
    <section className="feature-page page-wrap">
      <div className="feature-page-copy">
        <span className="eyebrow"><span className="eyebrow-dot" /> {eyebrow}</span>
        <h1>{title}</h1>
        <p className="feature-page-lede">{description}</p>
        <div className="build-note">
          <span className="build-note-kicker">CARAVAN BUILD · {phase}</span>
          <h2>This space is being connected.</h2>
          <p>{next}</p>
          <div className="build-progress"><span /></div>
          <span className="build-progress-label">Foundation slice · in progress</span>
        </div>
        <Link href="/" className="text-link">Back to the beginning <span aria-hidden="true">↗</span></Link>
      </div>
      <div className="feature-page-art" aria-hidden="true">
        <div className="art-orbit orbit-one" />
        <div className="art-orbit orbit-two" />
        <div className="art-sun" />
        <div className="art-route route-one" />
        <div className="art-route route-two" />
        <div className="art-pin pin-one"><span /></div>
        <div className="art-pin pin-two"><span /></div>
        <div className="art-postcard"><small>THE NEXT CHAPTER</small><strong>Somewhere<br />worth going.</strong><i>CARAVAN · FIELD NOTES</i></div>
      </div>
    </section>
  );
}
