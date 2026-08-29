import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    environment: "node",
    server: { deps: { inline: [/graphql/, /@graphql-tools/, /@envelop/, /@whatwg-node/, /@graphql-yoga/] } },
  },
  resolve: { dedupe: ["graphql"] },
});
