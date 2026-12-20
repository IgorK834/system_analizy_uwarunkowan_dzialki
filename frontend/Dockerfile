# AU-010: obraz bazowy przypięty digestem (indeks wieloplatformowy); aktualizacja jest ręczna.
FROM node:22-slim@sha256:c3de60bf2f9dd0ac6370e6117950ff62d6e339527e7472301c9c78a017978392 AS dependencies
WORKDIR /workspace/frontend
COPY package.json package-lock.json ./
RUN npm ci

# BK-403: wspólny artefakt prezentacji POG spoza kontekstu frontendu
# (docker-compose.yml: additional_contexts.shared; CI: --build-context shared=./shared).
# Katalog roboczy /workspace/frontend odwzorowuje układ repozytorium, więc import
# ../shared/pog-presentation.json działa tak samo lokalnie i w obrazie.
FROM dependencies AS source
COPY --from=shared pog-presentation.json /workspace/shared/pog-presentation.json
COPY --from=shared labels.pl.json /workspace/shared/labels.pl.json
# PV3-04: reguły symbolu strefy i przypadki zgodności wspólne z backendem.
COPY --from=shared zone-symbol-rules.json /workspace/shared/zone-symbol-rules.json
COPY --from=shared warnings-parity.json /workspace/shared/warnings-parity.json
COPY . .

FROM source AS build
ARG NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_BASE_URL=${NEXT_PUBLIC_API_BASE_URL}
# #343: podkład mapy — `direct` (dev: kafle z OSM z notatką) albo `proxy` (kafle z backendu; profil produkcyjny).
ARG NEXT_PUBLIC_BASEMAP_MODE=direct
ARG NEXT_PUBLIC_BASEMAP_ATTRIBUTION=
ARG NEXT_PUBLIC_BASEMAP_DEV_NOTE=true
ENV NEXT_PUBLIC_BASEMAP_MODE=${NEXT_PUBLIC_BASEMAP_MODE}
ENV NEXT_PUBLIC_BASEMAP_ATTRIBUTION=${NEXT_PUBLIC_BASEMAP_ATTRIBUTION}
ENV NEXT_PUBLIC_BASEMAP_DEV_NOTE=${NEXT_PUBLIC_BASEMAP_DEV_NOTE}
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM source AS test
CMD ["npm", "test"]

# BK-701 (AU-310): runner E2E w przeglądarce — oficjalny obraz Playwrighta (przeglądarki i fonty przypięte wersją i digestem;
# wersja obrazu = wersja `@playwright/test` w package.json). Cel używany przez docker-compose.e2e.yml i zadanie `e2e` w CI.
FROM mcr.microsoft.com/playwright:v1.65.2-noble@sha256:d25b33f3d4d72b7cdc149823ebe8ced8df5d9cd2ceb543cfc92e1bfac071d2e5 AS e2e
WORKDIR /workspace/frontend
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
RUN npm ci
COPY tsconfig.json playwright.config.ts ./
COPY e2e ./e2e
CMD ["npx", "playwright", "test"]

FROM node:22-slim@sha256:c3de60bf2f9dd0ac6370e6117950ff62d6e339527e7472301c9c78a017978392 AS runtime
WORKDIR /app
ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
ENV PORT=3000
ENV HOSTNAME=0.0.0.0
ENV NEXT_PUBLIC_API_BASE_URL=http://localhost:8000

RUN groupadd --system --gid 1001 nodejs \
    && useradd --system --uid 1001 --gid nodejs nextjs

# Korzeń śledzenia plików Next.js to katalog repozytorium (turbopack.root), więc
# samodzielny serwer leży w .next/standalone/frontend.
COPY --from=build --chown=nextjs:nodejs /workspace/frontend/public ./public
COPY --from=build --chown=nextjs:nodejs /workspace/frontend/.next/standalone/frontend ./
COPY --from=build --chown=nextjs:nodejs /workspace/frontend/.next/static ./.next/static

USER nextjs
EXPOSE 3000
CMD ["node", "server.js"]
