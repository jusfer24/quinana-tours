// Selector del código de país para el WhatsApp del formulario de cotización: botón con la
// bandera y el código (+593) que abre una lista con buscador. Los nombres de los países salen
// del navegador (Intl.DisplayNames) en el idioma de la página.
// Banderas: SVG de country-flag-icons (MIT, ver src/assets/banderas/LICENCIA-country-flag-icons.txt),
// solo las de esta lista; cada una se carga al mostrarse.

import { useEffect, useId, useMemo, useRef, useState } from "react";

const banderas = import.meta.glob("../assets/banderas/*.svg", { eager: true, query: "?url", import: "default" }) as Record<string, string>;
const bandera = (iso: string) => banderas[`../assets/banderas/${iso}.svg`];

/** Países del selector (código ISO y prefijo telefónico). */
export const PAISES: { iso: string; codigo: string }[] = [
	// Norteamérica
	{ iso: "US", codigo: "1" }, { iso: "CA", codigo: "1" }, { iso: "MX", codigo: "52" },
	// Europa
	{ iso: "GB", codigo: "44" }, { iso: "IE", codigo: "353" }, { iso: "ES", codigo: "34" }, { iso: "FR", codigo: "33" },
	{ iso: "DE", codigo: "49" }, { iso: "IT", codigo: "39" }, { iso: "PT", codigo: "351" }, { iso: "NL", codigo: "31" },
	{ iso: "BE", codigo: "32" }, { iso: "LU", codigo: "352" }, { iso: "CH", codigo: "41" }, { iso: "AT", codigo: "43" },
	{ iso: "SE", codigo: "46" }, { iso: "NO", codigo: "47" }, { iso: "DK", codigo: "45" }, { iso: "FI", codigo: "358" },
	{ iso: "IS", codigo: "354" }, { iso: "PL", codigo: "48" }, { iso: "CZ", codigo: "420" }, { iso: "HU", codigo: "36" },
	{ iso: "GR", codigo: "30" }, { iso: "RO", codigo: "40" },
	// Latinoamérica y el Caribe
	{ iso: "EC", codigo: "593" }, { iso: "CO", codigo: "57" }, { iso: "PE", codigo: "51" }, { iso: "CL", codigo: "56" },
	{ iso: "AR", codigo: "54" }, { iso: "BR", codigo: "55" }, { iso: "UY", codigo: "598" }, { iso: "PY", codigo: "595" },
	{ iso: "BO", codigo: "591" }, { iso: "VE", codigo: "58" }, { iso: "CR", codigo: "506" }, { iso: "PA", codigo: "507" },
	{ iso: "GT", codigo: "502" }, { iso: "SV", codigo: "503" }, { iso: "HN", codigo: "504" }, { iso: "NI", codigo: "505" },
	{ iso: "DO", codigo: "1" }, { iso: "PR", codigo: "1" }, { iso: "CU", codigo: "53" },
	// Otros
	{ iso: "AU", codigo: "61" }, { iso: "NZ", codigo: "64" }, { iso: "JP", codigo: "81" }, { iso: "CN", codigo: "86" },
	{ iso: "KR", codigo: "82" }, { iso: "IN", codigo: "91" }, { iso: "IL", codigo: "972" }, { iso: "ZA", codigo: "27" },
	{ iso: "AE", codigo: "971" },
];

export const codigoDe = (iso: string) => PAISES.find((p) => p.iso === iso)?.codigo ?? "1";

/** País probable del visitante según el idioma de su navegador (en-US → US); si no, Estados Unidos. */
export function paisDelNavegador(): string {
	for (const idioma of navigator.languages ?? [navigator.language]) {
		const region = idioma.split("-")[1]?.toUpperCase();
		if (region && PAISES.some((p) => p.iso === region)) return region;
	}
	return "US";
}

/** Sin tildes ni mayúsculas, para buscar «espana» y encontrar «España». */
const normalizar = (texto: string) => texto.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

interface Props {
	lang: "es" | "en";
	valor: string;
	onCambio: (iso: string) => void;
	textos: { country: string; searchCountry: string; noCountry: string };
}

