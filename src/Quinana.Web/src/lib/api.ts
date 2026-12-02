// En local usar «localhost», no 127.0.0.1, o el navegador no envía la cookie de sesión.

export const API_URL = import.meta.env.PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
	constructor(
		message: string,
		readonly fields: Record<string, string[]> = {},
		readonly status = 0,
	) {
		super(message);
	}
}

const NETWORK_ERROR = "No pudimos conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.";
const GENERIC_ERROR = "Algo salió mal. Inténtalo de nuevo en unos minutos.";

async function request(path: string, init: RequestInit = {}): Promise<Response> {
	try {
		return await fetch(`${API_URL}${path}`, { ...init, credentials: "include" });
	} catch {
		throw new ApiError(NETWORK_ERROR);
	}
}

// Se pide un token nuevo en cada envío: Django lo cambia al iniciar sesión.
async function csrfToken(): Promise<string> {
	const response = await request("/api/auth/csrf/");
	if (!response.ok) throw new ApiError(GENERIC_ERROR);
	return (await response.json()).csrfToken;
}

// Clean Code (DRY): POST y DELETE comparten token CSRF, lectura de la respuesta y manejo de errores.
async function send<T>(method: "POST" | "DELETE", path: string, body?: unknown): Promise<T> {
	const headers: Record<string, string> = { "X-CSRFToken": await csrfToken() };
	if (body !== undefined) headers["Content-Type"] = "application/json";
	const response = await request(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
	const data = response.status === 204 ? null : await response.json().catch(() => null);
	if (response.ok) return data as T;

	if (response.status === 400 && data && typeof data === "object") {
		const { detail, non_field_errors, ...fields } = data;
		const message = detail ?? non_field_errors?.[0] ?? "Revisa los datos del formulario.";
		throw new ApiError(message, fields, response.status);
	}
	throw new ApiError(GENERIC_ERROR, {}, response.status);
}

export function post<T = unknown>(path: string, body: unknown): Promise<T> {
	return send<T>("POST", path, body);
}

export async function get<T = unknown>(path: string): Promise<T | null> {
	try {
		const response = await request(path);
		return response.ok ? ((await response.json()) as T) : null;
	} catch {
		return null;
	}
}

export function del<T = unknown>(path: string): Promise<T> {
	return send<T>("DELETE", path);
}
