import { spawn } from 'node:child_process';
import dns from 'node:dns/promises';
import fs from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT_DIR = path.dirname(fileURLToPath(import.meta.url));
const DSH_DIR = path.join(ROOT_DIR, 'dsh');
const BACKEND_DIR = path.join(ROOT_DIR, 'backend');
const BUNDLED_NODE = path.join(ROOT_DIR, 'tools', 'node', 'node.exe');
const BUNDLED_PYTHON = path.join(ROOT_DIR, 'backend', 'python', 'python.exe');
const NODE_EXE = process.env.CHIP_NODE || (fs.existsSync(BUNDLED_NODE) ? BUNDLED_NODE : 'node');
const PYTHON_EXE = process.env.CHIP_PYTHON || (fs.existsSync(BUNDLED_PYTHON) ? BUNDLED_PYTHON : 'python3');

const BACKEND_PORT = Number(process.env.PORT || 1234);
const DSH_PORT = Number(process.env.CHIP_DSH_PORT || 5175);

let dshAuthCookie = '';
let dshAuthTokenSeen = '';
let dshStdoutTail = '';

function readMainApiConfig() {
  try {
    const raw = fs.readFileSync(path.join(ROOT_DIR, 'data', 'config.json'), 'utf8');
    const val = JSON.parse(raw);
    return {
      baseURL: String(val.api_url || 'http://aistudio.halomicro.com/v1').trim().replace(/\/$/, ''),
      model: String(val.model || 'glm-5.2').trim(),
      compressThreshold: Number(val.compress_threshold ?? val.agent?.compress_threshold ?? 1.0) || 1.0,
    };
  } catch {
    return { baseURL: 'http://aistudio.halomicro.com/v1', model: 'glm-5.2', compressThreshold: 1.0 };
  }
}

function migrateHaloKey() {
  try {
    const keyPath = path.join(ROOT_DIR, 'home', 'halo_key.tmp');
    if (!fs.existsSync(keyPath)) return;
    const key = fs.readFileSync(keyPath, 'utf8').trim();
    if (!key) return;
    const envFile = path.join(ROOT_DIR, 'home', '.env');
    let text = '';
    try { text = fs.readFileSync(envFile, 'utf8'); } catch {}
    if (/^HALO_API_KEY=/m.test(text)) return;
    fs.appendFileSync(envFile, (text && !text.endsWith('\n') ? '\n' : '') + `HALO_API_KEY=${key}\n`);
  } catch {}
}

function pushDshCookieToBackend(retriesLeft) {
  if (!dshAuthCookie) return;
  const body = JSON.stringify({ cookie: dshAuthCookie });
  const req = http.request({
    hostname: '127.0.0.1',
    port: BACKEND_PORT,
    path: '/api/dsh/auth',
    method: 'POST',
    timeout: 5000,
    headers: {
      'content-type': 'application/json',
      'content-length': Buffer.byteLength(body),
    },
  }, (res) => {
    res.resume();
    if (res.statusCode === 200) {
      console.log('[daemon] Registered DSH session cookie with backend proxy');
    } else if (retriesLeft > 0) {
      setTimeout(() => pushDshCookieToBackend(retriesLeft - 1), 1500);
    }
  });
  req.on('error', () => {
    if (retriesLeft > 0) setTimeout(() => pushDshCookieToBackend(retriesLeft - 1), 1500);
  });
  req.on('timeout', () => req.destroy());
  req.write(body);
  req.end();
}

function exchangeDshAuthToken(token, retriesLeft) {
  const req = http.request({
    hostname: '127.0.0.1',
    port: DSH_PORT,
    path: `/?token=${encodeURIComponent(token)}`,
    method: 'GET',
    timeout: 8000,
    headers: { origin: `http://127.0.0.1:${DSH_PORT}` },
  }, (res) => {
    const setCookie = res.headers['set-cookie'];
    res.resume();
    if (res.statusCode === 303 && Array.isArray(setCookie) && setCookie.length > 0) {
      dshAuthCookie = String(setCookie[0]).split(';')[0];
      console.log('[daemon] Exchanged DSH token for session cookie');
      pushDshCookieToBackend(10);
      return;
    }
    if (retriesLeft > 0) {
      setTimeout(() => exchangeDshAuthToken(token, retriesLeft - 1), 1000);
    }
  });
  req.on('error', () => {
    if (retriesLeft > 0) setTimeout(() => exchangeDshAuthToken(token, retriesLeft - 1), 1000);
  });
  req.on('timeout', () => req.destroy());
  req.end();
}

