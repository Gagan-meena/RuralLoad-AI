"use client";
// Cancel-window countdown (N3a): seconds left until a deadline, ticking every second.
import { useEffect, useState } from "react";

export function useSecondsLeft(deadlineMs: number | null): number | null {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (deadlineMs == null) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [deadlineMs]);
  return deadlineMs == null ? null : Math.max(0, Math.round((deadlineMs - now) / 1000));
}

/** "12 मिनट बचे · 12 min left", or seconds in the last minute. */
export const leftLabel = (s: number) =>
  s >= 60 ? `${Math.ceil(s / 60)} मिनट बचे · ${Math.ceil(s / 60)} min left` : `${s} सेकंड बचे · ${s} s left`;
