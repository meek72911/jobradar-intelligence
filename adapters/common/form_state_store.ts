// Partial form-fill store: resume broken runs rather than restart (PRD 8).
// Phase 2: persist {application_id, step, filled_fields} to Redis/Supabase.
export const formStateStore = { save: async () => {}, load: async () => null };
export async function withRetry<T>(fn: () => Promise<T>, max = 2): Promise<T> {
  let last: any;
  for (let i = 0; i <= max; i++) {
    try { return await fn(); } catch (e) { last = e; console.error(`attempt ${i} failed`, e); }
  }
  throw last;
}
