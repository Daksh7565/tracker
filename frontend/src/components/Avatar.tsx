"use client";

import useSWR from "swr";

import { thumbnailUrl } from "@/lib/api";

import { cx } from "./ui";

/** The person's face thumbnail (from their first good face), or their number when there is none. */
export function Avatar({
  personId,
  label,
  hasThumbnail = true,
  size = 40,
  className,
}: {
  personId: string | null;
  label: string;
  hasThumbnail?: boolean;
  size?: number;
  className?: string;
}) {
  const { data: url } = useSWR(personId && hasThumbnail ? ["thumb", personId] : null, ([, id]) => thumbnailUrl(id), {
    revalidateOnFocus: false,
  });
  const initials = label.replace(/^Person\s+/i, "") || "?";
  return (
    <div
      className={cx("shrink-0 overflow-hidden rounded-full bg-wash text-ink-2", className)}
      style={{ width: size, height: size }}
    >
      {url ? (
        // A blob URL from an authorised fetch; next/image can't load those in a static export.
        // eslint-disable-next-line @next/next/no-img-element
        <img src={url} alt={`${label}'s face`} className="size-full object-cover" />
      ) : (
        <div className="flex size-full items-center justify-center font-semibold" style={{ fontSize: size * 0.36 }}>
          {initials}
        </div>
      )}
    </div>
  );
}
