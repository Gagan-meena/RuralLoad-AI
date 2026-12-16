import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "RuralLoad AI",
  description: "Shared rural freight trips and return loads – Jaipur pilot (synthetic data)",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
