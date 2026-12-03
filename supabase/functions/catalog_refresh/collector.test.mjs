import { test } from "node:test";
import assert from "node:assert/strict";
import { createHandler } from "./collector.mjs";

const token = "a".repeat(64); // Synthetic test value, not a credential.
const now = () => Date.parse("2026-12-03T00:00:00Z");
const job = (board, extra = {}) => ({
  id: 42, title: "Engineer", content: "Never return raw descriptions.",
  absolute_url: `https://job-boards.greenhouse.io/${board}/jobs/42`, ...extra,
});
const create = (fetcher, options = {}) => createHandler({
  getenv: (name) => ({ JOBRADAR_CATALOG_ENABLED: "1", JOBRADAR_CATALOG_TOKEN: token })[name],
  fetcher, now, ...options,
});
const call = (handle, { method = "POST", authorization = `Bearer ${token}` } = {}) =>
  handle(new Request("https://catalog.example.test", { method, headers: { authorization } }));
const boardOf = (url) => new URL(url).pathname.split("/")[3];
const json = (jobs, total = jobs.length, status = 200) => Response.json({jobs, meta: {total}}, {status});

test("off, wrong method, and invalid credentials never fetch", async () => {
  let requests = 0;
  const fetcher = () => { requests++; };
  assert.equal((await call(create(fetcher, {getenv: () => undefined}))).status, 503);
  assert.equal((await call(create(fetcher), {method: "GET"})).status, 405);
  assert.equal((await call(create(fetcher), {authorization: "Bearer " + "b".repeat(64)})).status, 401);
  assert.equal((await call(create(fetcher), {authorization: ""})).status, 401);
  assert.equal(requests, 0);
});

test("downloads only fixed boards in stable order and returns summary only", async () => {
  const requests = [];
  const response = await call(create((url, options) => {
    requests.push(url);
    assert.equal(options.redirect, "error");
    assert.ok(options.signal instanceof AbortSignal);
    return json([job(boardOf(url))]);
  }));
  assert.deepEqual(requests, ["deepintent", "prodigal"].map(
    board => `https://boards-api.greenhouse.io/v1/boards/${board}/jobs?content=true`));
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.deepEqual(await response.json(), {
    mode: "dry-run", status: "ok",
    boards: ["deepintent", "prodigal"].map(token => ({token, status: "complete_snapshot", jobs: 1})),
  });
});

test("expired ownership evidence fails closed without fetching", async () => {
  let requests = 0;
  const handler = create(() => requests++, {now: () => Date.parse("2027-01-01T00:00:00Z")});
  const response = await call(handler);
  assert.equal(response.status, 503);
  assert.ok((await response.json()).boards.every(board => board.status === "ownership_stale"));
  assert.equal(requests, 0);
});

for (const [name, responseFor, expected = "source_check_failed"] of [
  ["empty", () => json([]), "empty_requires_review"],
  ["incomplete", board => json([job(board)], 2)],
  ["partial HTTP", board => json([job(board)], 1, 206)],
  ["redirect", () => new Response(null, {status: 302, headers: {location: "https://elsewhere.test"}})],
  ["invalid JSON", () => new Response("{", {headers: {"content-type": "application/json"}})],
  ["wrong media type", () => new Response("{}")],
  ["duplicate ID", board => json([job(board), job(board)])],
  ["untrusted origin", board => json([job(board, {absolute_url: "https://elsewhere.test/job/42"})])],
  ["different board", board => json([job(board, {absolute_url: "https://job-boards.greenhouse.io/other/jobs/42"})])],
  ["too many jobs", board => json(Array.from({length: 251}, (_, i) => job(board, {id: i + 1})))],
  ["oversize decoded stream", () => new Response(new ReadableStream({
    start(controller) { controller.enqueue(new Uint8Array(1024 * 1024 + 1)); controller.close(); },
  }), {headers: {"content-type": "application/json"}})],
]) {
  test(`fails closed on ${name}`, async () => {
    const response = await call(create(url => responseFor(boardOf(url))));
    assert.equal(response.status, 503);
    const result = await response.json();
    assert.equal(result.status, "needs_review");
    assert.ok(result.boards.every(board => board.status === expected));
  });
}
