/*
 * csrf.js - automatically adds the X-CSRF-Token header to every same-origin
 * state-changing fetch() (POST, PUT, PATCH, DELETE). Existing page code does
 * not need to change. Load it in <head> before any other script.
 */
(function () {
    "use strict";

    if (window.__csrfFetchPatched) return;
    window.__csrfFetchPatched = true;

    const nativeFetch = window.fetch.bind(window);
    const SAFE = ["GET", "HEAD", "OPTIONS"];
    let tokenPromise = null;

    function loadToken(force) {
        if (force) tokenPromise = null;
        if (!tokenPromise) {
            tokenPromise = nativeFetch("/api/csrf-token", {
                method: "GET",
                credentials: "same-origin",
                cache: "no-store"
            })
                .then(r => {
                    if (!r.ok) throw new Error("Could not obtain security token.");
                    return r.json();
                })
                .then(d => {
                    if (!d.csrf_token) throw new Error("Security token missing.");
                    return d.csrf_token;
                })
                .catch(err => {
                    tokenPromise = null;
                    throw err;
                });
        }
        return tokenPromise;
    }

    function isSameOrigin(input) {
        try {
            const url = typeof input === "string" || input instanceof URL
                ? new URL(input, location.href)
                : new URL(input.url, location.href);
            return url.origin === location.origin;
        } catch (e) {
            return false;
        }
    }

    function methodOf(input, init) {
        return String(
            (init && init.method) ||
            (input instanceof Request ? input.method : "GET")
        ).toUpperCase();
    }

    async function send(input, init, forceFresh) {
        const token = await loadToken(forceFresh);
        const headers = new Headers(
            (init && init.headers) ||
            (input instanceof Request ? input.headers : undefined)
        );
        headers.set("X-CSRF-Token", token);

        const nextInit = Object.assign({}, init, { headers });
        if (!nextInit.credentials) nextInit.credentials = "same-origin";
        return nativeFetch(input, nextInit);
    }

    window.fetch = async function (input, init) {
        const method = methodOf(input, init);

        if (SAFE.includes(method) || !isSameOrigin(input)) {
            return nativeFetch(input, init);
        }

        // Never block on the token endpoint itself.
        const target = typeof input === "string" ? input : (input.url || String(input));
        if (target.indexOf("/api/csrf-token") !== -1) {
            return nativeFetch(input, init);
        }

        let response = await send(input, init, false);

        // The session token can rotate (e.g. after login). Refresh once and retry.
        if (response.status === 403 && !(input instanceof Request)) {
            const detail = await response.clone().json().catch(() => ({}));
            if (detail && /csrf/i.test(String(detail.detail || ""))) {
                response = await send(input, init, true);
            }
        }
        return response;
    };
})();