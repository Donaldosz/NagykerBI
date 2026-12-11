# The customer lookup's pages, served by Caddy (docker-compose.yml, service caddy). Two stages:
# 1. Node installs the locked packages without running their install scripts and builds the pages
#    (the type check runs first: a page that does not fit the API fails here). Node exists only in
#    this stage: never on the server, never on the machine that runs the build.
# 2. The image that runs: Caddy, its configuration and the built files, nothing else.
FROM node:26-slim AS build
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY . .
RUN npm run build

FROM caddy:2.11-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /build/dist /srv
