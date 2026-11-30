import http from 'k6/http';
import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';

const BASE_URL = __ENV.TARGET_URL || 'http://eval-backend-load:8000';
const AUTH_TOKEN = __ENV.AUTH_TOKEN || '';
const CACHED_PAPER_URL = __ENV.CACHED_PAPER_URL || 'https://arxiv.org/pdf/2106.09685';

const healthTrend = new Trend('health_duration_ms', true);
const historyTrend = new Trend('history_duration_ms', true);
const savedTrend = new Trend('saved_papers_duration_ms', true);
const deepDiveCacheTrend = new Trend('deep_dive_cache_duration_ms', true);
const errorRate = new Rate('http_error_rate');

export const options = {
  scenarios: {
    health_50_vus: {
      executor: 'constant-vus',
      exec: 'hitHealth',
      vus: 50,
      duration: '15s',
      startTime: '0s',
    },
    api_workload_ramp: {
      executor: 'ramping-vus',
      exec: 'hitWorkload',
      startVUs: 10,
      stages: [
        { duration: '5s', target: 25 },
        { duration: '15s', target: 50 },
        { duration: '5s', target: 10 },
      ],
      startTime: '16s',
    },
  },
  thresholds: {
    http_error_rate: ['rate<0.01'],
  },
};

export function hitHealth() {
  const res = http.get(`${BASE_URL}/health`);
  healthTrend.add(res.timings.duration);
  errorRate.add(!check(res, { 'health 200': (r) => r.status === 200 }));
}

export function hitWorkload() {
  const headers = {
    'Content-Type': 'application/json',
    Authorization: `Bearer ${AUTH_TOKEN}`,
  };

  const hRes = http.get(`${BASE_URL}/history?limit=20`, { headers });
  historyTrend.add(hRes.timings.duration);
  errorRate.add(!check(hRes, { 'history 200': (r) => r.status === 200 }));

  const sRes = http.get(`${BASE_URL}/saved-papers?limit=20`, { headers });
  savedTrend.add(sRes.timings.duration);
  errorRate.add(!check(sRes, { 'saved 200': (r) => r.status === 200 }));

  const payload = JSON.stringify({
    title: 'LoRA: Low-Rank Adaptation of Large Language Models',
    url: CACHED_PAPER_URL,
    authors: ['Edward J. Hu'],
    published: '2021-06-17',
    category: 'cs.CL',
    abstract: 'Low-rank adaptation freezes pretrained weights.',
  });
  const dRes = http.post(`${BASE_URL}/api/v1/research/deep-dive`, payload, { headers });
  deepDiveCacheTrend.add(dRes.timings.duration);
  errorRate.add(
    !check(dRes, {
      'deep-dive cache 200': (r) => r.status === 200 && r.json('cached') === true,
    })
  );
}