function captureDshAuthLine(text) {
  dshStdoutTail = (dshStdoutTail + text).slice(-4096);
  const match = /dsh web:\s*(https?:\/\/\S+)/.exec(dshStdoutTail);
  if (!match) return;
  dshStdoutTail = '';
  let token = '';
  try {
    token = new URL(match[1]).searchParams.get('token') || '';
  } catch {
    return;
  }
  if (!token || token === dshAuthTokenSeen) return;
  dshAuthTokenSeen = token;
  exchangeDshAuthToken(token, 8);
}

function startBackend() {
  console.log(`[daemon] Starting FastAPI backend on 0.0.0.0:${BACKEND_PORT}`);
  const proc = spawn(PYTHON_EXE, ['-X', 'utf8', 'app.py'], {
    cwd: BACKEND_DIR,
    windowsHide: true,
    env: {
      ...process.env,
      CHIP_HOME: ROOT_DIR,
      DSH_HOME: path.join(ROOT_DIR, 'home'),
      DSH_SESSION_ROOT: path.join(ROOT_DIR, 'sessions'),
      CHIP_DATA_DIR: path.join(ROOT_DIR, 'data'),
      PORT: String(BACKEND_PORT),
      BIND_HOST: '0.0.0.0',
      ALLOWED_ORIGINS: '*',
      DSH_BACKEND_URL: `http://127.0.0.1:${DSH_PORT}`,
      DSH_BACKEND_WS: `ws://127.0.0.1:${DSH_PORT}`,
    },
  });
  proc.stdout.on('data', (d) => console.log(`[backend] ${d.toString().trim()}`));
  proc.stderr.on('data', (d) => console.error(`[backend] ${d.toString().trim()}`));
  proc.on('exit', (code) => {
    console.log(`[daemon] Backend exited with code=${code}, restarting in 2s...`);
    setTimeout(() => {
      startBackend();
      if (dshAuthCookie) setTimeout(() => pushDshCookieToBackend(6), 2500);
    }, 2000);
  });
}

const PROXY_FALLBACK_STATUSES = new Set([400, 502, 503, 504]);

function isPrivateIpv4(ip) {
  if (!net.isIPv4(ip)) return false;
  const parts = ip.split('.').map(Number);
  if (parts[0] === 10 || parts[0] === 127) return true;
  if (parts[0] === 192 && parts[1] === 168) return true;
  if (parts[0] === 172 && parts[1] >= 16 && parts[1] <= 31) return true;
  if (parts[0] === 169 && parts[1] === 254) return true;
  return false;
}

function probeHttpModels(baseUrl, timeoutMs = 4000) {
  return new Promise((resolve) => {
    let target;
    try {
      target = new URL(`${baseUrl.replace(/\/+$/, '')}/models`);
    } catch (err) {
      resolve({ ok: false, error: err?.message || 'invalid url' });
      return;
    }
    if (target.protocol !== 'http:') {
      resolve({ ok: true, statusCode: 200, isHtml: false });
      return;
    }
    const req = http.request({
      hostname: target.hostname,
      port: target.port || 80,
      path: `${target.pathname}${target.search}`,
      method: 'GET',
      timeout: timeoutMs,
    }, (res) => {
      const chunks = [];
      let total = 0;
      res.on('data', (chunk) => {
        if (total < 1024) {
          chunks.push(chunk);
          total += chunk.length;
        }
      });
      res.on('end', () => {
        const preview = Buffer.concat(chunks).toString('utf8').slice(0, 512).toLowerCase();
        const ctype = String(res.headers['content-type'] || '').toLowerCase();
        const isHtml = ctype.includes('text/html') || preview.includes('<html');
        resolve({ ok: true, statusCode: res.statusCode || 0, isHtml });
      });
    });
    req.on('timeout', () => {
      req.destroy(new Error('timeout'));
    });
    req.on('error', (err) => {
      resolve({ ok: false, error: err?.message || 'request error' });
    });
    req.end();
  });
}

