# syntax=docker/dockerfile:1
# Build raz, na architekturze runnera (bez QEMU); zależności wklejone do build/
# przez adapter-node, więc obraz nie potrzebuje node_modules.
FROM --platform=$BUILDPLATFORM node:26-alpine AS builder
WORKDIR /app
# BASE_PATH jest wczytywany przez svelte.config.js w czasie BUDOWANIA,
# więc musi być znany tutaj — nie wystarczy zmienna w runtime kontenera.
ARG BASE_PATH=/llm-archive
ENV BASE_PATH=${BASE_PATH}
RUN npm install -g pnpm@10.29.3
COPY package.json pnpm-lock.yaml ./
RUN --mount=type=cache,id=pnpm-store,target=/pnpm/store pnpm install --frozen-lockfile --store-dir /pnpm/store
COPY . .
RUN pnpm run build

FROM node:26-alpine
WORKDIR /app
ENV NODE_ENV=production PORT=3001 HOST=0.0.0.0 LLM_API_URL=http://127.0.0.1:8080
COPY --from=builder /app/package.json ./
COPY --from=builder /app/build ./build
EXPOSE 3001
USER node
CMD ["node", "build/index.js"]
