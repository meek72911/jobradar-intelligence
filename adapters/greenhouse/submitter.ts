export type SubmitResult = { ok: boolean; attempt_logs: string[] };
export async function submitGreenhouse(): Promise<SubmitResult> {
  throw new Error("Phase 2: Playwright Greenhouse submitter not yet implemented (stub).");
}
