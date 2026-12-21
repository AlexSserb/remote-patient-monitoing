const publicApiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export const backendUrl = typeof window === "undefined" ? (process.env.BACKEND_URL ?? publicApiUrl) : publicApiUrl;
