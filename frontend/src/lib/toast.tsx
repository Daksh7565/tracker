"use client";

// Small notices in the corner: "Started Desk A", "Desk A ended: the camera stopped sending pictures".
// They add to what the page shows, never replace it: anything a toast says can also be found on a page.

import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";

import { cx } from "@/components/ui";

type Tone = "success" | "error" | "info";
type Toast = { id: number; tone: Tone; title: string; body?: string };
type Show = (t: Omit<Toast, "id">) => void;

const ToastContext = createContext<Show>(() => {});

export const useToast = () => useContext(ToastContext);

const ICON = { success: CheckCircle2, error: AlertCircle, info: Info };
const ICON_COLOR = { success: "text-good", error: "text-critical", info: "text-brand" };
const LIFE_MS = { success: 4000, info: 6000, error: 9000 };

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const next = useRef(1);
  const dismiss = useCallback((id: number) => setToasts((ts) => ts.filter((t) => t.id !== id)), []);
  const show = useCallback<Show>((t) => {
    const id = next.current++;
    setToasts((ts) => [...ts.slice(-3), { ...t, id }]); // at most 4 on screen
  }, []);
  const value = useMemo(() => show, [show]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed right-4 bottom-4 z-50 flex w-[min(380px,calc(100vw-2rem))] flex-col gap-2">
        {toasts.map((t) => (
          <ToastItem key={t.id} toast={t} dismiss={dismiss} />
        ))}
      </div>
    </ToastContext.Provider>
  );
}

function ToastItem({ toast, dismiss }: { toast: Toast; dismiss: (id: number) => void }) {
  const [hover, setHover] = useState(false);
  useEffect(() => {
    if (hover) return;
    const id = setTimeout(() => dismiss(toast.id), LIFE_MS[toast.tone]);
    return () => clearTimeout(id);
  }, [hover, dismiss, toast.id, toast.tone]);
  const Icon = ICON[toast.tone];
  return (
    <div
      role={toast.tone === "error" ? "alert" : "status"}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      className="pointer-events-auto flex items-start gap-3 rounded-xl border border-hairline bg-surface p-3.5 shadow-float"
    >
      <Icon className={cx("mt-0.5 size-5 shrink-0", ICON_COLOR[toast.tone])} aria-hidden />
      <div className="min-w-0 flex-1 text-sm">
        <p className="font-medium">{toast.title}</p>
        {toast.body && <p className="mt-0.5 break-words text-ink-2">{toast.body}</p>}
      </div>
      <button
        type="button"
        onClick={() => dismiss(toast.id)}
        aria-label="Close"
        className="-m-1 rounded-md p-1 text-ink-2 hover:bg-wash hover:text-ink focus-visible:outline-2 focus-visible:outline-brand"
      >
        <X className="size-4" aria-hidden />
      </button>
    </div>
  );
}
