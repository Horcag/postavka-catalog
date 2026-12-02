const serverRoot = "/api";

async function requestJson(url, signal) {
  const timeout = new AbortController();
  const timer = setTimeout(() => timeout.abort(), 5200);
  const abort = () => timeout.abort();
  if (signal?.aborted) abort();
  signal?.addEventListener("abort", abort, { once: true });
  try {
    const response = await fetch(url, { signal: timeout.signal, cache: "no-cache", credentials: "omit" });
    if (!response.ok) throw new Error("HTTP " + response.status);
    return await response.json();
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", abort);
  }
}

function configuredBase(value) {
  if (typeof value !== "string" || !value.trim()) return null;
  const url = new URL(value, document.baseURI);
  if (!["https:", "http:"].includes(url.protocol) || url.username || url.password) return null;
  url.search = "";
  url.hash = "";
  return url.href.replace(/\/+$/, "");
}

export async function connectService() {
  let base;
  try {
    const config = await requestJson("./runtime-config.json");
    base = configuredBase(config.apiBase);
  } catch {
    base = configuredBase(serverRoot);
  }
  return {
    async dataset(name, validate) {
      if (base) {
        try {
          const value = validate(await requestJson(base + "/" + name));
          return { value, live: true };
        } catch { /* Continue with the bundled copy. */ }
      }
      return { value: validate(await requestJson("./data/" + name + ".json")), live: false };
    },
    status() { return base ? requestJson(base + "/status") : Promise.resolve(null); },
    searchDiscovery(filter, signal) {
      const query = new URLSearchParams(Object.entries(filter).filter(([, value]) => value !== ""));
      return requestJson(base + "/discovery/search?" + query, signal);
    },
    search(filter, signal) {
      const query = new URLSearchParams();
      for (const [key, value] of Object.entries({ q: filter.query, category: filter.category, product: filter.product, region: filter.region, city: filter.city })) {
        if (value) query.set(key, value);
      }
      return requestJson(base + "/search?" + query, signal);
    }
  };
}
