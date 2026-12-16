"use client";
// Green top bar with the screen switcher (dashboard / transporter / driver).
import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "क्लस्टर · Dashboard" },
  { href: "/transporter", label: "मेरी ट्रिप · Transporter" },
  { href: "/book", label: "बुकिंग · Book" },
  { href: "/driver", label: "ड्राइवर · Driver" },
];

export default function TopBar({ sub }: { sub: string }) {
  const path = usePathname();
  return (
    <header className="topbar">
      <div>
        <h1>RuralLoad AI</h1>
        <p className="sub">{sub}</p>
      </div>
      <nav className="nav" aria-label="Screens">
        {LINKS.map((l) => (
          <Link key={l.href} href={l.href} className={path === l.href ? "on" : ""} aria-current={path === l.href ? "page" : undefined}>
            {l.label}
          </Link>
        ))}
      </nav>
    </header>
  );
}
