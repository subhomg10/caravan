import type { Metadata } from "next";

export const metadata: Metadata = { title: "Paper Trails — Mini game" };

export default function PlayPage() {
  return (
    <section className="play-page page-wrap">
      <div className="play-heading"><span className="eyebrow"><span className="eyebrow-dot" /> THE LITTLE DETOUR / 01</span><h1>Take the scenic<br /><em>way around.</em></h1><p>Take a short break between planning and packing. Paper Trails is an independent browser game, hosted externally.</p></div>
      <div className="play-game-shell"><div className="play-game-top"><span>PAPER TRAILS</span><span>EXTERNAL MINI GAME</span></div><iframe src="https://xikhar.github.io/papertrails/" title="Paper Trails mini game" loading="lazy" allow="fullscreen; gamepad; autoplay" referrerPolicy="strict-origin-when-cross-origin" /><div className="play-game-bottom"><span>WASD / CLICK TO MOVE · SHIFT TO RUN · CTRL TO WALK · TAB FOR MAP</span><a href="https://xikhar.github.io/papertrails/" target="_blank" rel="noreferrer">Open game in a new tab ↗</a></div></div>
      <p className="play-note">The game is hosted by its creator. If the host prevents embedding in this page, use “Open game in a new tab” to play directly.</p>
    </section>
  );
}
