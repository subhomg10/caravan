export function BrandMark({ light = false }: { light?: boolean }) {
  return (
    <span className={`brand-mark${light ? " brand-mark-light" : ""}`} aria-hidden="true">
      <img src="/caravan-mark.png" alt="" width="48" height="48" />
    </span>
  );
}
