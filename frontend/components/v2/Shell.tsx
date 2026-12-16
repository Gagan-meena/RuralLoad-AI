"use client";
// Phone-width app frame for the simple app (S3): green header, demo label, logout.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { session, v2, type V2User } from "@/lib/v2";

/** The logged-in demo user (from the saved phone); sends to the login screen if there is none. */
export function useMe(role?: "farmer" | "rider") {
  const router = useRouter();
  const [me, setMe] = useState<V2User | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const phone = session.phone();
    if (!phone) { router.replace("/v2"); return; }
    v2.login(phone)
      .then((u) => {
        if (role && !u.roles.includes(role)) { router.replace("/v2"); return; }
        setMe(u);
      })
      .catch((e: Error) => { session.clear(); setError(e.message); router.replace("/v2"); });
  }, [router, role]);
  return { me, error };
}

export default function Shell({ title, me, back, children }: {
  title: string; me?: V2User | null; back?: string; children: React.ReactNode;
}) {
  const router = useRouter();
  return (
    <div className="v2">
      <header className="v2-head">
        {back ? <Link href={back} className="v2-back" aria-label="वापस · Back">←</Link> : <span className="v2-logo">🚜</span>}
        <div className="v2-title">
          <b>{title}</b>
          {me && <small>{me.name} · {me.roles.map((r) => (r === "farmer" ? "किसान" : "राइडर")).join(" + ")}</small>}
        </div>
        {me && (
          <button className="v2-logout" onClick={() => { session.clear(); router.replace("/v2"); }}>
            बाहर · Logout
          </button>
        )}
      </header>
      <p className="v2-demo">डेमो डेटा · Demo data (synthetic users and loads; places are real PMGSY villages and mandis)</p>
      <main className="v2-main">{children}</main>
    </div>
  );
}