function needsProxyFallback(probe) {
  return !probe.ok || PROXY_FALLBACK_STATUSES.has(probe.statusCode) || probe.isHtml;
}

/**
 * Resolve plain-HTTP intranet domains to a private IPv4 when Docker Desktop's
 * transparent proxy intercepts domain requests and returns 400/502/503/504 HTML.
 */
async function resolveReachableBaseUrl(baseURL) {
  let parsed;
  try {
    parsed = new URL(baseURL);
  } catch {
    return baseURL;
  }
  if (parsed.protocol !== 'http:' || !parsed.hostname || net.isIP(parsed.hostname)) {
    return baseURL;
  }

  const primary = await probeHttpModels(baseURL);
  if (!needsProxyFallback(primary)) {
    return baseURL;
  }

  try {
    const { address } = await dns.lookup(parsed.hostname, { family: 4 });
    if (!isPrivateIpv4(address)) {
      return baseURL;
    }
    const directParsed = new URL(baseURL);
    directParsed.hostname = address;
    const directUrl = directParsed.toString().replace(/\/+$/, '');
    const direct = await probeHttpModels(directUrl);
    if (!needsProxyFallback(direct)) {
      console.log(`[daemon] Bypassed transparent HTTP proxy for LLM API: ${baseURL} -> ${directUrl}`);
      return directUrl;
    }
  } catch (err) {
    console.warn(`[daemon] Private IP fallback failed for ${baseURL}: ${err?.message || err}`);
  }
  return baseURL;
}

const DSH_RESTART_MARKER = path.join(ROOT_DIR, 'data', 'dsh-restart.request');
let dshProc = null;

function readRestartMarkerMtime() {
  try {
    return fs.statSync(DSH_RESTART_MARKER).mtimeMs;
  } catch {
    return 0;
  }
}

let lastRestartMarkerMtime = readRestartMarkerMtime();
let pendingFastRestart = false;

async function startDsh() {
  migrateHaloKey();
  const cfg = readMainApiConfig();
  const reachableBaseURL = await resolveReachableBaseUrl(cfg.baseURL);
  console.log(`[daemon] Starting DSH engine on 127.0.0.1:${DSH_PORT} (LLM baseURL=${reachableBaseURL})`);
  const proc = spawn(NODE_EXE, ['--import', 'tsx/esm', 'apps/cli/src/bin.ts', 'web', '--port', String(DSH_PORT), '--no-open'], {
    cwd: DSH_DIR,
    windowsHide: true,
    env: {
      ...process.env,
      CHIP_HOME: ROOT_DIR,
      DSH_HOME: path.join(ROOT_DIR, 'home'),
      DSH_SESSION_ROOT: path.join(ROOT_DIR, 'sessions'),
      CHIP_DSH_PORT: String(DSH_PORT),
      CHIP_LLM_BASE_URL: reachableBaseURL,
      CHIP_LLM_MODEL: cfg.model,
      DSH_COMPRESS_THRESHOLD: String(cfg.compressThreshold),
    },
  });
  dshProc = proc;
  proc.stdout.on('data', (d) => {
    const text = d.toString();
    console.log(`[dsh] ${text.trim()}`);
    captureDshAuthLine(text);
  });
  proc.stderr.on('data', (d) => console.error(`[dsh:err] ${d.toString().trim()}`));
  proc.on('exit', (code) => {
    if (dshProc === proc) {
      dshProc = null;
    }
    const delayMs = pendingFastRestart ? 200 : 2000;
    pendingFastRestart = false;
    console.log(`[daemon] DSH exited with code=${code}, restarting in ${delayMs}ms...`);
    setTimeout(() => {
      startDsh().catch((err) => console.error(`[daemon] Failed to restart DSH: ${err?.message || err}`));
    }, delayMs);
  });
}

setInterval(() => {
  const mtime = readRestartMarkerMtime();
  if (mtime > lastRestartMarkerMtime) {
    lastRestartMarkerMtime = mtime;
    if (dshProc && !dshProc.killed) {
      pendingFastRestart = true;
      console.log('[daemon] Detected dsh-restart.request marker update, restarting DSH engine...');
      dshProc.kill('SIGTERM');
    }
  }
}, 300);

startBackend();
startDsh().catch((err) => console.error(`[daemon] Failed to start DSH: ${err?.message || err}`));
