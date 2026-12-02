// Cada foto se mide una sola vez y con reintentos: inferSize en cada <Image/> tumbaba la página con el servidor de Django.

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

export async function medidasDeFotos(urls: (string | null | undefined)[]): Promise<Map<string, Medidas>> {
	const unicas = [...new Set(urls.filter((url): url is string => Boolean(url)))];
	const pares = await Promise.all(unicas.map(async (url) => [url, await medidasDeFoto(url)] as const));
	return new Map(pares);
}
