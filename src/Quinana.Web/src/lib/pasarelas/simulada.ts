// Adapter simulado (PAGOS_PASARELA=simulada, solo en desarrollo): un botón que recorre el mismo
// flujo que PayPal (crear orden → aprobar → cobrar en Django) sin salir del sitio.

import type { PasarelaNavegador } from ".";

const simulada: PasarelaNavegador = {
	async montar(contenedor, { textos, crearOrden, alAprobar, alError }) {
		const boton = document.createElement("button");
		boton.type = "button";
		boton.textContent = textos.simulated;
		boton.className = "w-full rounded-full bg-selva px-6 py-3.5 font-semibold text-white hover:bg-selva-claro disabled:opacity-60";
		boton.addEventListener("click", async () => {
			boton.disabled = true;
			try {
				await alAprobar(await crearOrden());
			} catch (error) {
				alError(error);
			} finally {
				boton.disabled = false;
			}
		});
		contenedor.append(boton);
		return () => boton.remove();
	},
};

export default simulada;
