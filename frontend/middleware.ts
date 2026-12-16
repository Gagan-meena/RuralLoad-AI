// S6: the simple app (/v2) is the front door. The old optimizer pages (/, /book, /driver, /transporter)
// are hidden by sending them to /v2 – their code is untouched, and the old version is also kept as git
// tag v1-optimizer. To open them again (e.g. for the pitch numbers) start the frontend with
// NEXT_PUBLIC_SHOW_V1=1.
import { NextResponse, type NextRequest } from "next/server";

export function middleware(req: NextRequest) {
  if (process.env.NEXT_PUBLIC_SHOW_V1 === "1") return NextResponse.next();
  return NextResponse.redirect(new URL("/v2", req.url));
}

export const config = { matcher: ["/", "/book/:path*", "/driver/:path*", "/transporter/:path*"] };
