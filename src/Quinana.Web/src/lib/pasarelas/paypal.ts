// Adapter de PayPal en el navegador: carga su SDK (solo con el Client ID, nunca el Secret) y
// conecta sus botones con Django, que crea y cobra la orden (ver integrations/pagos/paypal/).

import type { PasarelaNavegador } from ".";

interface BotonesPayPal {
	render(contenedor: HTMLElement): Promise<void>;
	close(): Promise<void>;
}
interface SdkPayPal {
	Buttons(opciones: Record<string, unknown>): BotonesPayPal;
}

let sdk: Promise<SdkPayPal> | null = null;

function cargarSdk(clientId: string, moneda: string): Promise<SdkPayPal> {
	sdk ??= new Promise<SdkPayPal>((resolve, reject) => {
		const script = document.createElement("script");
		const params = new URLSearchParams({ "client-id": clientId, currency: moneda, intent: "capture", components: "buttons", "enable-funding": "card" });
		script.src = `https://www.paypal.com/sdk/js?${params}`;
		script.async = true;
		script.onload = () => resolve((window as unknown as { paypal: SdkPayPal }).paypal);
		script.onerror = () => {
			sdk = null;
			script.remove();
			reject(new Error("No se pudo cargar el SDK de PayPal."));
		};
		document.head.append(script);
	});
	return sdk;
}

const paypal: PasarelaNavegador = {
	async montar(contenedor, { config, moneda, crearOrden, alAprobar, alError }) {
		const sdkPayPal = await cargarSdk(String(config.client_id), moneda);
		const botones = sdkPayPal.Buttons({
			style: { layout: "vertical", color: "gold", shape: "pill", label: "pay" },
			createOrder: () => crearOrden(),
			onApprove: async (data: { orderID: string }, actions: { restart: () => Promise<void> }) => {
				// Tarjeta rechazada: PayPal vuelve a mostrar los medios de pago para intentar con otro.
				if ((await alAprobar(data.orderID)) === "FALLIDA") return actions.restart();
			},
			onError: alError,
		});
		await botones.render(contenedor);
		return () => void botones.close().catch(() => {});
	},
};

export default paypal;
