// Fixed employer-to-board evidence. Review ownership before renewing checkedOn.
const SOURCES = Object.freeze([
  { token: "deepintent", employer: "deepintent.com", checkedOn: "2026-12-02" },
  { token: "prodigal", employer: "prodigaltech.com", checkedOn: "2026-12-02" },
]);
const TTL = 30 * 86400000;
const LIMIT = 1024 * 1024;
const MAX_JOBS = 250;
const TOKEN = /^[a-f0-9]{64}$/;
const tokenEqual = (a, b) => {
  if (!(TOKEN.test(a ?? "") && TOKEN.test(b ?? ""))) return false;
  let diff = 0;
  for (let i = 0; i < 64; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
};
const safeJobUrl = (value, source) => {
  if (typeof value !== "string" || value.length > 2048) return false;
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" || url.username || url.password || url.port) return false;
    if (["job-boards.greenhouse.io", "boards.greenhouse.io"].includes(url.hostname))
      return url.pathname.startsWith("/" + source.token + "/jobs/");
    return url.hostname.replace(/^www\./, "") === source.employer;
  } catch {
    return false;
  }
};
async function readBoard(fetcher, source) {
  const response = await fetcher(
    "https://boards-api.greenhouse.io/v1/boards/" + source.token + "/jobs?content=true",
    { redirect: "error", signal: AbortSignal.timeout(8000) },
  );
  if (response.status !== 200 || !response.body ||
      !/^application\/json(?:\s*;|$)/i.test(response.headers.get("content-type") ?? "") ||
      Number(response.headers.get("content-length")) > LIMIT) {
    await response.body?.cancel().catch(() => {});
    throw new Error("board_unavailable_or_oversize");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let size = 0;
  let body = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > LIMIT) throw new Error("board_oversize");
      body += decoder.decode(value, { stream: true });
    }
    body += decoder.decode();
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
  const data = JSON.parse(body);
  if (!Array.isArray(data?.jobs) || !Number.isSafeInteger(data?.meta?.total) ||
      data.meta.total !== data.jobs.length || data.jobs.length > MAX_JOBS)
    throw new Error("incomplete_or_oversize_snapshot");
  const ids = new Set();
  for (const job of data.jobs) {
    const raw = job?.id;
    if (!(typeof raw === "string" || Number.isSafeInteger(raw)) ||
        !/^[1-9][0-9]{0,19}$/.test(String(raw)) ||
        typeof job?.title !== "string" || !job.title.trim() ||
        !safeJobUrl(job?.absolute_url, source) || ids.has(String(raw)))
      throw new Error("invalid_or_duplicate_job");
    ids.add(String(raw));
  }
  return ids.size;
}
export function createHandler({ getenv, fetcher=fetch, now=Date.now }) {
  const json = (data, status=200) => Response.json(data, {
    status, headers: {'Cache-Control': 'no-store'},
  });
  return async (request) => {
    if (request.method !== "POST") return json({status:"unsupported_method"}, 405);
    if (getenv("JOBRADAR_CATALOG_ENABLED") !== "1") return json({status:"disabled"}, 503);
    const authorization = request.headers.get("authorization");
    if (!authorization?.startsWith("Bearer ") || !tokenEqual(authorization.slice(7), getenv("JOBRADAR_CATALOG_TOKEN")))
      return json({status:"unauthorized"}, 401);
    const boards = [];
    for (const source of SOURCES) {
      const age = now() - Date.parse(source.checkedOn);
      if (age < 0 || age >= TTL) {
        boards.push({token:source.token,status:"ownership_stale"});
        continue;
      }
      try {
        const jobs = await readBoard(fetcher, source);
        boards.push({token:source.token,status:jobs ? "complete_snapshot" : "empty_requires_review",jobs});
      } catch {
        boards.push({token:source.token,status:"source_check_failed"});
      }
    }
    const ok = boards.every((board) => board.status === "complete_snapshot");
    return json({mode:"dry-run",status:ok ? "ok" : "needs_review",boards},ok ? 200 : 503);
  };
}
