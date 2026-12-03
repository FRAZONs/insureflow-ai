// k6 load smoke test (M10). Read-only traffic through the gateway: health check and the public product
// catalogue, which exercises Nginx -> policy-service -> Postgres. The thresholds are the release gate.
//
//   docker run --rm -i --network host grafana/k6:0.54.0 run -e BASE_URL=http://localhost:8080 - < loadtest/smoke-load.js
import http from "k6/http";
import { check, sleep } from "k6";

const BASE = __ENV.BASE_URL || "http://localhost:8080";

export const options = {
  scenarios: {
    browse: {
      executor: "ramping-vus",
      stages: [
        { duration: "10s", target: 10 },
        { duration: "30s", target: 10 },
        { duration: "5s", target: 0 },
      ],
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.01"], // under 1% errors
    http_req_duration: ["p(95)<800"], // p95 under 800 ms on a shared CI runner
    checks: ["rate>0.99"],
  },
};

export default function () {
  const health = http.get(`${BASE}/healthz`, { tags: { name: "healthz" } });
  check(health, { "healthz 200": (r) => r.status === 200 });

  const products = http.get(`${BASE}/api/products?per_page=20`, { tags: { name: "products" } });
  check(products, {
    "products 200": (r) => r.status === 200,
    "products has items": (r) => (r.json("items") || []).length > 0,
  });
  sleep(1);
}
