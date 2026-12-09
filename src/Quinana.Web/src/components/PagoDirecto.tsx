// Ventana «Pagar ahora» (isla React) de los tours con pago en línea.
// 1. Datos del viaje → Django valida y calcula el total (POST /api/pagos/resumen/).
// 2. Botón de la pasarela activa (lib/pasarelas): crea la orden y la cobra en Django.
// Esta isla no sabe qué pasarela hay detrás: solo usa PasarelaNavegador.
// Se abre con los botones [data-pagar-tour] (ver PagoDirecto.astro, que recuerda el clic si
// llega antes de que la isla esté activa).

import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import type { ui } from "../i18n/ui";
import { ApiError, post } from "../lib/api";
import { trackOrigin } from "../lib/attribution";
import { isoDate, telefonoCompleto } from "../lib/formulario";
import { cargarConfig, cargarPasarela, ordenPendiente, type ConfigPago, type EstadoPago } from "../lib/pasarelas";
import { cargarSesion, recargarSesion, type Regalo } from "../lib/sesion";
import { formatPrice } from "../lib/tours";
import SelectorPais, { paisDelNavegador } from "./SelectorPais";

type Texts = (typeof ui)["es"]["payment"] | (typeof ui)["en"]["payment"];

interface TourPago {
	id: number;
	title: string;
	price_usd: string;
}

interface Props {
	lang: "es" | "en";
	tours: TourPago[];
	text: Texts;
	/** Enlace al formulario de cotización (si el pago en línea no está disponible). */
	cotizarEn: string;
}

interface Resumen {
	subtotal: string;
	descuentos: { tipo: "bienvenida" | "beneficio"; porcentaje: number }[];
	total: string;
	moneda: string;
}

const MAX_TRAVELERS = 30;

function buildSchema(errors: Texts["errors"]) {
	return z.object({
		name: z.string().trim().min(2, errors.name),
		email: z.email(errors.email),
		phone: z
			.string()
			.trim()
			.refine((value) => !value || (value.match(/\d/g)?.length ?? 0) >= 6, errors.phone),
		travelers: z
			.number({ error: errors.travelers })
			.int(errors.travelers)
			.min(1, errors.travelers)
			.max(MAX_TRAVELERS, errors.travelers),
		date: z.string().refine((value) => value >= isoDate(1), errors.date),
		regalo: z.string(),
		website: z.string(), // campo trampa para bots (invisible)
	});
}

type FormValues = z.infer<ReturnType<typeof buildSchema>>;

// Nombre del campo en la API de Django → nombre en este formulario.
const API_FIELDS: Record<string, keyof FormValues> = {
	nombre: "name",
	email: "email",
	telefono: "phone",
	pasajeros: "travelers",
	fecha: "date",
	regalo: "regalo",
};

const inputClass =
	"mt-1.5 w-full rounded-lg border border-borde bg-white px-3.5 py-2.5 text-base text-tinta " +
	"placeholder:text-musgo/70 hover:border-selva/50 focus:border-selva focus:ring-2 focus:ring-selva/20 " +
	"focus:outline-none aria-[invalid=true]:border-red-600";

