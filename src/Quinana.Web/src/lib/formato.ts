// Clean Code (DRY): un solo formato de precio para el build (tours.ts) y el filtro del catálogo en el navegador.
const usd = new Intl.NumberFormat("en-US", {
	style: "currency",
	currency: "USD",
	maximumFractionDigits: 0,
});

export function formatPrice(price: string | number): string {
	return usd.format(Number(price));
}