export default function SelectorPais({ lang, valor, onCambio, textos }: Props) {
	const [abierto, setAbierto] = useState(false);
	const [busqueda, setBusqueda] = useState("");
	const [activo, setActivo] = useState(0);
	const raiz = useRef<HTMLDivElement>(null);
	const buscador = useRef<HTMLInputElement>(null);
	const lista = useRef<HTMLUListElement>(null);
	const id = useId();

	const nombres = useMemo(() => new Intl.DisplayNames([lang], { type: "region" }), [lang]);
	const ordenados = useMemo(
		() => PAISES.map((p) => ({ ...p, nombre: nombres.of(p.iso) ?? p.iso })).sort((a, b) => a.nombre.localeCompare(b.nombre, lang)),
		[nombres, lang],
	);
	const visibles = useMemo(() => {
		const q = normalizar(busqueda.trim().replace(/^\+/, ""));
		if (!q) return ordenados;
		return ordenados.filter((p) => normalizar(p.nombre).includes(q) || p.codigo.startsWith(q) || p.iso.toLowerCase() === q);
	}, [busqueda, ordenados]);

	// Al abrir: buscador vacío, el país actual marcado y a la vista.
	useEffect(() => {
		if (!abierto) return;
		setBusqueda("");
		setActivo(Math.max(0, ordenados.findIndex((p) => p.iso === valor)));
		buscador.current?.focus();
		const cerrarFuera = (e: PointerEvent) => {
			if (!raiz.current?.contains(e.target as Node)) setAbierto(false);
		};
		document.addEventListener("pointerdown", cerrarFuera);
		return () => document.removeEventListener("pointerdown", cerrarFuera);
	}, [abierto, ordenados, valor]);

	useEffect(() => {
		lista.current?.querySelector(`[data-indice="${activo}"]`)?.scrollIntoView({ block: "nearest" });
	}, [activo, abierto]);

	function elegir(iso: string) {
		onCambio(iso);
		setAbierto(false);
		raiz.current?.querySelector<HTMLButtonElement>("button")?.focus();
	}

	function teclas(e: React.KeyboardEvent) {
		if (e.key === "ArrowDown") setActivo((i) => Math.min(i + 1, visibles.length - 1));
		else if (e.key === "ArrowUp") setActivo((i) => Math.max(i - 1, 0));
		else if (e.key === "Enter" && visibles[activo]) elegir(visibles[activo].iso);
		else if (e.key === "Escape") {
			setAbierto(false);
			raiz.current?.querySelector<HTMLButtonElement>("button")?.focus();
		} else return;
		e.preventDefault();
	}

	const actual = PAISES.find((p) => p.iso === valor) ?? PAISES[0];
	return (
		<div ref={raiz} className="relative flex">
			<button
				type="button"
				onClick={() => setAbierto((a) => !a)}
				aria-haspopup="listbox"
				aria-expanded={abierto}
				aria-label={`${textos.country}: ${nombres.of(actual.iso)} +${actual.codigo}`}
				className="flex items-center gap-1.5 rounded-l-lg border-r border-borde px-2.5 text-sm font-semibold text-tinta hover:bg-crema focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-selva"
			>
				<img src={bandera(actual.iso)} alt="" width={21} height={14} className="h-3.5 w-[1.3rem] rounded-[2px] object-cover shadow-[0_0_0_1px_rgb(0_0_0/0.08)]" />
				<span>+{actual.codigo}</span>
				<svg className={`size-3.5 text-musgo transition-transform ${abierto ? "rotate-180" : ""}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
					<path d="M6 9l6 6 6-6" />
				</svg>
			</button>

			{abierto && (
				<div className="absolute top-full left-0 z-30 mt-1.5 w-72 max-w-[calc(100vw-3rem)] overflow-hidden rounded-xl border border-borde bg-white shadow-xl" onKeyDown={teclas}>
					<div className="border-b border-borde p-2">
						<input
							ref={buscador}
							type="search"
							value={busqueda}
							onChange={(e) => {
								setBusqueda(e.target.value);
								setActivo(0);
							}}
							placeholder={textos.searchCountry}
							aria-label={textos.searchCountry}
							aria-controls={`${id}-lista`}
							aria-activedescendant={visibles[activo] ? `${id}-${visibles[activo].iso}` : undefined}
							className="w-full rounded-lg border border-borde px-3 py-2 text-sm focus:border-selva focus:ring-2 focus:ring-selva/20 focus:outline-none"
						/>
					</div>
					<ul ref={lista} id={`${id}-lista`} role="listbox" aria-label={textos.country} className="max-h-64 overflow-y-auto py-1">
						{visibles.map((p, i) => (
							<li
								key={p.iso}
								id={`${id}-${p.iso}`}
								role="option"
								aria-selected={p.iso === valor}
								data-indice={i}
								onPointerDown={(e) => e.preventDefault()}
								onClick={() => elegir(p.iso)}
								onPointerMove={() => setActivo(i)}
								className={`flex cursor-pointer items-center gap-2.5 px-3 py-2 text-sm ${i === activo ? "bg-crema" : ""} ${p.iso === valor ? "font-semibold text-selva" : "text-tinta"}`}
							>
								<img src={bandera(p.iso)} alt="" width={21} height={14} loading="lazy" className="h-3.5 w-[1.3rem] shrink-0 rounded-[2px] object-cover shadow-[0_0_0_1px_rgb(0_0_0/0.08)]" />
								<span className="flex-1 truncate">{p.nombre}</span>
								<span className="text-musgo">+{p.codigo}</span>
							</li>
						))}
						{visibles.length === 0 && <li className="px-3 py-3 text-sm text-musgo">{textos.noCountry}</li>}
					</ul>
				</div>
			)}
		</div>
	);
}
