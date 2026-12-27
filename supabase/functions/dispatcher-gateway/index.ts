// Public transport only. The upstream verifies every non-health request's HMAC.
const upstream = "https://pc-dispatcher-assistant.vercel.app";
const allowed = new Set(["/healthz", "/api/v1/bootstrap", "/api/v1/events", "/api/v1/control"]);

Deno.serve(async (req: Request) => {
  const pathname = new URL(req.url).pathname;
  const marker = "/dispatcher-gateway";
  const index = pathname.indexOf(marker);
  const path = index >= 0 ? pathname.slice(index + marker.length) : "";
  if (!allowed.has(path) || (path === "/healthz" ? req.method !== "GET" : req.method !== "POST")) {
    return new Response("Not found", { status: 404 });
  }
  const headers = new Headers();
  if (path !== "/healthz") {
    const time = req.headers.get("x-event-time"), signature = req.headers.get("x-event-signature");
    if (!time || !signature || !/^\d{10}$/.test(time) || !/^[a-f0-9]{64}$/i.test(signature)) {
      return new Response("Unauthorized", { status: 401 });
    }
    headers.set("content-type", "application/json");
    headers.set("x-event-time", time);
    headers.set("x-event-signature", signature);
  }
  const body = path === "/healthz" ? undefined : await req.arrayBuffer();
  if (body && body.byteLength > 65536) return new Response("Too large", { status: 413 });
  try {
    const response = await fetch(upstream + path, {
      method: req.method, headers, body, redirect: "error", signal: AbortSignal.timeout(20000),
    });
    return new Response(response.body, {
      status: response.status, headers: { "content-type": response.headers.get("content-type") || "application/json",
        "cache-control": "no-store" },
    });
  } catch {
    return new Response("Upstream unavailable", { status: 503 });
  }
});
