FROM node:24.22.1-bookworm-slim AS frontend
WORKDIR /build/dashboard
ENV JOBRADAR_SINGLE_HOST=1 NEXT_PUBLIC_API_URL=/api NEXT_TELEMETRY_DISABLED=1 \
    NEXT_PUBLIC_ENABLE_AUTOMATED_SUBMIT=false NEXT_PUBLIC_ENABLE_TAILORING=false
ARG NEXT_PUBLIC_SUPABASE_URL
ARG NEXT_PUBLIC_SUPABASE_ANON_KEY
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY dashboard/ ./
RUN node --input-type=module -e '\
const u = process.env.NEXT_PUBLIC_SUPABASE_URL; \
const k = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || ""; \
let valid = k.startsWith("sb_publishable_"); \
try { valid ||= JSON.parse(Buffer.from(k.split(".")[1], "base64url")).role === "anon"; } catch {} \
if (!u || new URL(u).protocol !== "https:" || !valid) { \
  console.error("Set the public Supabase URL and a publishable or legacy anon key; never use a secret key."); \
  process.exit(1); \
} \
' && npm run build \
 && cp -r .next/static .next/standalone/.next/ \
 && if [ -d public ]; then cp -r public .next/standalone/; fi \
 && printf '%s' "$NEXT_PUBLIC_SUPABASE_URL" > .next/standalone/supabase-project-url

FROM python:3.12-slim-bookworm AS runtime
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 libstdc++6 \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd -r jobradar && useradd -r -g jobradar jobradar
WORKDIR /srv
COPY --from=frontend /usr/local/bin/node /usr/local/bin/node
COPY backend/requirements.txt ./backend-requirements.txt
RUN pip install --no-cache-dir -r backend-requirements.txt
COPY --chown=jobradar:jobradar backend/ ./backend/
COPY --chown=jobradar:jobradar --from=frontend /build/dashboard/.next/standalone/ ./dashboard/
COPY deploy/run_single_host.py ./deploy/run_single_host.py
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 JOBRADAR_MANUAL_HOST=1
USER jobradar
EXPOSE 10000
CMD ["python", "deploy/run_single_host.py"]
