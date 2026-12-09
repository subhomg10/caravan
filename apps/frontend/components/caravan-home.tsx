"use client";

import { afterBrowserPaint } from "@/lib/after-browser-paint";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import FlexCarousel from "@/components/flex-carousel";

const featuredDestinations = [
  { src: "https://images.unsplash.com/photo-1599661046827-dacff0c0f09a?auto=format&fit=crop&w=1100&q=78", alt: "Hawa Mahal pink sandstone facade in Jaipur", title: "Jaipur", subtitle: "Rajasthan · India", href: "/local/jaipur" },
  { src: "https://images.unsplash.com/photo-1564507592333-c60657eea523?auto=format&fit=crop&w=1100&q=78", alt: "Taj Mahal reflected in water at sunrise", title: "Agra", subtitle: "Uttar Pradesh · India", href: "/local/agra" },
  { src: "https://images.unsplash.com/photo-1693074466947-f0fc0b4f44b5?auto=format&fit=crop&w=1100&q=78", alt: "Kolkata city architecture and streets", title: "Kolkata", subtitle: "West Bengal · India", href: "/local/kolkata" },
  { src: "https://images.unsplash.com/photo-1544735716-392fe2489ffa?auto=format&fit=crop&w=1100&q=78", alt: "Himalayan mountain landscape", title: "The Himalayas", subtitle: "Mountain country", href: "/explore?q=Himalayas" },
  { src: "https://images.unsplash.com/photo-1602216056096-3b40cc0c9944?auto=format&fit=crop&w=1100&q=78", alt: "Kerala backwaters and coconut palms", title: "Kerala", subtitle: "South India", href: "/explore?q=Kerala" },
  { src: "https://images.unsplash.com/photo-1512343879784-a960bf40e7f2?auto=format&fit=crop&w=1100&q=78", alt: "Goa beach and sea", title: "Goa", subtitle: "Konkan coast", href: "/explore?q=Goa" },
  { src: "https://images.unsplash.com/photo-1626621341517-bbf3d9990a23?auto=format&fit=crop&w=1100&q=78", alt: "Sikkim mountain hillside", title: "Sikkim", subtitle: "Eastern Himalayas", href: "/explore?q=Sikkim" },
];

const services = [
  { number: "01", title: "Plan a trip", kicker: "THE BIG PICTURE", copy: "Find destinations, build a day-by-day route and see what the trip may cost.", href: "/plan", symbol: "↗" },
  { number: "02", title: "Explore places", kicker: "SOMEWHERE TO START", copy: "Search cities, towns and places. Get the context before you commit.", href: "/explore", symbol: "⌖" },
  { number: "03", title: "Local finds", kicker: "OFF THE OBVIOUS ROUTE", copy: "Find food, culture, quiet corners and useful stops in the city.", href: "/local", symbol: "✳" },
  { number: "04", title: "Ask Caravan", kicker: "A TRAVEL-MINDED SECOND OPINION", copy: "Talk through a trip idea, a travel question or the details in between.", href: "/ask", symbol: "✧" },
  { number: "05", title: "Travel tools", kicker: "THE PRACTICAL DETAILS", copy: "Check destination weather, reference exchange rates and local events.", href: "/tools", symbol: "＋" },
  { number: "06", title: "My trips", kicker: "KEEP THE GOOD BITS", copy: "Return to the itineraries and trip details you have saved.", href: "/trips", symbol: "⌁" },
];

function IntroLoader() {
  return (
    <div className="caravan-intro" role="status" aria-live="polite">
      <div className="intro-topline"><span className="intro-brand-dot" /> CARAVAN <i> / </i> TRAVEL, THOUGHT THROUGH</div>
      <div className="intro-center">
        <div className="intro-flight-path"><span className="intro-flight-dot" /><svg viewBox="0 0 90 60" aria-hidden="true"><path d="M8 35 42 30 61 8 67 9 59 30 82 36 82 40 56 38 48 53 42 52 44 37 8 39Z" /></svg><span className="intro-flight-end" /></div>
        <span className="intro-kicker">MAKE ROOM FOR</span>
        <h1>somewhere <em>new.</em></h1>
        <p>A better way to find your way there.</p>
      </div>
      <div className="intro-bottom"><span>PREPARING YOUR NEXT GOOD IDEA</span><div><i /></div><span>01 / 01</span></div>
    </div>
  );
}

