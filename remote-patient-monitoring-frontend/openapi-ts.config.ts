import { defineConfig } from "@hey-api/openapi-ts";

export default defineConfig({
    input: process.env.OPENAPI_SPEC ?? "../remote-patient-monitoring-backend/docs/api_spec.yaml",
    output: {
        path: "src/client",
        postProcess: ["prettier"],
    },
    plugins: [{ name: "@hey-api/client-axios", runtimeConfigPath: "@/lib/api-client-config" }],
});
