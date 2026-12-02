// En sessionStorage: el formulario suele enviarse en otra página y el origen se perdería.

const STORAGE_KEY = "quinana:origen";

function referrerDomain(): string {
	if (!document.referrer) return "";
	try {
		const { hostname } = new URL(document.referrer);
		if (hostname === location.hostname) return "";
		return hostname.replace(/^www\./, "");
	} catch {
		return "";
	}
}

// Vale el primero de la sesión (la visita original, no la última).
export function trackOrigin(): string {
	// En modo privado o con las cookies bloqueadas, sessionStorage lanza al tocarlo.
	let stored = "";
	try {
		stored = sessionStorage.getItem(STORAGE_KEY) ?? "";
	} catch {
		stored = "";
	}

	const params = new URLSearchParams(location.search);
	const current = (params.get("utm_source") ?? params.get("origen") ?? referrerDomain()).trim();
	const origin = stored || current;
	if (origin && origin !== stored) {
		try {
			sessionStorage.setItem(STORAGE_KEY, origin);
		} catch {
			// Sin almacenamiento, el origen solo vale para esta página.
		}
	}
	return origin;
}
