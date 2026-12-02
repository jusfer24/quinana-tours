// Clean Code (DRY): estos helpers estaban copiados en TourDetalle, BotonesFlotantes y CotizarPagina.

export function crear<K extends keyof HTMLElementTagNameMap>(tag: K, clase = "", texto = ""): HTMLElementTagNameMap[K] {
	const el = document.createElement(tag);
	if (clase) el.className = clase;
	if (texto) el.textContent = texto;
	return el;
}

// Los textos traducidos llegan del servidor dentro de un <template> con [data-clave].
export function textosDePlantilla(plantilla: HTMLTemplateElement | null | undefined): Record<string, string> {
	const nodos = plantilla?.content.querySelectorAll<HTMLElement>("[data-clave]") ?? [];
	return Object.fromEntries([...nodos].map((e) => [e.dataset.clave!, e.textContent ?? ""]));
}
