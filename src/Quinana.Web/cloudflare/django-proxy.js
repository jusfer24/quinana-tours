// Un solo dominio: las cookies de Django quedan como propias y Safari o Brave no las bloquean.

const DEFAULT_DJANGO_URL = "https://quinana-api.onrender.com";

// Clean Code (DRY): las cinco rutas de functions/ reexportan este proxy en vez de repetirlo.
export async function proxyToDjango({ request, env }) {
	const djangoUrl = (env.DJANGO_URL || DEFAULT_DJANGO_URL).replace(/\/$/, "");
	const url = new URL(request.url);
	const headers = new Headers(request.headers);
	headers.delete("Host"); // Render enruta por el host de Django, no el del sitio

	const response = await fetch(`${djangoUrl}${url.pathname}${url.search}`, {
		method: request.method,
		headers,
		body: ["GET", "HEAD"].includes(request.method) ? undefined : request.body,
		redirect: "manual",
	});

	const proxied = new Response(response.body, response);
	const location = proxied.headers.get("Location");
	if (location?.startsWith(djangoUrl)) {
		proxied.headers.set("Location", url.origin + location.slice(djangoUrl.length));
	}
	return proxied;
}
