import { clerkMiddleware, createRouteMatcher } from "@clerk/nextjs/server";
import { NextResponse } from "next/server";
import { isMockAuthEnabled } from "./lib/auth-mode";

// Provider routes enforce Clerk identity themselves, except the narrowly scoped
// revocation-only forget operation and the authenticated OAuth callback check.
const isPublicRoute = createRouteMatcher(["/sign-in(.*)", "/sign-up(.*)", "/api/ai-providers(.*)"]);

const authMiddleware = isMockAuthEnabled()
  ? function mockAuthMiddleware() {
      return NextResponse.next();
    }
  : clerkMiddleware((auth, req) => {
      if (!isPublicRoute(req)) {
        auth().protect();
      }
    });

export default authMiddleware;

export const config = {
  matcher: [
    "/((?!_next|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
    "/(api|trpc)(.*)",
  ],
};
