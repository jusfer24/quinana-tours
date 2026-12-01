// Medidas de las fotos que sirve Django (catálogo del CRM), para <Image/> con width y height.
//
// `inferSize` descarga el inicio de la foto en cada <Image/>: la portada y la lista de tours
// repiten las mismas fotos, y con el servidor de desarrollo de Django alguna petición fallaba y
// tumbaba la página entera. Aquí cada foto se mide una sola vez, con reintentos, y si aun así
// falla se usa una medida por defecto (la foto se ve igual: solo cambia la proporción reservada).
// Solo para el servidor (frontmatter de Astro): importa astro:assets.

import { inferRemoteSize } from "astro:assets";

export interface Medidas {
	width: number;
	height: number;
}

const POR_DEFECTO: Medidas = { width: 1600, height: 1067 };
const INTENTOS = 3;
const medidas = new Map<string, Promise<Medidas>>();

async function medir(url: string): Promise<Medidas> {
	for (let intento = 1; intento <= INTENTOS; intento++) {
		try {
			const { width, height } = await inferRemoteSize(url);
			if (width && height) return { width, height };
		} catch (error) {
			if (intento === INTENTOS) {
				console.warn(`[fotos] No se pudieron leer las medidas de ${url}; se usan ${POR_DEFECTO.width}×${POR_DEFECTO.height}.`, error);
			} else {
				await new Promise((listo) => setTimeout(listo, 200 * intento));
			}
		}
	}
	return POR_DEFECTO;
}

/** Ancho y alto de una foto remota, medidos una sola vez por URL. */
export function medidasDeFoto(url: string): Promise<Medidas> {
	let pendiente = medidas.get(url);
	if (!pendiente) {
		pendiente = medir(url).then((resultado) => {
			// Si falló, no se guarda: se vuelve a intentar en la próxima página.
			if (resultado === POR_DEFECTO) medidas.delete(url);
			return resultado;
		});
		medidas.set(url, pendiente);
	}
	return pendiente;
}

/** Medidas de varias fotos a la vez, en un Map por URL (las vacías se omiten). */
export async function medidasDeFotos(urls: (string | null | undefined)[]): Promise<Map<string, Medidas>> {
	const unicas = [...new Set(urls.filter((url): url is string => Boolean(url)))];
	const pares = await Promise.all(unicas.map(async (url) => [url, await medidasDeFoto(url)] as const));
	return new Map(pares);
}
