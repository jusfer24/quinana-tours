// Patrón Adapter en el navegador: PagoDirecto solo conoce PasarelaNavegador. Cada pasarela
// (paypal.ts, simulada.ts) sabe mostrar su botón y avisa cuando el comprador aprueba.
// Django decide cuál está activa (GET /api/pagos/config/) con el mismo nombre que su Adapter
// (integrations/pagos/registro.py). Se cargan bajo demanda: el SDK no pesa en la portada.

import { get } from "../api";

export type EstadoPago = "APROBADA" | "PENDIENTE" | "FALLIDA";

export interface ConfigPago {
	activa: boolean;
	pasarela?: string;
	moneda?: string;
	config?: Record<string, unknown>;
}

export interface OpcionesBoton {
	config: Record<string, unknown>;
	moneda: string;
	textos: { simulated: string };
	/** Crea la orden en Django y devuelve su id. */
	crearOrden: () => Promise<string>;
	/** Cobra la orden en Django y devuelve el resultado. */
	alAprobar: (ordenId: string) => Promise<EstadoPago>;
	alError: (error: unknown) => void;
}

export interface PasarelaNavegador {
	/** Dibuja el botón en `contenedor`. Devuelve una función que lo quita. */
	montar(contenedor: HTMLElement, opciones: OpcionesBoton): Promise<() => void>;
}

const PASARELAS: Record<string, () => Promise<PasarelaNavegador>> = {
	paypal: () => import("./paypal").then((m) => m.default),
	simulada: () => import("./simulada").then((m) => m.default),
};

let config: Promise<ConfigPago> | null = null;

export function cargarConfig(): Promise<ConfigPago> {
	config ??= get<ConfigPago>("/api/pagos/config/").then((datos) => {
		if (!datos) config = null; // sin conexión: se vuelve a intentar al abrir de nuevo
		return datos?.activa && datos.pasarela && datos.pasarela in PASARELAS ? datos : { activa: false };
	});
	return config;
}

export function cargarPasarela(nombre: string): Promise<PasarelaNavegador> {
	return PASARELAS[nombre]();
}

// Django retoma la cotización de esta orden si el viajero cerró la pasarela y vuelve a intentar.
const claveOrden = (tour: number) => `quinana:pago:${tour}`;

export const ordenPendiente = {
	leer(tour: number): string {
		try {
			return sessionStorage.getItem(claveOrden(tour)) ?? "";
		} catch {
			return "";
		}
	},
	guardar(tour: number, orden: string | null) {
		try {
			if (orden) sessionStorage.setItem(claveOrden(tour), orden);
			else sessionStorage.removeItem(claveOrden(tour));
		} catch {
			// sin sessionStorage (modo privado estricto) solo se pierde el reintento sin duplicar
		}
	},
};
