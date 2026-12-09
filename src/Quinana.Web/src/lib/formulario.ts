// Ayudas compartidas por los formularios del sitio (cotización y pago en línea).

import { codigoDe } from "../components/SelectorPais";

/** Número con su prefijo internacional: «+593 99 123 4567». Si ya empieza con «+», tal cual. */
export function telefonoCompleto(numero: string, pais: string): string {
	const limpio = numero.trim();
	if (!limpio) return "";
	if (limpio.startsWith("+")) return limpio;
	// Sin el 0 inicial de los números nacionales (099… en Ecuador → +593 99…).
	return `+${codigoDe(pais)} ${limpio.replace(/^0+/, "")}`;
}

/** Fecha en formato AAAA-MM-DD (hora local), a `days` días de hoy. */
export function isoDate(days: number): string {
	const date = new Date();
	date.setDate(date.getDate() + days);
	const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
	return local.toISOString().slice(0, 10);
}
