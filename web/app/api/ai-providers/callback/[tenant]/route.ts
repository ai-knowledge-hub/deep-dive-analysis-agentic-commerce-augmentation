import { completeProviderCallback } from "@/lib/server/providerCallback";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET(request: Request, { params }: { params: { tenant: string } }) {
  return completeProviderCallback(request, params.tenant);
}
