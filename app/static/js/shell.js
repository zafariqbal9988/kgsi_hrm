
const $ = s => document.querySelector(s);

const h = s =>
    String(s ?? "").replace(/[&<>"']/g, c => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    }[c]));

// CSRF token management
let csrfTokenCache = null;

async function getCsrfToken() {
    if (csrfTokenCache) return csrfTokenCache;

    const response = await fetch("/api/csrf-token", {
        method: "GET",
        credentials: "same-origin",
        cache: "no-store"
    });

    if (!response.ok) {
        throw new Error(
            "Could not obtain the security token. Please refresh the page."
        );
    }

    const data = await response.json();

    if (!data.csrf_token) {
        throw new Error("Security token missing. Please refresh the page.");
    }

    csrfTokenCache = data.csrf_token;
    return csrfTokenCache;
}

// Shared API helper
async function api(path, method = "GET", body) {
    const verb = method.toUpperCase();
    const headers = {};

    if (body !== undefined && body !== null) {
        headers["Content-Type"] = "application/json";
    }

    if (!["GET", "HEAD", "OPTIONS"].includes(verb)) {
        headers["X-CSRF-Token"] = await getCsrfToken();
    }

    const r = await fetch(path, {
        method: verb,
        credentials: "same-origin",
        headers,
        body: body !== undefined && body !== null
            ? JSON.stringify(body)
            : undefined
    });

    if (r.status === 401) {
        location.href = "/login";
        throw new Error("Please sign in");
    }

    const d = await r.json().catch(() => ({}));

    if (!r.ok) {
        throw new Error(
            typeof d.detail === "string"
                ? d.detail
                : Array.isArray(d.detail)
                    ? d.detail.map(x => x.msg).join(", ")
                    : "Request failed"
        );
    }

    return d;
}

// Date and time formatting (India Standard Time)
const fmt = s => {
    if (!s) return "";

    const timestamp =
        /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(s)
            ? s + "+05:30"
            : s;

    const date = new Date(timestamp);

    if (Number.isNaN(date.getTime())) return s;

    return new Intl.DateTimeFormat("en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "numeric",
        minute: "2-digit",
        hour12: true,
        timeZone: "Asia/Kolkata"
    }).format(date);
};

// Message helper
const say = (t, ok) => {
    const e = $("#msg");

    if (e) {
        e.textContent = t;
        e.className = "msg" + (ok ? " ok" : "");
    }
};

// Wait until the logged-in user's details are available
const ready = fn =>
    window.ME
        ? fn()
        : document.addEventListener("me-ready", fn);

// Initialize the shared sidebar and authentication
(async () => {
    try {
        window.ME = await api("/api/auth/me");
    } catch (e) {
        console.error("Authentication check failed:", e);
        return;
    }

    const nav = $("#nav");

    if (nav) {
        const dashboard = $("#navDash");

        if (dashboard) {
            dashboard.href = "/" + window.ME.role;
        }

        if (window.ME.role === "employee") {
            nav.querySelectorAll("[data-staff]")
                .forEach(e => e.remove());
        }

        nav.querySelectorAll("a").forEach(a => {
            if (a.getAttribute("href") === location.pathname) {
                a.classList.add("on");
            }
        });

        const logout = $("#logout");

        if (logout) {
            logout.onclick = async e => {
                e.preventDefault();

                try {
                    await api("/api/auth/logout", "POST");
                    location.href = "/login";
                } catch (error) {
                    console.error("Logout failed:", error);
                    say(error.message || "Logout failed. Please try again.", false);
                }
            };
        }
    }

    document.dispatchEvent(new Event("me-ready"));
})();