export function CaravanHome() {
  const router = useRouter();
  const [introVisible, setIntroVisible] = useState(true);

  useEffect(() => afterBrowserPaint(() => {
    try {
      if (window.sessionStorage.getItem("caravan_departure_intro_v2") === "yes") {
        setIntroVisible(false);
        return;
      }
    } catch { /* storage can be disabled; show the intro */ }
    setIntroVisible(true);
    const timer = window.setTimeout(() => {
      setIntroVisible(false);
      try { window.sessionStorage.setItem("caravan_departure_intro_v2", "yes"); } catch { /* storage can be disabled */ }
    }, 1750);
    return () => window.clearTimeout(timer);
  }), []);

  const dismissIntro = () => {
    setIntroVisible(false);
    try { window.sessionStorage.setItem("caravan_departure_intro_v2", "yes"); } catch { /* no-op */ }
  };

  return (
    <>
      {introVisible && <button className="caravan-intro-dismiss" type="button" onClick={dismissIntro} aria-label="Skip introduction"><IntroLoader /></button>}
      <div className="caravan-home-page">
        <section className="home-hero-new page-wrap">
          <div className="home-hero-left">
            <div className="hero-top-stamp"><span className="hero-stamp-dot" /> YOUR NEXT JOURNEY, BETTER CONSIDERED <span>EST. FOR THE CURIOUS</span></div>
            <span className="hero-edition">THE TRAVEL COMPANION / 001</span>
            <h1>Make room<br />for <em>somewhere</em><br />new<span className="hero-period">.</span></h1>
            <p className="hero-new-copy">Find the place. Figure out the details. Make a trip that feels like yours — with thoughtful routes, real places and a budget that makes sense.</p>
            <div className="hero-new-actions"><Link href="/plan" className="hero-primary-cta">Start planning <span>↗</span></Link><Link href="/explore" className="hero-secondary-cta">Explore destinations <span>↗</span></Link></div>
            <div className="hero-proof-row"><span>01 <i>DESTINATIONS</i></span><b /> <span>02 <i>ROUTES</i></span><b /> <span>03 <i>LOCAL DETAILS</i></span></div>
          </div>
          <div className="home-hero-right">
            <div className="hero-photo-main" role="img" aria-label="A winding mountain road through dramatic Himalayan scenery" />
            <div className="hero-photo-inset" role="img" aria-label="A quiet scenic landscape" />
            <div className="hero-photo-index"><span>FIELD FRAME / 01</span><strong>THE ROAD IS PART<br />OF THE REASON.</strong><i>CARAVAN / JOURNAL</i></div>
            <div className="hero-coordinate">26°43&apos; N&nbsp; 88°25&apos; E <span>—&nbsp; A PLACE TO BEGIN</span></div>
            <svg className="hero-route-line" viewBox="0 0 500 340" fill="none" aria-hidden="true"><path d="M16 314C76 279 58 228 136 216s93-91 168-69 110 10 177-126" stroke="currentColor" strokeWidth="1.4" strokeDasharray="4 8"/><circle cx="16" cy="314" r="5" fill="currentColor"/><circle cx="481" cy="21" r="5" fill="currentColor"/></svg>
          </div>
          <div className="home-hero-bottom-note"><span>LESS FIGURING OUT. MORE FINDING YOUR WAY.</span><span>SCROLL TO EXPLORE <i>↓</i></span></div>
        </section>

        <section className="home-featured-section">
          <div className="page-wrap featured-head"><div><span className="eyebrow"><span className="eyebrow-dot" /> A FEW PLACES TO GET YOU THINKING</span><h2>Somewhere worth<br /><em>taking the long way.</em></h2></div><p>Swipe through a few starting points. Pick one to open its local guide, or let Caravan help you decide where to go next.</p></div>
          <div className="page-wrap home-carousel-shell"><FlexCarousel items={featuredDestinations} preset="ribbon" intro="rise" fit="landscape" cardHeight={0.52} gap={14} radius={16} squeeze={0.12} focusOnClick captions onSelect={(_, item) => { if (item.href) router.push(item.href); }} /></div>
          <div className="page-wrap featured-foot"><span>IMAGE STUDIES / UNSPLASH PHOTOGRAPHY</span><Link href="/explore">Find your own destination <b>↗</b></Link></div>
        </section>

        <section className="home-services-section page-wrap">
          <div className="services-heading-new"><div><span className="eyebrow"><span className="eyebrow-dot" /> WHAT YOU CAN DO WITH CARAVAN</span><h2>One companion.<br /><em>Every part of the trip.</em></h2></div><p>From that first “where should we go?” to finding a quiet café once you arrive. Each service has its own space, built around one clear job.</p></div>
          <div className="home-service-grid-new">{services.map((service) => <Link className="home-service-card-new" href={service.href} key={service.number}><div className="home-service-card-top"><span>{service.number} / {service.kicker}</span><b aria-hidden="true">{service.symbol}</b></div><h3>{service.title}</h3><p>{service.copy}</p><span className="home-service-open">OPEN SERVICE <i>↗</i></span></Link>)}</div>
        </section>

        <section className="home-local-feature">
          <div className="page-wrap local-feature-inner"><div className="local-feature-copy"><span className="eyebrow"><span className="eyebrow-dot" /> THE LOCAL LAYER</span><h2>Know a city<br />past its <em>postcards.</em></h2><p>Choose Kolkata, Jaipur, Darjeeling or somewhere else. Find the smaller places, local food, markets, culture and calm corners around the city centre.</p><Link href="/local" className="hero-primary-cta">Explore local places <span>↗</span></Link></div><div className="local-feature-image"><span>LOCAL NOTES / 02</span><strong>THE GOOD STUFF<br />IS OFTEN<br /><em>JUST A TURN AWAY.</em></strong><i>CARAVAN / CITY GUIDE</i></div></div>
        </section>

        <section className="home-closing page-wrap"><span className="eyebrow"><span className="eyebrow-dot" /> YOUR NEXT GOOD IDEA STARTS HERE</span><h2>Go somewhere<br /><em>that stays with you.</em></h2><Link href="/plan" className="hero-primary-cta">Build your journey <span>↗</span></Link></section>
      </div>
    </>
  );
}
