FROM node:24-slim AS build
RUN corepack enable
WORKDIR /web
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend ./
# Rewrites (/api/* → API) are fixed at build time.
ARG RAINFALL_API_URL=http://api:8000
ENV RAINFALL_API_URL=$RAINFALL_API_URL NEXT_TELEMETRY_DISABLED=1
RUN pnpm build

FROM node:24-slim
RUN corepack enable
WORKDIR /web
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1
COPY --from=build /web ./
EXPOSE 3000
CMD ["pnpm", "start", "--port", "3000"]
