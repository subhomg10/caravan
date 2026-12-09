import type { Metadata } from "next";
import Link from "next/link";
import { DestinationSearch } from "@/components/destination-search";
import { ResolvedDestination } from "@/components/resolved-destination";

export const metadata: Metadata = { title: "Explore destinations" };

type SearchParams = Promise<{ [key: string]: string | string[] | undefined }>;

export default async function ExplorePage({ searchParams }: { searchParams: SearchParams }) {
  const params = await searchParams;
  const getFirst = (value: string | string[] | undefined) => Array.isArray(value) ? value[0] : value;
  const placeId = getFirst(params.place_id);
  const sessionToken = getFirst(params.session_token);
  const languageCode = getFirst(params.language_code) || "en";
  const initialQuery = getFirst(params.q) || "";

  return (
    <section className="destination-explore page-wrap">
      <div className="destination-explore-intro">
        <span className="eyebrow"><span className="eyebrow-dot" /> THE WORLD, A LITTLE CLOSER</span>
        <h1>Somewhere<br /><em>on your mind?</em></h1>
        <p>Search a city, a small town, a neighbourhood, an address or a landmark. We resolve the place you choose, then show what the available data can actually confirm.</p>
        <DestinationSearch initialQuery={initialQuery} />
        <p className="destination-search-footnote">No fixed city catalogue. Search results come from the configured live destination provider.</p>
      </div>

      {placeId ? (
        <ResolvedDestination placeId={placeId} sessionToken={sessionToken} languageCode={languageCode} />
      ) : (
        <div className="destination-explore-aside" aria-hidden="true">
          <span className="aside-index">FIELD NOTE / 02</span>
          <div className="destination-orbit destination-orbit-one" />
          <div className="destination-orbit destination-orbit-two" />
          <div className="destination-marker destination-marker-one">01</div>
          <div className="destination-marker destination-marker-two">02</div>
          <div className="destination-aside-note"><small>START WITH A PLACE</small><strong>Big city.<br />Quiet corner.<br />Anywhere.</strong><i>CARAVAN / EXPLORE</i></div>
          <span className="aside-coordinate">NO CITY LIST. JUST A STARTING POINT.</span>
        </div>
      )}
      <Link href="/" className="text-link destination-back-link">Back to the beginning <span aria-hidden="true">↗</span></Link>
    </section>
  );
}
