import { API_URL, ApiError, post } from "./api";

type Field = HTMLInputElement;

const NOT_AVAILABLE = "Esta función aún no está disponible. Inténtalo más tarde.";

function messageFor(input: Field): string {
	const v = input.validity;
	if (v.valueMissing) return input.dataset.requiredMsg ?? "Este campo es obligatorio.";
	if (v.typeMismatch) return "Ingresa un correo electrónico válido.";
	if (v.tooShort) return `Debe tener al menos ${input.minLength} caracteres.`;
	if (input.dataset.match) {
		const other = document.getElementById(input.dataset.match) as Field | null;
		if (other && input.value !== other.value) return "Las contraseñas no coinciden.";
	}
	return "";
}

function validate(input: Field): boolean {
	const message = messageFor(input);
	const error = document.getElementById(`${input.id}-error`);
	if (error) error.textContent = message;
	input.setAttribute("aria-invalid", String(Boolean(message)));
	return !message;
}

function fieldsIn(root: ParentNode): Field[] {
	return [...root.querySelectorAll<Field>("input[required], input[data-match]")];
}

function validateAll(fields: Field[]): boolean {
	const results = fields.map(validate);
	const firstInvalid = fields[results.indexOf(false)];
	firstInvalid?.focus();
	return !firstInvalid;
}

function watchFields(fields: Field[]): void {
	for (const input of fields) {
		if (input.type === "checkbox") {
			input.addEventListener("change", () => validate(input));
			continue;
		}
		// Al salir del campo solo se valida si ya se escribió algo.
		let touched = false;
		input.addEventListener("input", () => {
			touched = true;
			if (input.getAttribute("aria-invalid") === "true") validate(input);
		});
		input.addEventListener("blur", () => {
			if (touched) validate(input);
		});
	}
}

const STAFF_AFTER_LOGIN_URL = `${API_URL}/crm/`;
const TRAVELER_AFTER_LOGIN_URL = "/";

type Handler = {
	send: (data: FormData) => Promise<unknown>;
	done: (form: HTMLFormElement, data: FormData) => void;
	redirects?: boolean;
};
const HANDLERS: Record<string, Handler> = {
	"login-form": {
		send: (data) =>
			post("/api/auth/login/", {
				email: data.get("email"),
				password: data.get("password"),
				remember: data.has("remember"),
			}),
		done: (form) => {
			const status = form.querySelector<HTMLElement>(".auth-status");
			if (status) status.textContent = "¡Listo! Redirigiendo…";
			location.assign(TRAVELER_AFTER_LOGIN_URL);
		},
		redirects: true,
	},
	"staff-form": {
		send: (data) =>
			post("/api/auth/staff-login/", {
				username: data.get("username"),
				password: data.get("password"),
			}),
		done: (form) => {
			const status = form.querySelector<HTMLElement>(".auth-status");
			if (status) status.textContent = "¡Listo! Abriendo el panel…";
			location.assign(STAFF_AFTER_LOGIN_URL);
		},
		redirects: true,
	},
	"register-form": {
		send: (data) =>
			post("/api/auth/register/", {
				full_name: data.get("full_name"),
				email: data.get("email"),
				password: data.get("password"),
				preferencias: preferencesFrom(data),
			}),
		done: (form, data) => showLoginAfterRegister(form, String(data.get("email"))),
	},
};

// undefined si está vacío: JSON.stringify descarta la clave.
function preferencesFrom(data: FormData): Record<string, unknown> | undefined {
	const preferences: Record<string, unknown> = {};
	const intereses = data.getAll("intereses").map(String).filter(Boolean);
	if (intereses.length > 0) preferences.intereses = intereses;
	for (const name of ["destino_preferido", "frecuencia_viaje", "canal_preferido"]) {
		const value = String(data.get(name) ?? "").trim();
		if (value) preferences[name] = value;
	}
	return Object.keys(preferences).length > 0 ? preferences : undefined;
}

function showLoginAfterRegister(registerForm: HTMLFormElement, email: string): void {
	registerForm.reset();
	document.getElementById("tab-login")?.click();

	const loginForm = document.getElementById("login-form");
	const emailInput = loginForm?.querySelector<Field>('[name="email"]');
	const status = loginForm?.querySelector<HTMLElement>(".auth-status");
	if (emailInput) emailInput.value = email;
	if (status) status.textContent = "¡Cuenta creada! Ingresa tu contraseña para iniciar sesión.";
	loginForm?.querySelector<Field>('[name="password"]')?.focus();
}

