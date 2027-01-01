(() => {
    'use strict';
    const root = document.documentElement;
    const key = 'prepx-theme';
    const system = window.matchMedia('(prefers-color-scheme: dark)');
    function storedTheme() {
        try {
            const value = localStorage.getItem(key);
            if (value === 'dark' || value === 'light') return value;
        } catch { /* Storage may be disabled. */ }
    }
    let preference = storedTheme();
    function apply() {
        const dark = preference ? preference === 'dark' : system.matches;
        const previous = root.dataset.bsTheme;
        root.dataset.bsTheme = dark ? 'dark' : 'light';
        const toggle = document.getElementById('theme-toggle');
        if (toggle) {
            toggle.setAttribute('aria-pressed', String(dark));
            toggle.title = dark ? 'Switch to light theme' : 'Switch to dark theme';
            toggle.querySelector('i').className = dark ? 'bi bi-sun' : 'bi bi-moon-stars';
        }
        if (previous !== root.dataset.bsTheme) document.dispatchEvent(new Event('prepx:theme'));
    }
    // Set the Bootstrap theme before stylesheets load to avoid a flash on navigation.
    apply();
    document.addEventListener('DOMContentLoaded', () => {
        const button = document.getElementById('theme-toggle');
        button.addEventListener('click', () => {
            preference = root.dataset.bsTheme === 'dark' ? 'light' : 'dark';
            try { localStorage.setItem(key, preference); } catch {}
            apply();
        });
        apply();
    });
    system.addEventListener?.('change', () => { if (!preference) apply(); });
    window.addEventListener('storage', event => {
        if (event.key === key || event.key === null) {
            preference = storedTheme();
            apply();
        }
    });
})();
