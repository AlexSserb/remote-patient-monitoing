import { type NextRequest, NextResponse } from "next/server";

import { backendUrl } from "@/lib/backend-url";

export async function GET(_request: NextRequest) {
    const res = await fetch(`${backendUrl}/api/notifications/vapid-public-key/`);
    if (!res.ok) {
        return NextResponse.json({ error: "Failed to fetch VAPID key" }, { status: 500 });
    }
    return NextResponse.json(await res.json());
}
