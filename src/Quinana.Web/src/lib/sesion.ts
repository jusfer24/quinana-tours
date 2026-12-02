// Solo en el navegador (el sitio es estático); avisa los cambios con el evento «quinana:sesion».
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
	bienvenida?: number | null;
	perfil?: { intereses: string[]; destino_preferido: string | null } | null;
}

const EVENTO = "quinana:sesion";

export interface RegaloElegido {
	id: number;
	titulo: string;
}
export const EVENTO_REGALO = "quinana:regalo";

// SOLID (D): la página de cotizar y QuoteForm no se conocen; se comunican solo por este evento.
// El elegido se guarda en <html> porque QuoteForm puede hidratarse después del clic.
export function elegirRegalo(regalo: RegaloElegido | null) {
	if (regalo) document.documentElement.dataset.regaloElegido = JSON.stringify(regalo);
	else delete document.documentElement.dataset.regaloElegido;
	document.dispatchEvent(new CustomEvent(EVENTO_REGALO, { detail: regalo }));
}

export function regaloPendiente(): RegaloElegido | null {
	const guardado = document.documentElement.dataset.regaloElegido;
	return guardado ? (JSON.parse(guardado) as RegaloElegido) : null;
}

export function alElegirRegalo(funcion: (regalo: RegaloElegido | null) => void): () => void {
	const escuchar = (event: Event) => funcion((event as CustomEvent<RegaloElegido | null>).detail);
	document.addEventListener(EVENTO_REGALO, escuchar);
	return () => document.removeEventListener(EVENTO_REGALO, escuchar);
}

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

export function recargarSesion(): Promise<Sesion> {
	cargando = null;
	return cargarSesion();
}

export function alCambiarSesion(funcion: (sesion: Sesion) => void) {
	document.addEventListener(EVENTO, (e) => funcion((e as CustomEvent<Sesion>).detail));
	if (cargando) funcion(actual);
}

export async function alternarFavorito(tourId: number): Promise<boolean> {
	if (!actual.user) return false;
	const esFavorito = actual.favoritos.includes(tourId);
	const datos = esFavorito
		? await del<Pick<Sesion, "favoritos" | "recomendados">>(`/api/auth/favoritos/${tourId}/`)
		: await post<Pick<Sesion, "favoritos" | "recomendados">>("/api/auth/favoritos/", { tour: tourId });
	avisar({ ...actual, ...datos });
	return true;
}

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

export function primerNombre(user: NonNullable<Sesion["user"]>) {
	return (user.full_name.trim().split(/\s+/)[0] || user.email.split("@")[0]) ?? "";
}
