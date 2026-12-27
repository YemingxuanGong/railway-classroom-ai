/** 展项缓存加载决策：浏览器与服务端明确状态分离，可由 Node 直接测试。 */

(function exposeExhibitCache(root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  root.ExhibitCache = api;
})(typeof globalThis !== "undefined" ? globalThis : window, function createExhibitCache() {
  function readCachedExhibit(storage, cacheKey) {
    const cached = storage.getItem(cacheKey);
    if (!cached) return null;
    try {
      const parsed = JSON.parse(cached);
      return parsed?.exhibit && parsed?.modes ? parsed : null;
    } catch {
      storage.removeItem(cacheKey);
      return null;
    }
  }

  function classifyLoadFailure({ responseStatus, online, networkFailure, storage, cacheKey }) {
    if (responseStatus === 404) {
      storage.removeItem(cacheKey);
      return { kind: "unpublished", data: null };
    }
    if (networkFailure || responseStatus === 0) {
      const cached = readCachedExhibit(storage, cacheKey);
      if (cached) return { kind: "cached", data: cached };
    }
    return { kind: "error", data: null };
  }

  return { readCachedExhibit, classifyLoadFailure };
});