function showFieldErrors(form: HTMLFormElement, fields: Record<string, string[]>): boolean {
	let shown = false;
	for (const [name, messages] of Object.entries(fields)) {
		// Un error anidado llega como objeto, no como lista: no tiene dónde mostrarse.
		if (!Array.isArray(messages)) continue;
		const input = form.querySelector<Field>(`[name="${name}"]`);
		const error = input && document.getElementById(`${input.id}-error`);
		if (!input || !error) continue;
		error.textContent = messages.join(" ");
		input.setAttribute("aria-invalid", "true");
		shown = true;
	}
	form.querySelector<Field>('[aria-invalid="true"]')?.focus();
	return shown;
}

function setBusy(button: HTMLButtonElement | null, busy: boolean): void {
	if (!button) return;
	button.disabled = busy;
	button.setAttribute("aria-busy", String(busy));
	const busyLabel = button.dataset.busyLabel;
	if (!busyLabel) return;
	if (busy) {
		button.dataset.label = button.textContent ?? "";
		button.textContent = busyLabel;
	} else if (button.dataset.label) {
		button.textContent = button.dataset.label;
	}
}

function initForm(form: HTMLFormElement): void {
	const fields = fieldsIn(form);
	const status = form.querySelector<HTMLElement>(".auth-status");
	const submitButton = form.querySelector<HTMLButtonElement>('[type="submit"]');
	const handler = HANDLERS[form.id];
	watchFields(fields);

	// Al volver con «Atrás» el navegador restaura la página como quedó: se reinicia el formulario.
	window.addEventListener("pageshow", (event) => {
		if (!event.persisted) return;
		setBusy(submitButton, false);
		if (status) status.textContent = "";
		for (const input of form.querySelectorAll<Field>('input[type="password"]')) input.value = "";
	});

	form.addEventListener("submit", async (event) => {
		event.preventDefault();
		if (!validateAll(fields)) return;
		if (!handler) {
			if (status) status.textContent = NOT_AVAILABLE;
			return;
		}

		if (status) status.textContent = "";
		setBusy(submitButton, true);
		const data = new FormData(form);
		let leaving = false;
		try {
			await handler.send(data);
			leaving = Boolean(handler.redirects);
			handler.done(form, data);
		} catch (error) {
			if (error instanceof ApiError) {
				const shown = showFieldErrors(form, error.fields);
				if (status && !shown) status.textContent = error.message;
			} else if (status) {
				status.textContent = "Algo salió mal. Inténtalo de nuevo.";
			}
		} finally {
			if (!leaving) setBusy(submitButton, false);
		}
	});
}

function initPasswordToggles(): void {
	for (const toggle of document.querySelectorAll<HTMLButtonElement>(".auth-toggle-password")) {
		const input = document.getElementById(toggle.getAttribute("aria-controls")!) as Field;
		toggle.addEventListener("click", () => {
			const visible = input.type === "text";
			input.type = visible ? "password" : "text";
			toggle.textContent = visible ? "Mostrar" : "Ocultar";
			toggle.setAttribute("aria-pressed", String(!visible));
			toggle.setAttribute("aria-label", visible ? "Mostrar contraseña" : "Ocultar contraseña");
		});
	}
}

function initTermsDialog(): void {
	const dialog = document.querySelector<HTMLDialogElement>("#terms-dialog");
	const checkbox = document.querySelector<Field>("#register-terms");
	if (!dialog) return;

	for (const opener of document.querySelectorAll("[data-open-terms]")) {
		opener.addEventListener("click", () => dialog.showModal());
	}
	dialog.querySelector("[data-terms-accept]")?.addEventListener("click", () => {
		if (checkbox) {
			checkbox.checked = true;
			validate(checkbox);
		}
		dialog.close();
	});
	for (const closer of dialog.querySelectorAll("[data-terms-close]")) {
		closer.addEventListener("click", () => dialog.close());
	}
	dialog.addEventListener("click", (event) => {
		if (event.target === dialog) dialog.close();
	});
}

export function initAuthForms(): void {
	for (const id of ["login-form", "staff-form", "register-form", "recover-form"]) {
		const form = document.getElementById(id);
		if (form instanceof HTMLFormElement) initForm(form);
	}
	initPasswordToggles();
	initTermsDialog();
}
