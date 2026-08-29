FROM node:22-alpine AS builder
WORKDIR /app

COPY package.json package-lock.json tsconfig.base.json ./
COPY packages/pricing/package.json packages/pricing/package.json
COPY packages/server/package.json packages/server/package.json
COPY packages/web/package.json packages/web/package.json
RUN npm ci

COPY packages ./packages
# Order matters: server imports pricing's built types, web has no build-time
# dependency on either but is built last to match the plan's stated order.
RUN npm run build -w @ci-cost/pricing \
 && npm run build -w @ci-cost/server \
 && npm run build -w @ci-cost-web/web

FROM node:22-alpine AS runtime
WORKDIR /app
ENV NODE_ENV=production

COPY package.json package-lock.json ./
COPY packages/pricing/package.json packages/pricing/package.json
COPY packages/server/package.json packages/server/package.json
COPY packages/web/package.json packages/web/package.json
RUN npm ci --omit=dev

COPY --from=builder /app/packages/pricing/dist packages/pricing/dist
COPY --from=builder /app/packages/pricing/data packages/pricing/data
COPY --from=builder /app/packages/server/dist packages/server/dist
COPY --from=builder /app/packages/web/dist packages/web/dist

# The server's default WEB_ROOT is relative to process.cwd() (../web/dist),
# which only resolves correctly when run from packages/server/ directly. The
# container runs `node packages/server/dist/index.js` from /app, so that
# default would resolve to /web/dist and miss the static files entirely.
ENV WEB_ROOT=/app/packages/web/dist
ENV PORT=4000
EXPOSE 4000

# node:22-alpine ships a non-root "node" user (uid 1000) for exactly this.
RUN chown -R node:node /app
USER node

CMD ["node", "packages/server/dist/index.js"]
