(() => {
    'use strict';
    const byId = id => document.getElementById(id);
    const form = byId('exam-form');
    const cards = [...form.querySelectorAll('.question-card')];
    const buttons = [...form.querySelectorAll('.question-nav-btn')];
    const previous = byId('previous-btn');
    const next = byId('next-btn');
    const status = byId('answer-save-status');
    const timer = byId('exam-timer');
    const dialog = byId('submitModal');
    const summary = byId('submit-summary');
    const headers = {'X-CSRFToken': form.elements.csrfmiddlewaretoken.value};
    const saves = new Map();
    const failed = new Set();
    let connected = false;
    let submitting = false;
    let current = 0;
    let deadline = Date.now() + Number(form.dataset.seconds) * 1000;
    let polling = false;

    function showStatus(text, state) {
        if (status.textContent !== text) status.textContent = text;
        status.dataset.state = state;
    }

    function updateStatus() {
        if (submitting) return;
        if (!navigator.onLine) {
            showStatus(saves.size || failed.size ? 'Offline - unsaved answers' : 'Offline - reconnect to save', 'error');
        } else if (failed.size) {
            showStatus('Unsaved answers - retrying...', 'error');
        } else if (saves.size) {
            showStatus('Saving answers...', 'pending');
        } else if (!connected) {
            showStatus('Checking connection...', 'pending');
        } else {
            showStatus(answered() ? 'Connected - all answers saved' : 'Connected - autosave ready', 'saved');
        }
        if (dialog.open) updateSummary();
    }

    function answered() {
        return form.querySelectorAll('input[type="radio"]:checked').length;
    }

    function updateSummary() {
        const count = answered();
        let message = `Answered: ${count} / ${cards.length}. Unanswered: ${cards.length - count}.`;
        if (!navigator.onLine) message += ' Reconnect before submitting.';
        else if (failed.size || saves.size) message += ' Submission includes all selected answers if received before the deadline.';
        if (summary.textContent !== message) summary.textContent = message;
        byId('review-time').textContent = timer.textContent;
        const saved = byId('review-save');
        if (saved.textContent !== status.textContent) saved.textContent = status.textContent;
        byId('btn-confirm-submit').disabled = !navigator.onLine;
    }

    function refreshPalette() {
        buttons.forEach((button, index) => {
            const selected = Boolean(cards[index].querySelector('input:checked'));
            button.classList.toggle('answered', selected);
            button.setAttribute('aria-current', String(index === current));
            button.setAttribute('aria-label', `Question ${index + 1}, ${selected ? 'answered' : 'unanswered'}`);
        });
        byId('answered-progress').textContent = `${answered()} / ${cards.length} answered`;
    }

    function show(index, focus = true) {
        if (index < 0 || index >= cards.length || submitting) return;
        current = index;
        cards.forEach((card, i) => { card.hidden = i !== current; });
        previous.disabled = index === 0;
        next.disabled = index === cards.length - 1;
        refreshPalette();
        try { localStorage.setItem(form.dataset.storageKey, String(index + 1)); } catch {}
        if (focus) {
            cards[index].querySelector('h2').focus({preventScroll: true});
            cards[index].scrollIntoView({block: 'start'});
        }
    }

    async function request(url, options = {}) {
        const response = await fetch(url, {
            cache: 'no-store', signal: window.AbortSignal?.timeout?.(8000), ...options,
        });
        const data = await response.json();
        if (data.redirect_url) {
            submitting = true;
            form.inert = true;
            location.replace(data.redirect_url);
            return;
        }
        if (!response.ok || !data.success) throw new Error('Request failed');
        return data;
    }

    // Serialize changes to each question. Retry only the latest checked choice.
    function save(card) {
        if (submitting) return;
        const choice = card.querySelector('input:checked')?.value;
        if (!choice) return;
        const pending = saves.get(card) || Promise.resolve();
        const task = pending.then(async () => {
            const body = new FormData();
            body.set('selected_option', choice);
            await request(card.dataset.saveUrl, {method: 'POST', headers, body});
            failed.delete(card);
            connected = true;
        }).catch(() => failed.add(card)).finally(() => {
            if (saves.get(card) === task) saves.delete(card);
            updateStatus();
        });
        saves.set(card, task);
        updateStatus();
    }

    function retry() {
        if (navigator.onLine && !submitting) {
            for (const card of failed) if (!saves.has(card)) save(card);
        }
    }

    async function submit(automatic) {
        if (submitting || (!automatic && !navigator.onLine)) return;
        submitting = true;
        if (dialog.open) dialog.close();
        form.inert = true;
        showStatus('Finishing answer saves...', 'pending');
        await Promise.all(saves.values());
        if (!automatic && Date.now() < deadline) {
            if (!navigator.onLine) {
                submitting = false;
                form.inert = false;
                updateStatus();
                return;
            }
            // A regular form POST carries even choices whose autosaves failed.
            showStatus('Submitting exam...', 'pending');
            form.submit();
            return;
        }
        showStatus('Time is up - submitting saved answers...', 'pending');
        async function finish() {
            try {
                await request(form.dataset.timeoutUrl, {method: 'POST', headers});
            } catch {
                showStatus('Submission pending - retrying...', 'error');
                setTimeout(finish, 2000);
            }
        }
        finish();
    }

    function tick() {
        const seconds = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
        timer.textContent = [Math.floor(seconds / 60), seconds % 60].map(n => String(n).padStart(2, '0')).join(':');
        timer.classList.toggle('text-danger', seconds <= 60);
        if (dialog.open) byId('review-time').textContent = timer.textContent;
        if (!seconds) submit(true);
    }

    // The server timer also reports teacher termination and completed attempts.
    async function sync() {
        if (submitting || polling) return;
        polling = true;
        try {
            const data = await request(form.dataset.timerUrl);
            if (data && !submitting) {
                connected = true;
                deadline = Date.now() + data.remaining_seconds * 1000;
                tick();
                retry();
            }
        } catch {
            connected = false;
        } finally {
            polling = false;
            updateStatus();
        }
    }

    cards.forEach(card => card.addEventListener('change', () => {
        refreshPalette();
        save(card);
    }));
    buttons.forEach((button, index) => button.addEventListener('click', () => show(index)));
    previous.addEventListener('click', () => show(current - 1));
    next.addEventListener('click', () => show(current + 1));
    form.addEventListener('submit', event => {
        event.preventDefault();
        if (submitting) return;
        updateSummary();
        if (dialog.showModal) dialog.showModal();
        else if (window.confirm(summary.textContent + ' Submit now?')) submit(false);
    });
    byId('btn-cancel-submit').addEventListener('click', () => dialog.close());
    byId('btn-confirm-submit').addEventListener('click', () => submit(false));
    window.addEventListener('offline', () => { connected = false; updateStatus(); });
    window.addEventListener('online', () => { retry(); sync(); updateStatus(); });
    document.addEventListener('visibilitychange', () => { if (!document.hidden) sync(); });
    let stored;
    try { stored = Number(localStorage.getItem(form.dataset.storageKey)); } catch {}
    show(Number.isInteger(stored) && stored >= 1 && stored <= cards.length ? stored - 1 : 0, false);
    byId('exam-navigation').hidden = byId('conducted-palette').hidden = false;
    tick();
    sync();
    setInterval(tick, 1000);
    setInterval(sync, 2500);
})();
