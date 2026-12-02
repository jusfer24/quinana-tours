// Sesión del viajero en el sitio público (solo en el navegador: el sitio es estático).
//
// cargarSesion() pide /api/auth/me/ una vez y avisa con el evento «quinana:sesion» a quien lo
// escuche (encabezado, «Para ti», corazones de favoritos). Los favoritos se guardan en Django
// (/api/auth/favoritos/) y cada cambio vuelve a avisar con los favoritos y las 3 recomendaciones.
import { del, get, post } from "./api";

export interface Regalo {
	id: number;
	titulo: string;
	mensaje: string;
	descuento: number | null;
	tour: number | null;
	tour_titulo: string;
	vence: string | null;
	leido: boolean;
	fecha: string;
}

export interface Sesion {
	user: { email: string; full_name: string } | null;
	favoritos: number[];
	recomendados: number[];
	regalos: Regalo[];
	/** % de bienvenida si todavía no cotizó (se aplica solo en su primera cotización). */
	bienvenida?: number | null;
	perfil?: { intereses: string[]; destino_preferido: string | null } | null;
}

const EVENTO = "quinana:sesion";

/** Regalo aplicado a una cotización (id de la entrega al viajero) y el evento que lo avisa
 *  entre la página de cotizar y el formulario (QuoteForm). */
export interface RegaloElegido {
	id: number;
	titulo: string;
}
export const EVENTO_REGALO = "quinana:regalo";
let actual: Sesion = { user: null, favoritos: [], recomendados: [], regalos: [] };
let cargando: Promise<Sesion> | null = null;

function avisar(sesion: Sesion) {
	actual = sesion;
	document.dispatchEvent(new CustomEvent<Sesion>(EVENTO, { detail: sesion }));
}

export function sesionActual(): Sesion {
	return actual;
}

export function cargarSesion(): Promise<Sesion> {
	cargando ??= get<Sesion>("/api/auth/me/").then((datos) => {
		const sesion: Sesion = { favoritos: [], recomendados: [], regalos: [], ...(datos ?? {}), user: datos?.user ?? null };
		avisar(sesion);
		return sesion;
	});
	return cargando;
}

/** Vuelve a pedir la sesión (p. ej. tras enviar una cotización: la bienvenida ya se usó). */
export function recargarSesion(): Promise<Sesion> {
	cargando = null;
	return cargarSesion();
}

/** Escucha los cambios de sesión (y recibe el estado actual si ya cargó). */
export function alCambiarSesion(funcion: (sesion: Sesion) => void) {
	document.addEventListener(EVENTO, (e) => funcion((e as CustomEvent<Sesion>).detail));
	if (cargando) funcion(actual);
}

/** Guarda o quita un tour de favoritos. Devuelve false si no hay sesión. */
export async function alternarFavorito(tourId: number): Promise<boolean> {
	if (!actual.user) return false;
	const esFavorito = actual.favoritos.includes(tourId);
	const datos = esFavorito
		? await del<Pick<Sesion, "favoritos" | "recomendados">>(`/api/auth/favoritos/${tourId}/`)
		: await post<Pick<Sesion, "favoritos" | "recomendados">>("/api/auth/favoritos/", { tour: tourId });
	avisar({ ...actual, ...datos });
	return true;
}

/** Marca como leídos los regalos que no lo estaban (al abrir el panel de regalos). */
export async function marcarRegalosLeidos() {
	const ids = actual.regalos.filter((r) => !r.leido).map((r) => r.id);
	if (!actual.user || ids.length === 0) return;
	const datos = await post<Pick<Sesion, "regalos">>("/api/auth/regalos/leidos/", { ids });
	avisar({ ...actual, ...datos });
}

export async function cerrarSesion() {
	await post("/api/auth/logout/", {});
	location.reload();
}

/** Pinta los corazones ([data-favorito="id"]) según los favoritos actuales. */
export function pintarCorazones(raiz: ParentNode = document) {
	for (const boton of raiz.querySelectorAll<HTMLElement>("[data-favorito]")) {
		const activo = actual.favoritos.includes(Number(boton.dataset.favorito));
		boton.setAttribute("aria-pressed", String(activo));
		const etiqueta = activo ? boton.dataset.quitar : boton.dataset.guardar;
		if (etiqueta) {
			boton.setAttribute("aria-label", etiqueta);
			boton.title = etiqueta;
		}
	}
}

/** Primer nombre para el saludo («Ana» de «Ana Pérez»; si no hay nombre, lo del correo). */
export function primerNombre(user: NonNullable<Sesion["user"]>) {
	return (user.full_name.trim().split(/\s+/)[0] || user.email.split("@")[0]) ?? "";
}
