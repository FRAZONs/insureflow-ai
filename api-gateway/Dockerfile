# Build context: repository root.
# Stage 1: build the React SPA.
FROM node:25-alpine AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: Nginx serving the SPA and proxying /api.
FROM nginx:1.30-alpine
# Security updates for the base image's packages (Trivy gate, M10).
RUN apk upgrade --no-cache
RUN rm /etc/nginx/conf.d/default.conf
COPY api-gateway/nginx.conf /etc/nginx/conf.d/insureflow.conf
COPY api-gateway/snippets/ /etc/nginx/snippets/
COPY --from=frontend /src/dist/ /usr/share/nginx/html/
EXPOSE 80
HEALTHCHECK --interval=15s --timeout=3s --retries=3 CMD wget -qO- http://127.0.0.1/healthz || exit 1
