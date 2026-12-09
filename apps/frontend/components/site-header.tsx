"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { BrandMark } from "@/components/brand-mark";

const links = [
  { href: "/explore", label: "Explore" },
  { href: "/local", label: "Local finds" },
  { href: "/stay", label: "Lodging & Fooding" },
  { href: "/ask", label: "Ask Caravan" },
  { href: "/tools", label: "Travel tools" },
  { href: "/trips", label: "My trips" },
  { href: "/play", label: "Play" },
];

export function SiteHeader() {
  const pathname = usePathname();
  return <SiteHeaderNavigation key={pathname} pathname={pathname} />;
}

function SiteHeaderNavigation({ pathname }: { pathname: string }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [hidden, setHidden] = useState(false);

  useEffect(() => {
    let lastY = window.scrollY;
    let ticking = false;
    const onScroll = () => {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(() => {
        const currentY = window.scrollY;
        if (menuOpen || currentY < 48 || currentY < lastY - 7) setHidden(false);
        else if (currentY > 130 && currentY > lastY + 7) setHidden(true);
        lastY = currentY;
        ticking = false;
      });
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [menuOpen]);

  return (
    <header className={`site-header${hidden && !menuOpen ? " is-hidden" : ""}`}>
      <div className="nav-wrap page-wrap">
        <Link href="/" className="brand" aria-label="Caravan home" onClick={() => setMenuOpen(false)}>
          <BrandMark />
          <span>CARAVAN</span>
        </Link>
        <button
          className={`mobile-menu-button${menuOpen ? " is-open" : ""}`}
          type="button"
          aria-label={menuOpen ? "Close navigation" : "Open navigation"}
          aria-expanded={menuOpen}
          aria-controls="primary-navigation"
          onClick={() => setMenuOpen((open) => !open)}
        >
          <span /><span />
        </button>
        <nav id="primary-navigation" className={`primary-nav${menuOpen ? " is-open" : ""}`} aria-label="Primary navigation">
          {links.map((link) => {
            const active = pathname === link.href || pathname.startsWith(`${link.href}/`);
            return (
              <Link key={link.href} href={link.href} className={active ? "nav-link active" : "nav-link"}
                aria-current={active ? "page" : undefined} onClick={() => setMenuOpen(false)}>
                {link.label}
              </Link>
            );
          })}
          <Link href="/plan" className={`nav-ask${pathname === "/plan" ? " active" : ""}`} onClick={() => setMenuOpen(false)}>
            Plan a trip <span aria-hidden="true">↗</span>
          </Link>
        </nav>
      </div>
    </header>
  );
}