export default function PagoDirecto({ lang, tours, text, cotizarEn }: Props) {
	const dialogRef = useRef<HTMLDialogElement>(null);
	const botonRef = useRef<HTMLDivElement>(null);
	const payloadRef = useRef<Record<string, unknown>>({});
	const [tour, setTour] = useState<TourPago | null>(null);
	const [paso, setPaso] = useState<"datos" | "pago" | "listo">("datos");
	const [config, setConfig] = useState<ConfigPago | null>(null);
	const [resumen, setResumen] = useState<Resumen | null>(null);
	const [cargandoBoton, setCargandoBoton] = useState(false);
	const [procesando, setProcesando] = useState(false);
	const [error, setError] = useState<string | null>(null);
	const [resultado, setResultado] = useState<{ estado: EstadoPago; nombre: string; email: string } | null>(null);
	const [bienvenida, setBienvenida] = useState<number | null>(null);
	const [regalos, setRegalos] = useState<Regalo[]>([]);
	const [pais, setPais] = useState("US");
	useEffect(() => setPais(paisDelNavegador()), []);

	const {
		register,
		handleSubmit,
		setValue,
		getValues,
		setError: setFieldError,
		reset,
		formState: { errors, isSubmitting },
	} = useForm<FormValues>({
		resolver: zodResolver(buildSchema(text.errors)),
		defaultValues: { name: "", email: "", phone: "", travelers: 2, date: "", regalo: "", website: "" },
	});

	// «Pagar ahora» de una tarjeta o de la ventana del tour.
	useEffect(() => {
		function abrir(id: string | undefined) {
			const elegido = tours.find((t) => String(t.id) === id);
			if (!elegido) return;
			delete document.documentElement.dataset.pagarTour;
			setTour(elegido);
		}
		abrir(document.documentElement.dataset.pagarTour);
		function onClick(event: MouseEvent) {
			const boton = (event.target as HTMLElement).closest<HTMLElement>("[data-pagar-tour]");
			if (boton) abrir(boton.dataset.pagarTour);
		}
		document.addEventListener("click", onClick);
		return () => document.removeEventListener("click", onClick);
	}, [tours]);

	// Al abrir: la ventana, la pasarela activa y, con sesión, sus datos y beneficios.
	useEffect(() => {
		if (!tour) return;
		const dialogo = dialogRef.current;
		if (dialogo && !dialogo.open) {
			dialogo.showModal();
			document.documentElement.classList.add("con-ventana");
		}
		cargarConfig().then(setConfig);
		cargarSesion().then(({ user, bienvenida, regalos }) => {
			if (!user) return;
			if (!getValues("name")) setValue("name", user.full_name);
			if (!getValues("email")) setValue("email", user.email);
			setBienvenida(bienvenida ?? null);
			const aplicables = regalos
				.filter((r) => r.descuento && (r.tour === null || r.tour === tour.id))
				.sort((a, b) => (b.descuento ?? 0) - (a.descuento ?? 0));
			setRegalos(aplicables);
			setValue("regalo", aplicables[0] ? String(aplicables[0].id) : "");
		});
	}, [tour, getValues, setValue]);

	function alCerrar() {
		document.documentElement.classList.remove("con-ventana");
		const { name, email } = getValues();
		reset({ name, email, phone: "", travelers: 2, date: "", regalo: "", website: "" });
		setTour(null);
		setPaso("datos");
		setResumen(null);
		setResultado(null);
		setError(null);
	}

	function mensajeDeError(err: unknown): string {
		if (!(err instanceof ApiError)) return text.errors.generic;
		if (err.status === 429) return text.errors.rateLimit;
		if ("tour" in err.fields) return text.errors.tour;
		if ("regalo" in err.fields) return text.errors.regalo;
		return text.errors.generic;
	}

	async function continuar(values: FormValues) {
		if (!tour) return;
		setError(null);
		const payload = {
			nombre: values.name,
			email: values.email,
			telefono: telefonoCompleto(values.phone, pais),
			tour: tour.id,
			pasajeros: values.travelers,
			fecha: values.date,
			website: values.website,
			origen: trackOrigin(),
			regalo: values.regalo ? Number(values.regalo) : null,
			orden_previa: ordenPendiente.leer(tour.id),
		};
		try {
			setResumen(await post<Resumen>("/api/pagos/resumen/", payload));
			payloadRef.current = payload;
			setPaso("pago");
		} catch (err) {
			const campos = err instanceof ApiError ? Object.keys(err.fields).filter((f) => f in API_FIELDS && f !== "regalo") : [];
			for (const campo of campos) {
				const nombre = API_FIELDS[campo];
				setFieldError(nombre, { message: text.errors[nombre as keyof Texts["errors"]] ?? text.errors.generic });
			}
			if (!campos.length) setError(mensajeDeError(err));
		}
	}

	// Paso 2: el botón de la pasarela activa, sea cual sea.
	useEffect(() => {
		const contenedor = botonRef.current;
		if (paso !== "pago" || !contenedor || !config?.activa || !config.pasarela) return;
		let quitar: (() => void) | undefined;
		let vigente = true;
		setCargandoBoton(true);
		cargarPasarela(config.pasarela)
			.then((pasarela) =>
				pasarela.montar(contenedor, {
					config: config.config ?? {},
					moneda: config.moneda ?? "USD",
					textos: { simulated: text.simulated },
					crearOrden: async () => {
						setError(null);
						const tourId = Number(payloadRef.current.tour);
						const payload = { ...payloadRef.current, orden_previa: ordenPendiente.leer(tourId) };
						const { orden } = await post<{ orden: string }>("/api/pagos/ordenes/", payload);
						ordenPendiente.guardar(tourId, orden);
						return orden;
					},
					alAprobar: async (ordenId) => {
						setProcesando(true);
						try {
							const { estado } = await post<{ estado: EstadoPago }>(`/api/pagos/ordenes/${encodeURIComponent(ordenId)}/captura/`, {});
							if (estado === "FALLIDA") {
								setError(text.errors.declined);
							} else {
								const p = payloadRef.current;
								ordenPendiente.guardar(Number(p.tour), null);
								setResultado({ estado, nombre: String(p.nombre).split(" ")[0], email: String(p.email) });
								setPaso("listo");
								recargarSesion().catch(() => {}); // la bienvenida y el beneficio ya se usaron
							}
							return estado;
						} finally {
							setProcesando(false);
						}
					},
					alError: (err) => setError(mensajeDeError(err)),
				}),
			)
			.then((q) => {
				if (vigente) quitar = q;
				else q();
			})
			.catch(() => setError(text.errors.generic))
			.finally(() => vigente && setCargandoBoton(false));
		return () => {
			vigente = false;
			quitar?.();
			contenedor.replaceChildren();
		};
	}, [paso, config, text]);

	const fieldError = (name: keyof FormValues) =>
		errors[name] && (
			<p id={`pago-${name}-error`} className="mt-1 text-sm text-red-700">
				{errors[name]?.message}
			</p>
		);
	const a11y = (name: keyof FormValues) => ({
		id: `pago-${name}`,
		"aria-invalid": errors[name] ? true : undefined,
		"aria-describedby": errors[name] ? `pago-${name}-error` : undefined,
	});
	const tourLang = lang === "es" ? undefined : "es";

	return (
		<dialog
			ref={dialogRef}
			onClose={alCerrar}
			onClick={(e) => e.target === dialogRef.current && dialogRef.current?.close()}
			aria-labelledby="pago-titulo"
			className="m-auto w-[min(100%-1rem,34rem)] overflow-hidden rounded-[2rem] bg-white p-0 text-tinta shadow-2xl backdrop:bg-black/65 backdrop:backdrop-blur-sm"
		>
			<div className="max-h-[min(94svh,860px)] overflow-y-auto overscroll-contain p-6 sm:p-8">
				<div className="flex items-start justify-between gap-4">
					<div>
						<h2 id="pago-titulo" className="font-display text-2xl font-extrabold text-selva">{text.title}</h2>
						{tour && (
							<p className="mt-1 text-sm text-musgo">
								<span className="font-semibold text-tinta" lang={tourLang}>{tour.title}</span>
								{" · "}
								{formatPrice(tour.price_usd)} {text.perPerson}
							</p>
						)}
					</div>
					<button
						type="button"
						onClick={() => dialogRef.current?.close()}
						className="grid size-10 shrink-0 place-items-center rounded-full bg-crema text-selva transition hover:rotate-90"
						aria-label={text.close}
					>
						<svg className="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
							<path d="M6 6l12 12M18 6L6 18" />
						</svg>
					</button>
				</div>

				{config && !config.activa ? (
					<div className="mt-6 rounded-2xl bg-crema p-5" role="status">
						<p className="leading-relaxed text-musgo">{text.unavailable}</p>
						<a
							href={tour ? `${cotizarEn}?tour=${tour.id}#cotizar` : `${cotizarEn}#cotizar`}
							data-cotizar-tour={tour?.id}
							onClick={() => dialogRef.current?.close()}
							className="mt-4 inline-block rounded-full bg-selva px-5 py-2.5 text-sm font-semibold text-white hover:bg-selva-claro"
						>
							{text.askInstead}
						</a>
					</div>
				) : paso === "listo" && resultado ? (
					<div className="mt-6" role="status">
						<h3 className="font-display text-xl font-extrabold text-selva">
							{resultado.estado === "APROBADA" ? text.successTitle.replace("{name}", resultado.nombre) : text.pendingTitle}
						</h3>
						<p className="mt-2 leading-relaxed text-musgo">
							{(resultado.estado === "APROBADA" ? text.successText : text.pendingText).replace("{email}", resultado.email)}
						</p>
						<button
							type="button"
							onClick={() => dialogRef.current?.close()}
							className="mt-6 rounded-full border border-selva px-5 py-2.5 text-sm font-semibold text-selva transition-colors hover:bg-selva hover:text-white"
						>
							{text.close}
						</button>
					</div>
				) : paso === "pago" && resumen ? (
					<div className="mt-6">
						<dl className="space-y-1.5 rounded-2xl bg-crema p-5 text-sm">
							<div className="flex justify-between">
								<dt className="text-musgo">{text.subtotal}</dt>
								<dd>{formatPrice(resumen.subtotal)}</dd>
							</div>
							{resumen.descuentos.map((d) => (
								<div key={d.tipo} className="flex justify-between text-terracota-oscuro">
									<dt>{(d.tipo === "bienvenida" ? text.discountWelcome : text.discountGift).replace("{n}", String(d.porcentaje))}</dt>
									<dd>−{d.porcentaje}%</dd>
								</div>
							))}
							<div className="flex justify-between border-t border-borde pt-2 text-base font-bold text-selva">
								<dt>{text.total}</dt>
								<dd>
									{formatPrice(resumen.total)} {resumen.moneda}
								</dd>
							</div>
						</dl>
						{error && (
							<p role="alert" className="mt-4 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">
								{error}
							</p>
						)}
						{(cargandoBoton || procesando) && (
							<p className="mt-4 text-center text-sm text-musgo" role="status">
								{procesando ? text.processing : text.loading}
							</p>
						)}
						<div ref={botonRef} className="mt-5" hidden={procesando} />
						<p className="mt-3 text-center text-xs text-musgo">{text.secure}</p>
						<button type="button" onClick={() => setPaso("datos")} className="mt-4 w-full text-sm font-semibold text-terracota hover:underline">
							{text.edit}
						</button>
					</div>
				) : (
					<form onSubmit={handleSubmit(continuar)} noValidate className="mt-6">
						<p className="text-sm leading-relaxed text-musgo">{text.intro}</p>
						<div className="mt-5 grid gap-4 sm:grid-cols-2">
							<div className="sm:col-span-2">
								<label htmlFor="pago-name" className="text-sm font-semibold">{text.name}</label>
								<input {...register("name")} {...a11y("name")} type="text" autoComplete="name" className={inputClass} />
								{fieldError("name")}
							</div>
							<div className="sm:col-span-2">
								<label htmlFor="pago-email" className="text-sm font-semibold">{text.email}</label>
								<input {...register("email")} {...a11y("email")} type="email" autoComplete="email" className={inputClass} />
								{fieldError("email")}
							</div>
							<div className="sm:col-span-2">
								<label htmlFor="pago-phone" className="text-sm font-semibold">{text.phone}</label>
								<div className="mt-1.5 flex rounded-lg border border-borde bg-white hover:border-selva/50 focus-within:border-selva focus-within:ring-2 focus-within:ring-selva/20 has-[input[aria-invalid=true]]:border-red-600">
									<SelectorPais
										lang={lang}
										valor={pais}
										onCambio={setPais}
										textos={{ country: text.country, searchCountry: text.searchCountry, noCountry: text.noCountry }}
									/>
									<input
										{...register("phone")}
										{...a11y("phone")}
										type="tel"
										autoComplete="tel-national"
										inputMode="tel"
										placeholder="99 123 4567"
										className="min-w-0 flex-1 rounded-r-lg bg-transparent px-3.5 py-2.5 text-base text-tinta placeholder:text-musgo/70 focus:outline-none"
									/>
								</div>
								{fieldError("phone") ?? <p className="mt-1 text-xs text-musgo">{text.phoneHint}</p>}
							</div>
							<div>
								<label htmlFor="pago-travelers" className="text-sm font-semibold">{text.travelers}</label>
								<input
									{...register("travelers", { valueAsNumber: true })}
									{...a11y("travelers")}
									type="number"
									min={1}
									max={MAX_TRAVELERS}
									inputMode="numeric"
									className={inputClass}
								/>
								{fieldError("travelers")}
							</div>
							<div>
								<label htmlFor="pago-date" className="text-sm font-semibold">{text.date}</label>
								<input {...register("date")} {...a11y("date")} type="date" min={isoDate(1)} className={inputClass} />
								{fieldError("date")}
							</div>
							{regalos.length > 0 && (
								<div className="sm:col-span-2">
									<label htmlFor="pago-regalo" className="text-sm font-semibold">{text.gift}</label>
									<select {...register("regalo")} {...a11y("regalo")} className={`${inputClass} cursor-pointer`}>
										<option value="">{text.noGift}</option>
										{regalos.map((r) => (
											<option key={r.id} value={String(r.id)}>
												{r.titulo} (−{r.descuento}%)
											</option>
										))}
									</select>
									{fieldError("regalo")}
								</div>
							)}
							<div className="hidden" aria-hidden="true">
								<label htmlFor="pago-website">Website</label>
								<input {...register("website")} id="pago-website" type="text" tabIndex={-1} autoComplete="off" />
							</div>
						</div>

						{bienvenida && (
							<p className="mt-5 rounded-xl bg-selva px-4 py-3 text-sm font-semibold text-white" role="status">
								{text.welcome.replace("{n}", String(bienvenida))}
							</p>
						)}
						{error && (
							<p role="alert" className="mt-4 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">
								{error}
							</p>
						)}
						<button
							type="submit"
							disabled={isSubmitting}
							aria-busy={isSubmitting}
							className="mt-6 inline-flex w-full items-center justify-center gap-2.5 rounded-full bg-terracota px-6 py-3.5 font-semibold text-white transition-colors hover:bg-terracota-oscuro disabled:cursor-progress disabled:opacity-85"
						>
							{isSubmitting ? text.checking : text.continue}
						</button>
					</form>
				)}
			</div>
		</dialog>
	);
}
