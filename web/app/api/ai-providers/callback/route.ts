import { completeProviderCallback } from "@/lib/server/providerCallback";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

// Retain legacy in-flight callbacks; new connections use tenant in the path.
export async function GET(request: Request) {
  return completeProviderCallback(request);
}
