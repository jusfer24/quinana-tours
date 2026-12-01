// De dónde llegó la visita, para que el CRM sepa si el cliente vino de Instagram, de un
// buscador o directo. Django traduce este valor a una etiqueta fija (ver crm/origenes.py):
// aquí solo se averigua y se recuerda.
//
// Se guarda en sessionStorage porque el enlace con ?utm_source=... suele llevar a la portada
// y el formulario se envía después: sin recordarlo, el origen se perdería al navegar.

const STORAGE_KEY = "quinana:origen";

/** Dominio que refirió la visita, sin "www." y solo si viene de otro sitio. */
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

/**
 * Origen de esta visita: el utm_source de la URL o, si no hay, el dominio que la refirió.
 * El primero que se detecta en la sesión es el que vale (la visita original, no la última).
 */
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
			// Sin almacenamiento el origen solo vale para esta página: no es motivo de error.
		}
	}
	return origin;
}
