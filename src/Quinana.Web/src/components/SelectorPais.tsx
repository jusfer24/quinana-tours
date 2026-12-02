// Banderas de country-flag-icons (MIT, ver src/assets/banderas/LICENCIA-country-flag-icons.txt).

import { useEffect, useId, useMemo, useRef, useState } from "react";

import { PAISES } from "../lib/paises";

const banderas = import.meta.glob("../assets/banderas/*.svg", { eager: true, query: "?url", import: "default" }) as Record<string, string>;
const bandera = (iso: string) => banderas[`../assets/banderas/${iso}.svg`];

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
