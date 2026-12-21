import { cookies } from "next/headers";
import { type NextRequest, NextResponse } from "next/server";

import { backendUrl } from "@/lib/backend-url";

async function getAccessToken(): Promise<string | null> {
    const cookieStore = await cookies();
    return cookieStore.get("access_token")?.value ?? null;
}

export async function POST(request: NextRequest) {
    const accessToken = await getAccessToken();
    if (!accessToken) return NextResponse.json({ error: "Unauthorized" }, { status: 401 });

    const userId = request.nextUrl.searchParams.get("userId");
    const url = `${backendUrl}/api/notifications/vk-subscription/generate-token/${userId ? `?user_id=${userId}` : ""}`;

    const res = await fetch(url, {
        method: "POST",
        headers: { Authorization: `Bearer ${accessToken}` },
    });

    if (!res.ok) return NextResponse.json({ error: "Failed" }, { status: res.status });
    return NextResponse.json(await res.json());
}
