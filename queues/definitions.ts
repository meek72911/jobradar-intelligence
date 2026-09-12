// BullMQ queue definitions. Repeat 15-30min, per-domain throttle + jitter (PRD 8).
export const QUEUES = {
  sourcing: { name: "queue:sourcing", repeat: "*/20 * * * *" },
  discoveryGreenhouse: { name: "queue:discovery:greenhouse", repeat: "*/15 * * * *", concurrency: 2 },
  discoveryLever: { name: "queue:discovery:lever", repeat: "*/15 * * * *", concurrency: 2 },
  discoveryAshby: { name: "queue:discovery:ashby", repeat: "*/30 * * * *", concurrency: 1 }, // Phase 3
  submitWorkday: { name: "queue:submit:workday", concurrency: 1 }, // Phase 3, last
} as const;
