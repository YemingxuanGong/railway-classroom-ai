/** 公开讲解与任务页面 Service Worker：只缓存已审核公开文字，不缓存问答或反馈。 */

if (typeof importScripts === "function") {
  importScripts("/offline-cache.js");
}

(function exposeServiceWorker(root, factory) {
  const offlineCache = root.OfflineCache || (
    typeof require === "function" ? require("./offline-cache.js") : null
  );
  const api = factory(offlineCache, root);
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
    return;
  }
  api.register();
})(typeof self !== "undefined" ? self : globalThis, function createModule(OfflineCache, root) {
  function createServiceWorker(options = {}) {
    const cacheStorage = options.cacheStorage || root.caches;
    const fetchImpl = options.fetchImpl || ((input, init) => root.fetch(input, init));
    const origin = options.origin || root.location?.origin || "";

    async function markCachedResponse(response) {
      if (!response?.ok) return response;
      const headers = new root.Headers(response.headers);
      headers.delete("content-encoding");
      headers.delete("content-length");
      headers.set("X-Railway-Cache", "offline");
      const body = await response.arrayBuffer();
      return new root.Response(body, {
        status: response.status,
        statusText: response.statusText,
        headers,
      });
    }

    async function install() {
      const cache = await cacheStorage.open(OfflineCache.STATIC_CACHE);
      await cache.addAll(OfflineCache.PRECACHE_URLS);
    }

    async function activate() {
      const keys = await cacheStorage.keys();
      const stale = keys.filter(
        (key) => key.startsWith(OfflineCache.STATIC_CACHE_PREFIX)
          && key !== OfflineCache.STATIC_CACHE,
      );
      await Promise.all(stale.map((key) => cacheStorage.delete(key)));
    }

    async function fetchPublicData(request) {
      const cache = await cacheStorage.open(OfflineCache.DATA_CACHE);
      let response;
      try {
        response = await fetchImpl(request);
      } catch (error) {
        const cached = await cache.match(request);
        const decision = OfflineCache.classifyDataFetch({
          networkFailure: true,
          cacheHit: Boolean(cached),
        });
        if (decision.action === "use-cache") return markCachedResponse(cached);
        throw error;
      }

      const decision = OfflineCache.classifyDataFetch({
        responseStatus: response.status,
        responseOk: response.ok,
        isJson: (response.headers.get("content-type") || "").includes("application/json"),
      });
      if (decision.action === "delete-cache") {
        await cache.delete(request);
      } else if (decision.action === "cache-and-return") {
        await cache.put(request, response.clone());
      } else if (decision.action === "network-error") {
        const cached = await cache.match(request);
        if (cached) return markCachedResponse(cached);
        throw new TypeError("网络请求失败");
      }
      return response;
    }

    async function fetchNavigation(request, shellPath) {
      let response;
      try {
        response = await fetchImpl(request);
      } catch {
        const cache = await cacheStorage.open(OfflineCache.STATIC_CACHE);
        return (await cache.match(shellPath)) || root.Response.error();
      }
      if (response.ok) {
        const cache = await cacheStorage.open(OfflineCache.STATIC_CACHE);
        await cache.put(shellPath, response.clone());
      }
      return response;
    }

    async function fetchStatic(request) {
      const cache = await cacheStorage.open(OfflineCache.STATIC_CACHE);
      const cached = await cache.match(request);
      if (cached) return cached;
      const response = await fetchImpl(request);
      if (response.ok) await cache.put(request, response.clone());
      return response;
    }

    async function handleRequest(request) {
      if (request.method !== "GET") return fetchImpl(request);
      const url = new URL(request.url);
      if (origin && url.origin !== origin) return fetchImpl(request);
      if (OfflineCache.isCacheablePublicData(url.pathname)) {
        return fetchPublicData(request);
      }
      if (request.mode === "navigate") {
        const shellPath = OfflineCache.shellForPath(url.pathname);
        if (shellPath) return fetchNavigation(request, shellPath);
      }
      if (OfflineCache.isPrecachedStatic(url.pathname)) return fetchStatic(request);
      return fetchImpl(request);
    }

    return {
      install,
      activate,
      handleRequest,
      fetchPublicData,
      fetchNavigation,
    };
  }

  function register() {
    const worker = createServiceWorker();
    root.addEventListener("install", (event) => {
      event.waitUntil(worker.install().then(() => root.skipWaiting()));
    });
    root.addEventListener("activate", (event) => {
      event.waitUntil(worker.activate().then(() => root.clients?.claim?.()));
    });
    root.addEventListener("fetch", (event) => {
      event.respondWith(worker.handleRequest(event.request));
    });
  }

  return { createServiceWorker, register };
});
