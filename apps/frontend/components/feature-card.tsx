import Link from "next/link";

type FeatureCardProps = {
  href: string;
  number: string;
  title: string;
  description: string;
  glyph: string;
  tone?: "celadon" | "rose" | "blue" | "cream";
};

export function FeatureCard({ href, number, title, description, glyph, tone = "cream" }: FeatureCardProps) {
  return (
    <Link href={href} className={`feature-card tone-${tone}`}>
      <div className="feature-card-top">
        <span className="feature-number">{number}</span>
        <span className="feature-glyph" aria-hidden="true">{glyph}</span>
      </div>
      <div>
        <h3>{title}</h3>
        <p>{description}</p>
      </div>
      <span className="feature-arrow" aria-hidden="true">↗</span>
    </Link>
  );
}
