import { createServer } from "node:http";
import { existsSync, readFileSync } from "node:fs";
import { extname, join, normalize } from "node:path";
import { createYoga } from "graphql-yoga";
import { createExecutableSchema } from "./schema.js";
import { createResolvers } from "./resolvers.js";

export function requireGithubToken(env: NodeJS.ProcessEnv): string {
  const token = env.GITHUB_TOKEN ?? env.GH_TOKEN;
  if (!token) {
    throw new Error(
      "Set GITHUB_TOKEN or GH_TOKEN before starting the server. " +
        "A pod that boots without one 500s every request while still reporting healthy.",
    );
  }
  return token;
}

export function corsOriginsFromEnv(value: string | undefined): string[] {
  if (!value) return [];
  return value
    .split(",")
    .map((origin) => origin.trim())
    .filter(Boolean);
}

// Normalizes the requested path before joining it to the web root so a
// crafted "../" cannot climb out of it. "/" always serves index.html; other
// paths that don't exist on disk fall back to it too, so client-side routes
// resolve (see serveStaticFile below).
export function resolveStaticFilePath(root: string, urlPath: string): string {
  if (urlPath === "/" || urlPath === "") {
    return join(root, "index.html");
  }
  const withoutLeadingSlash = urlPath.replace(/^\/+/, "");
  const normalized = normalize(withoutLeadingSlash).replace(/^(\.\.[/\\])+/, "");
  return join(root, normalized);
}

const CONTENT_TYPES: Record<string, string> = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".ico": "image/x-icon",
};

function serveStaticFile(root: string, urlPath: string, res: import("node:http").ServerResponse): void {
  let filePath = resolveStaticFilePath(root, urlPath);
  if (!existsSync(filePath) || !filePath.startsWith(root)) {
    filePath = join(root, "index.html");
  }
  const body = readFileSync(filePath);
  const contentType = CONTENT_TYPES[extname(filePath)] ?? "application/octet-stream";
  res.writeHead(200, { "content-type": contentType });
  res.end(body);
}

export function buildRequestListener(options: {
  yoga: ReturnType<typeof createYoga>;
  webRoot: string;
  corsOrigins: string[];
}) {
  return async (req: import("node:http").IncomingMessage, res: import("node:http").ServerResponse) => {
    const url = new URL(req.url ?? "/", `http://${req.headers.host ?? "localhost"}`);

    if (url.pathname === "/healthz") {
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify({ status: "ok" }));
      return;
    }

    if (url.pathname === "/graphql") {
      if (options.corsOrigins.length > 0) {
        const origin = req.headers.origin;
        if (origin && options.corsOrigins.includes(origin)) {
          res.setHeader("Access-Control-Allow-Origin", origin);
          res.setHeader("Access-Control-Allow-Headers", "content-type");
          res.setHeader("Access-Control-Allow-Methods", "POST, GET, OPTIONS");
        }
        if (req.method === "OPTIONS") {
          res.writeHead(204);
          res.end();
          return;
        }
      }
      await options.yoga(req, res);
      return;
    }

    serveStaticFile(options.webRoot, url.pathname, res);
  };
}

function main(): void {
  const token = requireGithubToken(process.env);
  const port = Number(process.env.PORT ?? 4000);
  const corsOrigins = corsOriginsFromEnv(process.env.CORS_ORIGIN);
  const webRoot = process.env.WEB_ROOT ?? join(process.cwd(), "..", "web", "dist");

  const schema = createExecutableSchema(createResolvers({ token }));
  const yoga = createYoga({
    schema,
    graphqlEndpoint: "/graphql",
    landingPage: false,
    maskedErrors: false,
  });

  const server = createServer(buildRequestListener({ yoga, webRoot, corsOrigins }));

  server.listen(port, () => {
    console.log(`ci-cost-web server listening on :${port}`);
  });

  for (const signal of ["SIGTERM", "SIGINT"] as const) {
    process.on(signal, () => {
      server.close(() => process.exit(0));
    });
  }
}

const isMainModule = process.argv[1] === new URL(import.meta.url).pathname;
if (isMainModule) {
  main();
}
