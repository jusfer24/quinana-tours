// SOLID (S): cada hook atiende una sola fuente externa (clics del catálogo, beneficio elegido, sesión) y QuoteForm los combina.
import { useEffect, useState } from "react";
import type { UseFormGetValues, UseFormSetValue } from "react-hook-form";

import type { FormValues } from "./cotizacion";
import { alElegirRegalo, cargarSesion, regaloPendiente, type RegaloElegido } from "./sesion";

// client:visible: el clic suele llegar antes de hidratar, así que el tour se guarda en <html data-tour-elegido>.
export function useTourElegido(setValue: UseFormSetValue<FormValues>) {
	useEffect(() => {
		const pendiente = document.documentElement.dataset.tourElegido ?? new URLSearchParams(location.search).get("tour");
		if (pendiente) setValue("tour", pendiente, { shouldValidate: true });
		function onClick(event: MouseEvent) {
			const link = (event.target as HTMLElement).closest<HTMLElement>("[data-cotizar-tour]");
			if (link) setValue("tour", link.dataset.cotizarTour ?? "", { shouldValidate: true });
		}
		document.addEventListener("click", onClick);
		return () => document.removeEventListener("click", onClick);
	}, [setValue]);
}

export function useRegaloElegido(): RegaloElegido | null {
	const [regalo, setRegalo] = useState<RegaloElegido | null>(null);
	useEffect(() => {
		setRegalo(regaloPendiente());
		return alElegirRegalo(setRegalo);
	}, []);
	return regalo;
}

// Rellena nombre y correo con la cuenta; el descuento de bienvenida se aplica en el servidor, aquí solo se muestra.
export function useCuenta(getValues: UseFormGetValues<FormValues>, setValue: UseFormSetValue<FormValues>) {
	const [cuenta, setCuenta] = useState<string | null>(null);
	const [bienvenida, setBienvenida] = useState<number | null>(null);
	useEffect(() => {
		cargarSesion().then(({ user, bienvenida }) => {
			if (!user) return;
			setCuenta(user.email);
			setBienvenida(bienvenida ?? null);
			if (!getValues("name")) setValue("name", user.full_name);
			if (!getValues("email")) setValue("email", user.email);
		});
	}, [getValues, setValue]);
	return { cuenta, bienvenida, setBienvenida };
}
