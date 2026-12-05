// No import from ./ui (a client module): the logo is also drawn by server-rendered pages.
const cx = (...p: (string | false | undefined)[]) => p.filter(Boolean).join(" ");

/** The mark: an activity pulse across a camera's aperture. The gradient is CSS, not an SVG <linearGradient>:
 *  that needs an id, and with the same id twice on a page (sidebar and top bar), a copy whose first id
 *  sits in a hidden sidebar is drawn without its fill. */
export function LogoMark({ size = 32, className }: { size?: number; className?: string }) {
  return (
    <span
      aria-hidden
      className={cx("inline-flex shrink-0 rounded-[25%] bg-gradient-to-br from-[#7d6bff] to-[#4a35c8]", className)}
      style={{ width: size, height: size }}
    >
      <svg width={size} height={size} viewBox="0 0 32 32">
        <circle cx="16" cy="16" r="9.5" fill="none" stroke="#fff" strokeOpacity="0.35" strokeWidth="1.5" />
        <path
          d="M5.5 16.5h5.2l2.3-4.8 3.7 9.3 2.5-5.6h7.3"
          fill="none"
          stroke="#fff"
          strokeWidth="2.1"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </span>
  );
}

/** Mark and name. `tone="dark"` for the navy sidebar and panels. */
export function Logo({ tone = "light", className }: { tone?: "light" | "dark"; className?: string }) {
  return (
    <span className={cx("inline-flex items-center gap-2.5", className)}>
      <LogoMark />
      <span className={cx("text-[15px] font-semibold tracking-tight whitespace-nowrap", tone === "dark" ? "text-white" : "text-ink")}>
        Office Activity Tracker
      </span>
    </span>
  );
}
