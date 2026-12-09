// CATALOG_API_URL (solo al compilar): el build no tiene el proxy de Cloudflare y lee directo de Render.

import type { Lang } from "../i18n/ui";
import { API_URL as BROWSER_API_URL } from "./api";

const API_URL = import.meta.env.CATALOG_API_URL || BROWSER_API_URL;

export interface Tour {
	id: number;
	title: string;
	destination: string;
	duration_days: number;
	duration_label: string;
	description: string;
	price_usd: string;
	/** Muestra «Pagar ahora» (precio fijo, ver PagoDirecto). */
	pago_en_linea: boolean;
	/** Foto propia del tour (URL absoluta) o null si usa la de su destino. */
	foto: string | null;
	foto_alt: string;
	categorias: string[];
	subtitulo: string;
	horario: string;
	precio_anterior: string | null;
	notas_precio: string;
	itinerario: { dia: number; titulo: string; descripcion: string }[];
	incluye: string[];
	no_incluye: string[];
	informacion_adicional: string;
	galeria: { foto: string; foto_alt: string }[];
}

export interface Categoria {
	id: number;
	slug: string;
	nombre: string;
	nombre_en: string;
	icono_svg: string;
}

export interface Credit {
	tema: string;
	autor: string;
	licencia: string;
	url: string;
}

export interface Destino {
	id: number;
	name: string;
	name_en: string;
	frase: string;
	frase_en: string;
	foto: string | null;
	foto_alt: string;
	foto_alt_en: string;
	credito: Credit | null;
}

// Clean Code (DRY): tours, destinos y categorías se piden y fallan igual; solo cambia la ruta.
async function fetchList<T>(path: string): Promise<T[]> {
	try {
		const response = await fetch(`${API_URL}${path}`);
		if (!response.ok) throw new Error(`HTTP ${response.status}`);
		return await response.json();
	} catch (error) {
		console.warn(`[catálogo] No se pudo leer ${path} de ${API_URL}: ${error}`);
		return [];
	}
}

export function fetchTours(): Promise<Tour[]> {
	return fetchList<Tour>("/api/tours/");
}

// En el build se leen una sola vez; en astro dev, en cada visita.
let destinos: Promise<Destino[]> | undefined;

export function fetchDestinos(): Promise<Destino[]> {
	if (import.meta.env.DEV || !destinos) destinos = fetchList<Destino>("/api/destinos/");
	return destinos;
}

export function fetchCategorias(): Promise<Categoria[]> {
	return fetchList<Categoria>("/api/categorias/");
}

export function categoriaLabel(categoria: Categoria, lang: Lang): string {
	return (lang === "en" && categoria.nombre_en) || categoria.nombre;
}

export function destinoText(destino: Destino, lang: Lang) {
	const en = lang === "en";
	return {
		label: (en && destino.name_en) || destino.name,
		tagline: (en && destino.frase_en) || destino.frase,
		alt: (en && destino.foto_alt_en) || destino.foto_alt,
	};
}

export { formatPrice } from "./formato";
