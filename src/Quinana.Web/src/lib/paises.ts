// SOLID (S): datos de países separados del componente visual; los usan SelectorPais y la validación del teléfono.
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

export function paisDelNavegador(): string {
	for (const idioma of navigator.languages ?? [navigator.language]) {
		const region = idioma.split("-")[1]?.toUpperCase();
		if (region && PAISES.some((p) => p.iso === region)) return region;
	}
	return "US";
}
