/** 公开页面弱网缓存策略：页面与 Service Worker 共用，可由 Node 直接测试。 */

(function exposeOfflineCache(root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  root.OfflineCache = api;
})(typeof globalThis !== "undefined" ? globalThis : self, function createOfflineCache() {
  const CACHE_VERSION = "20261229-3";
  const STATIC_CACHE = `railway-public-static-${CACHE_VERSION}`;
  const DATA_CACHE = "railway-public-data-v1";
  const STATIC_CACHE_PREFIX = "railway-public-static-";
  const PRECACHE_URLS = Object.freeze([
    "/exhibit.html",
    "/task.html",
    "/exhibit.css",
    "/exhibit.js",
    "/exhibit-cache.js",
    "/offline-cache.js",
    "/task.css",
    "/task.js",
    "/privacy.html",
    "/privacy.css",
    "/rail-theme.css",
    "/rail-hero.svg",
    "/images/rail-landscape.jpg",
    "/images/rail-night-closeup.jpg",
    "/images/rail-night-platform.jpg",
    "/manifest.webmanifest",
    "/app-icon.svg",
  ]);
  const EXHIBIT_ROUTE = /^\/exhibit\/[^/]+\/[^/]+$/;
  const TASK_ROUTE = /^\/task\/[^/]+$/;
  const PRIVACY_ROUTE = /^\/privacy(?:\.html)?$/;
  const EXHIBIT_API_ROUTE = /^\/api\/public\/exhibits\/[^/]+\/[^/]+$/;
  const TASK_API_ROUTE = /^\/api\/public\/tasks\/[^/]+$/;

  function isCacheablePublicData(pathname) {
    return EXHIBIT_API_ROUTE.test(pathname) || TASK_API_ROUTE.test(pathname);
  }

  function isPrecachedStatic(pathname) {
    return PRECACHE_URLS.includes(pathname);
  }

  function shellForPath(pathname) {
    if (EXHIBIT_ROUTE.test(pathname)) return "/exhibit.html";
    if (TASK_ROUTE.test(pathname)) return "/task.html";
    if (PRIVACY_ROUTE.test(pathname)) return "/privacy.html";
    return null;
  }

  function isNetworkFailure({ online = true, error = null, responseStatus = null } = {}) {
    return !online || error instanceof TypeError || responseStatus === 0;
  }

  function classifyDataFetch({
    responseStatus = null,
    responseOk = false,
    networkFailure = false,
    cacheHit = false,
    isJson = true,
  }) {
    if (networkFailure || responseStatus === 0) {
      return cacheHit ? { action: "use-cache" } : { action: "network-error" };
    }
    if (responseStatus === 404) return { action: "delete-cache" };
    if (responseOk && isJson) return { action: "cache-and-return" };
    return { action: "return-response" };
  }

  function readStoredJson(storage, key) {
    if (!storage) return null;
    const raw = storage.getItem(key);
    if (!raw) return null;
    try {
      return JSON.parse(raw);
    } catch {
      storage.removeItem(key);
      return null;
    }
  }

  function writeStoredJson(storage, key, value) {
    if (!storage) return false;
    try {
      storage.setItem(key, JSON.stringify(value));
      return true;
    } catch {
      return false;
    }
  }

  function removeStoredValue(storage, key) {
    if (!storage) return;
    try {
      storage.removeItem(key);
    } catch {
      // 隐私模式或存储已满时忽略本地清理失败。
    }
  }

  function exhibitVersionLabel(data, offline = false) {
    const version = Number(data?.content_version || 0);
    if (offline) {
      return version
        ? `离线缓存 ${CACHE_VERSION} · 内容版本 v${version}`
        : `离线缓存 ${CACHE_VERSION}`;
    }
    return version ? `内容版本 v${version} · 在线已核对` : "内容版本待核对";
  }

  function taskVersionLabel(task, offline = false) {
    const version = Number(task?.version_number || 0);
    const suffix = offline
      ? `离线缓存 ${CACHE_VERSION}`
      : "在线已核对";
    return version ? `内容版本 v${version} · ${suffix}` : suffix;
  }

  function registerServiceWorker(navigatorLike) {
    if (!navigatorLike?.serviceWorker?.register) return Promise.resolve(null);
    return navigatorLike.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => null);
  }

  return {
    CACHE_VERSION,
    STATIC_CACHE,
    DATA_CACHE,
    STATIC_CACHE_PREFIX,
    PRECACHE_URLS,
    isCacheablePublicData,
    isPrecachedStatic,
    shellForPath,
    isNetworkFailure,
    classifyDataFetch,
    readStoredJson,
    writeStoredJson,
    removeStoredValue,
    exhibitVersionLabel,
    taskVersionLabel,
    registerServiceWorker,
  };
});
