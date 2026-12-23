# The three websites and the web server in front of everything. The addresses are built into the pages, so build again
# after changing DOMAIN.
FROM node:22-alpine AS build
ARG DOMAIN=localhost
ENV CI=1 EXPO_NO_TELEMETRY=1
WORKDIR /src
COPY web-dashboard/package*.json web-dashboard/
RUN cd web-dashboard && npm ci --no-audit --no-fund
COPY FYP/IVVSP/package*.json app/
RUN cd app && npm ci --no-audit --no-fund
COPY web-dashboard web-dashboard
COPY FYP/IVVSP app
COPY marketing-site marketing-site
RUN cd web-dashboard && VITE_API_URL=https://api.$DOMAIN/api/v1 npx vite build --outDir /out/console
RUN cd app && EXPO_PUBLIC_API_URL=https://api.$DOMAIN/api/v1 npx expo export -p web --output-dir /out/app
RUN cd marketing-site && SITE_URL=https://$DOMAIN PORTAL_URL=https://app.$DOMAIN API_URL=https://api.$DOMAIN/api/v1 node build.mjs \
    && cp -r dist /out/site

FROM caddy:2-alpine
COPY --from=build /out /srv
COPY deploy/Caddyfile /etc/caddy/Caddyfile
