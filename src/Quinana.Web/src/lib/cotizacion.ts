// SOLID (S): validación y formato de la solicitud, sin React; QuoteForm solo se ocupa de la pantalla.
import { z } from "zod";

import type { ui } from "../i18n/ui";
import { codigoDe } from "./paises";

export type Texts = (typeof ui)["es"]["quote"] | (typeof ui)["en"]["quote"];

// Mismo tope que MAX_PASAJEROS en crm/api.py.
export const MAX_TRAVELERS = 30;

export function telefonoCompleto(numero: string, pais: string): string {
	const limpio = numero.trim();
	if (!limpio) return "";
	if (limpio.startsWith("+")) return limpio;
	return `+${codigoDe(pais)} ${limpio.replace(/^0+/, "")}`;
}

// AAAA-MM-DD en hora local, a `days` días de hoy.
export function isoDate(days: number): string {
	const date = new Date();
	date.setDate(date.getDate() + days);
	const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
	return local.toISOString().slice(0, 10);
}

export function buildSchema(errors: Texts["errors"]) {
	return z.object({
		name: z.string().trim().min(2, errors.name),
		email: z.email(errors.email),
		phone: z
			.string()
			.trim()
			.refine((value) => !value || (value.match(/\d/g)?.length ?? 0) >= 6, errors.phone),
		tour: z.string().min(1, errors.tour),
		travelers: z
			.number({ error: errors.travelers })
			.int(errors.travelers)
			.min(1, errors.travelers)
			.max(MAX_TRAVELERS, errors.travelers),
		date: z.string().refine((value) => value >= isoDate(1), errors.date),
		message: z.string().max(2000, errors.message),
		website: z.string(), // campo trampa para bots (invisible)
	});
}

export type FormValues = z.infer<ReturnType<typeof buildSchema>>;

// Clean Code: un solo lugar para el formulario vacío (antes se repetía al iniciar y al reiniciar).
export const VALORES_INICIALES: FormValues = {
	name: "", email: "", phone: "", tour: "", travelers: 2, date: "", message: "", website: "",
};

// Nombres de la API de Django → nombres del formulario.
export const API_FIELDS: Record<string, keyof FormValues> = {
	nombre: "name",
	email: "email",
	telefono: "phone",
	tour: "tour",
	pasajeros: "travelers",
	fecha: "date",
	mensaje: "message",
};

export function solicitudParaApi(values: FormValues, pais: string, origen: string, regaloId: number | null) {
	return {
		nombre: values.name,
		email: values.email,
		telefono: telefonoCompleto(values.phone, pais),
		tour: Number(values.tour),
		pasajeros: values.travelers,
		fecha: values.date,
		mensaje: values.message,
		website: values.website,
		origen,
		regalo: regaloId,
	};
}
