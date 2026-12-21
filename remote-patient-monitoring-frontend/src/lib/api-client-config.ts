import type { CreateClientConfig } from "@/client/client.gen";
import { backendUrl } from "./backend-url";

export const createClientConfig: CreateClientConfig = config => ({ ...config, baseURL: backendUrl });
