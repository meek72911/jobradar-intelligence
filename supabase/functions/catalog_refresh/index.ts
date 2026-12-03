import { createHandler } from "./collector.mjs";

Deno.serve(createHandler({ getenv: (name: string) => Deno.env.get(name) }));
