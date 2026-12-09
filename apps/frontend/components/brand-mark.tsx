import Image from "next/image";
export function BrandMark({ light = false }: { light?: boolean }) {
  return (
    <span className={`brand-mark${light ? " brand-mark-light" : ""}`} aria-hidden="true">
      <Image src="/caravan-mark.png" alt="" width={48} height={48} unoptimized />
    </span>
  );
}
