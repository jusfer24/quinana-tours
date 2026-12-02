import { proxyToDjango } from "../../cloudflare/django-proxy.js";

export const onRequest = proxyToDjango;
