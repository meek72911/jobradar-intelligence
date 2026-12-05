import type { NextConfig } from "next";

const singleHost = process.env.JOBRADAR_SINGLE_HOST === "1";

// Only browser-facing manual-product routes. Crawl controls, development
// endpoints, automated submit, and API documentation are not public here.
const paths = [
  "health", "feed/:user", "profile/:user", "matching/run/:user", "job-scan", "job-scan/kick", "job-scan/logs",
  "brief/:user", "settings/:user", "answers/:user", "answers/:user/:key",
  "matches/:match",
  "approvals/:match/approve", "approvals/:match/reject",
  "applications/:user", "applications/:application/receipt",
  "applications/:application/outcome", "tracker/:user",
  "resumes/:user", "resumes/:user/upload", "resumes/:user/upload-file",
  "resumes/:user/from-tailored", "companies", "startups", "watchlist/:user",
  "watchlist/:user/:company", "analytics/:user", "metrics/funnel/:user",
  "metrics/interviews/:user", "inbox/:user", "inbox/:user/messages",
  "people/search", "people/companies", "people/person/:id",
  "people/evidence/:id", "referrals/draft",
];

const config: NextConfig = {
  outputFileTracingRoot: __dirname,
  ...(singleHost && {
    output: "standalone" as const,
    async rewrites() {
      return paths.map((path) => ({
        source: `/api/${path}`,
        destination: `http://127.0.0.1:8000/${path}`,
      }));
    },
  }),
};

export default config;
