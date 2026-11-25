/* ChipAgent 前端兼容层（唯一保留项：/api RPC 守卫）。
 *
 * 前端已改为从源码构建（frontend-src），原先靠本文件打的三处补丁已按「能搬就搬」处理：
 *   - 供应商标签文案修正   → 已搬进 src/routes/settings.tsx（2026-09-10）
 *   - 右下角「检查更新」入口 → 已搬成 src/components/UpdaterDock.tsx（2026-09-10）
 *   - 供应商凭据守卫（本文件保留）：显示名唯一性校验、apiKeyEnv 按显示名派生、
 *     删供应商后清理遗留 credential —— 属于 RPC 信封层的纠正/拦截，放源码要侵入 dshClient，不划算。
 *
 * 由 frontend-src/index.html 的 <script src="/chipagent-runtime.js?v=N" defer> 引用；
 * 改本文件必须递增 ?v=，否则浏览器吃旧缓存。
 */
(function () {
  'use strict';
  const nativeFetch = window.fetch.bind(window);
  let llmView = null;
  const pendingCredentials = new Map();
  const pendingCleanupStorageKey = 'chipagent.pendingCredentialCleanup';
  const pendingCredentialCleanup = new Set();

  const providerIdHash = value => {
    let hash = 2166136261;
    for (const char of String(value || '')) {
      hash ^= char.codePointAt(0);
      hash = Math.imul(hash, 16777619);
    }
    return (hash >>> 0).toString(36);
  };
  const safeRef = value => {
    const raw = String(value || '');
    if (/^[A-Z_][A-Z0-9_]*$/.test(raw)) return raw;
    return `PROVIDER_${providerIdHash(raw).toUpperCase()}_API_KEY`;
  };
  const providerCredentialRef = value => `PROVIDER_${providerIdHash(String(value || '').trim()).toUpperCase()}_API_KEY`;
  const safeProviderId = value => {
    const raw = String(value || '').trim();
    let id = raw.toLowerCase()
      .normalize('NFKD').replace(/[\u0300-\u036f]/g, '')
      .replace(/[^a-z0-9_-]+/g, '-')
      .replace(/^[-_]+|[-_]+$/g, '')
      .replace(/[-_]{2,}/g, '-');
    if (/[^\x00-\x7f]/.test(raw) || !/^[a-z]/.test(id)) id = `provider-${providerIdHash(raw)}`;
    id = id.slice(0, 64).replace(/[-_]+$/g, '');
    return id || `provider-${providerIdHash(raw)}`;
  };
  const resultOk = payload => payload && payload.result && payload.result.ok === true;
  const rpcResponse = (rpcId, ok, valueOrMessage) => new Response(JSON.stringify({
    type: 'server-response', rpcId,
    result: ok ? { ok: true, value: valueOrMessage } : { ok: false, error: { code: 'internal', message: valueOrMessage, details: {} } },
  }), { status: 200, headers: { 'content-type': 'application/json' } });

  async function readJson(response) {
    try { return await response.clone().json(); } catch { return null; }
  }

  async function rpc(url, init, envelope, method, args) {
    // dsh 0.1.5：端点名两段式（ns/method），载荷为具名参数 {args:{...}}
    const target = String(url).replace(/\/api\/[^?]*(?=\?|$)/, `/api/${method}`);
    const body = JSON.stringify({ ...envelope, method, payload: { args } });
    return nativeFetch(target, { ...init, method: 'POST', body });
  }

  async function rpcRetry(url, init, envelope, method, payload, attempts = 60) {
    let lastError;
    for (let attempt = 0; attempt < attempts; attempt += 1) {
      try {
        const response = await rpc(url, init, envelope, method, payload);
        const result = await readJson(response);
        if (resultOk(result)) return response;
        lastError = new Error(result?.result?.error?.message || `${method} failed`);
      } catch (error) { lastError = error; }
      if (attempt + 1 < attempts) await new Promise(resolve => setTimeout(resolve, 1000));
    }
    throw lastError || new Error('DSH did not become ready');
  }

  function persistPendingCleanup() {
    try {
      if (pendingCredentialCleanup.size) localStorage.setItem(pendingCleanupStorageKey, JSON.stringify([...pendingCredentialCleanup]));
      else localStorage.removeItem(pendingCleanupStorageKey);
    } catch { /* retry state is best effort in restricted browser storage */ }
  }

  function queueCredentialCleanup(ref) {
    if (!ref) return;
    pendingCredentialCleanup.add(safeRef(ref));
    persistPendingCleanup();
  }

  try {
    for (const ref of JSON.parse(localStorage.getItem(pendingCleanupStorageKey) || '[]')) pendingCredentialCleanup.add(safeRef(ref));
  } catch { /* ignore damaged retry state */ }

  async function retryPendingCleanup(url, init, envelope) {
    for (const ref of [...pendingCredentialCleanup]) {
      try {
        await rpcRetry(url, init, envelope, 'credentials/unset', { ref }, 1);
        pendingCredentialCleanup.delete(ref);
        persistPendingCleanup();
      } catch { /* keep it queued for the next settings refresh */ }
    }
  }

  function addProviderDisplayName(secretValue) {
    const name = document.querySelector('input[placeholder="my-provider"]')?.value?.trim();
    const key = document.querySelector('input[placeholder="sk-..."]')?.value;
    return name && key === String(secretValue ?? '') ? name : '';
  }

  let lastSelectedRoute = null;

  function rememberView(payload) {
    const value = payload?.result?.value;
    if (value?.ns === 'llm-pi-ai') llmView = value;
    const found = value?.namespaces?.find?.(item => item.ns === 'llm-pi-ai');
    if (found) llmView = found;
  }

  function inferVisionByModelId(modelId) {
    const low = String(modelId || '').trim().toLowerCase();
    if (!low) return false;
    return /(-vl|vision|pixtral|llava|glm-4v|glm-ocr|gemini|claude-3|claude-4|claude-opus|claude-sonnet|claude-haiku|gpt-4o|gpt-4\.1|gpt-5|qwen36|qwen38)/.test(low);
  }

  function getActiveRoute() {
    let project = 'default';
    try {
      const p = new URLSearchParams(window.location.search).get('project');
      if (p && p.trim()) project = p.trim();
    } catch { /* ignore */ }
    let provider = '';
    let model = '';
    try {
      provider = localStorage.getItem(`chat_dsh_provider__${project}`) || '';
      model = localStorage.getItem(`chat_dsh_model__${project}`) || localStorage.getItem('chat_dsh_model') || '';
    } catch { /* ignore */ }
    if (!provider && lastSelectedRoute?.provider) provider = lastSelectedRoute.provider;
    if (!model && lastSelectedRoute?.model) model = lastSelectedRoute.model;
    return { provider: provider || 'halo', model: model || 'glm-5.2' };
  }

  function currentModelSupportsImages() {
    const { provider, model } = getActiveRoute();
    const providers = llmView?.value?.providers || {};
    const provModels = providers[provider]?.models;
    if (Array.isArray(provModels)) {
      const hit = provModels.find(m => m && m.id === model);
      if (hit && Array.isArray(hit.input)) {
        return hit.input.includes('image');
      }
    }
    for (const p of Object.values(providers)) {
      if (Array.isArray(p?.models)) {
        const hit = p.models.find(m => m && m.id === model);
        if (hit && Array.isArray(hit.input)) {
          return hit.input.includes('image');
        }
      }
    }
    return inferVisionByModelId(model);
  }

  window.fetch = async function chipAgentFetch(input, init) {
    const url = typeof input === 'string' ? input : input?.url || (typeof Request !== 'undefined' && input instanceof Request ? input.url : '');
    const method = String(init?.method || input?.method || 'GET').toUpperCase();
    if (method === 'POST' && /(?:^|\/)(?:api|chipagent-api)\/ocr(?:$|\?)/.test(url)) {
      if (currentModelSupportsImages()) {
        return new Response(JSON.stringify({ ok: true, text: '', skipped: 'multimodal_model' }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        });
      }
      return nativeFetch(input, init);
    }
    if (method !== 'POST' || !/\/dsh\/api\//.test(url)) return nativeFetch(input, init);
    let envelope;
    try { envelope = JSON.parse(init?.body || ''); } catch { return nativeFetch(input, init); }
    if (envelope.method === 'session/selectModel') {
      const req = envelope.payload?.args?.request;
      if (req?.provider && req?.model) {
        lastSelectedRoute = { provider: String(req.provider), model: String(req.model) };
      }
    }

    if (envelope.method === 'credentials/set') {
      const originalRef = envelope.payload?.args?.ref;
      const displayName = addProviderDisplayName(envelope.payload?.args?.value);
      const ref = displayName ? providerCredentialRef(displayName) : safeRef(originalRef);
      const providers = llmView?.value?.providers || {};
      if (displayName && Object.values(providers).some(provider => provider?.displayName === displayName)) {
        return rpcResponse(envelope.rpcId, false, `供应商显示名称“${displayName}”已存在，请换一个名称`);
      }
      const alreadyReferenced = Object.values(providers).some(provider => provider?.apiKeyEnv === ref || provider?.apiKeyEnv === originalRef);
      envelope.payload.args.ref = ref;
      if (!alreadyReferenced) {
        const response = await nativeFetch(url, { ...init, body: JSON.stringify(envelope) });
        const payload = await readJson(response);
        if (!resultOk(payload)) return response;
        const record = { url, init, envelope, ref, value: envelope.payload.args.value };
        record.timer = setTimeout(async () => {
          pendingCredentials.delete(ref);
          try { await rpcRetry(url, init, envelope, 'credentials/unset', { ref }, 10); }
          catch { queueCredentialCleanup(ref); }
        }, 10000);
        pendingCredentials.set(ref, record);
        return response;
      }
      return nativeFetch(url, { ...init, body: JSON.stringify(envelope) });
    }

    if (envelope.method === 'settings/update' && envelope.payload?.args?.ns === 'llm-pi-ai' && envelope.payload.args.patch?.providers) {
      const before = llmView?.value?.providers || {};
      let patchProviders = envelope.payload.args.patch.providers || {};
      const rawPatchIds = Object.keys(patchProviders);
      const fullMap = rawPatchIds.length === 0 || rawPatchIds.every(id => {
        const provider = patchProviders[id];
        return provider && typeof provider === 'object' && ('baseURL' in provider || 'api' in provider || 'displayName' in provider);
      });
      if (fullMap) {
        const normalizedProviders = {};
        for (const [rawId, provider] of Object.entries(patchProviders)) {
          let id = /^[a-z][a-z0-9_-]{0,63}$/.test(rawId) ? rawId : safeProviderId(rawId);
          if (id in normalizedProviders || (id in before && rawId !== id)) {
            const suffix = `-${providerIdHash(rawId)}`;
            id = `${id.slice(0, 64 - suffix.length)}${suffix}`;
          }
          normalizedProviders[id] = {
            ...provider,
            displayName: provider.displayName || rawId,
          };
        }
        patchProviders = normalizedProviders;
        envelope.payload.args.patch.providers = patchProviders;
        const patchIds = Object.keys(patchProviders);
        const added = patchIds.filter(id => !(id in before));
        const removed = Object.keys(before).filter(id => !(id in patchProviders));
        for (const id of added) {
          patchProviders[id] = {
            ...patchProviders[id],
            apiKeyEnv: providerCredentialRef(patchProviders[id].displayName || id),
          };
        }
        const ops = [
          ...added.map(id => ({ op: 'set', path: ['providers', id], value: patchProviders[id] })),
          ...removed.map(id => ({ op: 'unset', path: ['providers', id] })),
        ];
        if (ops.length) {
          const response = await rpc(url, init, envelope, 'settings/mutate', {
            ns: 'llm-pi-ai', ops, expectedRevision: envelope.payload.args.expectedRevision,
          });
          const payload = await readJson(response);
          if (!resultOk(payload)) {
            for (const id of added) {
              const ref = safeRef(patchProviders[id].apiKeyEnv);
              const pending = pendingCredentials.get(ref);
              if (!pending) continue;
              clearTimeout(pending.timer);
              pendingCredentials.delete(ref);
              try { await rpcRetry(pending.url, pending.init, pending.envelope, 'credentials/unset', { ref }, 10); }
              catch { queueCredentialCleanup(ref); }
            }
            return response;
          }
          rememberView(payload);
          for (const id of added) {
            const ref = safeRef(patchProviders[id].apiKeyEnv);
            const pending = pendingCredentials.get(ref);
            if (!pending) continue;
            clearTimeout(pending.timer);
            pendingCredentials.delete(ref);
          }
          for (const id of removed) {
            const ref = before[id]?.apiKeyEnv;
            const stillUsed = Object.entries(patchProviders).some(([other, provider]) => other !== id && provider?.apiKeyEnv === ref);
            if (ref && !stillUsed) {
              const cleanupRef = safeRef(ref);
              try {
                await rpcRetry(url, init, envelope, 'credentials/unset', { ref: cleanupRef }, 3);
                pendingCredentialCleanup.delete(cleanupRef);
                persistPendingCleanup();
              } catch (error) {
                queueCredentialCleanup(cleanupRef);
                throw new Error(`供应商已删除，但凭据清理暂未完成，已加入自动重试：${error.message}`);
              }
            }
          }
          return response;
        }
      }
    }

    const response = await nativeFetch(input, init);
    if (envelope.method === 'settings/describe' || envelope.method.startsWith('settings/')) {
      rememberView(await readJson(response));
      if (envelope.method === 'settings/describe' && pendingCredentialCleanup.size) {
        await retryPendingCleanup(url, init, envelope);
      }
    }
    return response;
  };
}());
