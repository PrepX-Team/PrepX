(function () {
    'use strict';

    const configElement = document.getElementById('exam-config');

    if (!configElement) {
        return;
    }

    const config = JSON.parse(configElement.textContent);

    let current = 0;
    let remaining = Number(config.remainingSeconds) || 0;
    let editable = Boolean(config.editable);

    // One snapshot per question. Changes made during a request stay pending.
    const pending = new Map();
    let saving = null;
    let questionStartTime = Date.now();
    let navigating = false;
    let isSubmitting = false;

    let lastAnswerChangeTime = 0;

    const IDLE_THRESHOLD_SECONDS =
        Number(config.idleThresholdSeconds) || 300;

    const RAPID_ANSWER_THRESHOLD_SECONDS =
        Number(config.rapidAnswerThresholdSeconds) || 2;

    const TIMER_WARNING_SECONDS =
        Number(config.timerWarningSeconds) || 300;

    const TIMER_CRITICAL_SECONDS =
        Number(config.timerCriticalSeconds) || 60;

    const AUTOSAVE_SYNC_SECONDS =
        Number(config.autosaveSyncSeconds) || 30;


    // ------------------------------------------------------------
    // DOM helpers
    // ------------------------------------------------------------

    const timerDisplay = document.getElementById('timer-display');
    const warningBox = document.getElementById('exam-warning');
    const progressDisplay = document.getElementById('q-progress');
    const questionText = document.getElementById('q-text');
    const optionsContainer = document.getElementById('q-options');
    const palette = document.getElementById('palette');
    const saveStatus = document.getElementById('save-status');
    const previousButton = document.getElementById('btn-prev');
    const nextButton = document.getElementById('btn-next');
    const reviewButton = document.getElementById('btn-review');
    const questionPanel = document.getElementById('question-panel');
    const submitButton = document.getElementById('btn-submit');
    const confirmSubmitButton = document.getElementById('btn-confirm-submit');
    const submitSummary = document.getElementById('submit-summary');
    const submitModal = document.getElementById('submitModal');


    // ------------------------------------------------------------
    // CSRF
    // ------------------------------------------------------------

    function getCookie(name) {
        const cookies = document.cookie
            ? document.cookie.split('; ')
            : [];

        for (const cookie of cookies) {
            const separatorIndex = cookie.indexOf('=');

            if (separatorIndex === -1) {
                continue;
            }

            const key = cookie.substring(0, separatorIndex);
            const value = cookie.substring(separatorIndex + 1);

            if (key === name) {
                return decodeURIComponent(value);
            }
        }

        return null;
    }


    function csrfToken() {
        return getCookie('csrftoken');
    }


    // ------------------------------------------------------------
    // HTTP helpers
    // ------------------------------------------------------------

    async function postJSON(url, data) {
        const response = await fetch(url, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken(),
            },
            credentials: 'same-origin',
            body: JSON.stringify(data),
            signal: window.AbortSignal?.timeout?.(10000),
        });

        let responseData = {};

        try {
            responseData = await response.json();
        } catch (error) {
            responseData = {
                success: false,
                error: 'Invalid server response.',
            };
        }

        return {
            ok: response.ok,
            status: response.status,
            data: responseData,
        };
    }


    async function getJSON(url) {
        const response = await fetch(url, {
            method: 'GET',
            credentials: 'same-origin',
            headers: {
                'Accept': 'application/json',
            },
        });

        let responseData = {};

        try {
            responseData = await response.json();
        } catch (error) {
            responseData = {
                success: false,
                error: 'Invalid server response.',
            };
        }

        return {
            ok: response.ok,
            status: response.status,
            data: responseData,
        };
    }


    // ------------------------------------------------------------
    // UI helpers
    // ------------------------------------------------------------

    function setStatus(text) {
        if (saveStatus) {
            saveStatus.textContent = text;
            if (submitModal.open) document.getElementById('review-save').textContent = text;
            saveStatus.dataset.state = text.startsWith('Unsaved') ? 'error'
                : text === 'Saved' ? 'saved' : 'pending';
        }
    }


    function showWarning(text) {
        if (!warningBox) {
            return;
        }

        warningBox.textContent = '⚠ ' + text;
        warningBox.classList.remove('d-none');
    }


    function hideWarning() {
        if (!warningBox) {
            return;
        }

        warningBox.textContent = '';
        warningBox.classList.add('d-none');
    }


    function formatTime(seconds) {
        seconds = Math.max(0, Math.floor(seconds));

        const minutes = Math.floor(seconds / 60);
        const remainingSeconds = seconds % 60;

        return (
            String(minutes).padStart(2, '0') +
            ':' +
            String(remainingSeconds).padStart(2, '0')
        );
    }


    function updateTimerDisplay() {
        if (!timerDisplay) {
            return;
        }

        timerDisplay.textContent = formatTime(remaining);

        timerDisplay.classList.remove(
            'text-warning',
            'text-danger'
        );

        if (remaining <= TIMER_CRITICAL_SECONDS) {
            timerDisplay.classList.add('text-danger');
        } else if (remaining <= TIMER_WARNING_SECONDS) {
            timerDisplay.classList.add('text-warning');
        }
    }


    function setInterfaceEditable(value) {
        editable = Boolean(value);

        if (previousButton) {
            previousButton.disabled = !editable;
        }

        if (nextButton) {
            nextButton.disabled = !editable;
        }

        if (reviewButton) {
            reviewButton.disabled = !editable;
        }

        if (optionsContainer) {
            optionsContainer
                .querySelectorAll('input[type="radio"]')
                .forEach(input => {
                    input.disabled = !editable;
                });
        }

        if (!editable) {
            showWarning(
                'This attempt is no longer editable.'
            );
        }
        updateNavigationButtons();
    }


    // ------------------------------------------------------------
    // Question time tracking
    // ------------------------------------------------------------

    function resetQuestionTimer() {
        questionStartTime = Date.now();
    }


    // ------------------------------------------------------------
    // Rendering
    // ------------------------------------------------------------

    function render() {
        const question = config.questions[current];

        if (!question) {
            return;
        }

        if (progressDisplay) {
            progressDisplay.textContent =
                `Question ${current + 1} of ${config.questions.length}`;
        }

        if (questionText) {
            questionText.textContent = question.text;
        }

        if (optionsContainer) {
            optionsContainer.innerHTML = '';

            ['A', 'B', 'C', 'D'].forEach(option => {
                const wrapper = document.createElement('div');
                wrapper.className = 'form-check mb-2';

                const input = document.createElement('input');

                input.className = 'form-check-input';
                input.type = 'radio';
                input.name = 'option';
                input.id = `option-${option}`;
                input.value = option;
                input.checked =
                    question.selected_option === option;
                input.disabled = !editable;

                const label = document.createElement('label');

                label.className = 'form-check-label';
                label.htmlFor = input.id;
                label.textContent =
                    `${option}. ${question.options[option]}`;

                input.addEventListener(
                    'change',
                    onAnswerChange
                );

                wrapper.appendChild(input);
                wrapper.appendChild(label);

                optionsContainer.appendChild(wrapper);
            });
        }

        if (reviewButton) {
            reviewButton.textContent =
                question.marked_for_review
                    ? 'Unmark Review'
                    : 'Mark for Review';
        }

        renderPalette();

        resetQuestionTimer();
        updateNavigationButtons();
    }


    function renderPalette() {
        if (!palette) {
            return;
        }

        palette.innerHTML = '';

        config.questions.forEach((question, index) => {
            const button = document.createElement('button');

            button.type = 'button';
            button.dataset.index = index;
            const state = question.selected_option ? 'answered' : 'unanswered';
            button.setAttribute?.('aria-label', `Question ${index + 1}, ${state}${question.marked_for_review ? ', marked for review' : ''}`);
            button.setAttribute?.('aria-current', String(index === current));
            button.dataset.marked = String(Boolean(question.marked_for_review));
            button.dataset.answered = String(Boolean(question.selected_option));

            let className = 'btn btn-sm ';

            if (index === current) {
                className += 'btn-primary';
            } else if (question.marked_for_review) {
                className += 'btn-warning';
            } else if (question.selected_option) {
                className += 'btn-success';
            } else {
                className += 'btn-outline-secondary';
            }

            button.className = className;
            button.textContent = index + 1;
            button.disabled = !editable;

            button.addEventListener('click', function () {
                goTo(index);
            });

            palette.appendChild(button);
        });
    }


    function updateNavigationButtons() {
        if (previousButton) {
            previousButton.disabled =
                !editable || current === 0;
        }

        if (nextButton) {
            nextButton.disabled =
                !editable ||
                current === config.questions.length - 1;
        }
    }


    // ------------------------------------------------------------
    // Answer persistence
    // ------------------------------------------------------------

    function onAnswerChange(event) {
        if (!editable || isSubmitting) {
            return;
        }

        const question = config.questions[current];

        question.selected_option = event.target.value;

        const now = Date.now();

        if (
            lastAnswerChangeTime > 0 &&
            (now - lastAnswerChangeTime) / 1000
                <= RAPID_ANSWER_THRESHOLD_SECONDS
        ) {
            logSecurityEvent('rapid_answer');
        }

        lastAnswerChangeTime = now;

        saveCurrentQuestion();
        renderPalette();
    }


    function saveCurrentQuestion() {
        const question = config.questions[current];
        if (editable && question) {
            const elapsed = Math.max(0, Math.floor((Date.now() - questionStartTime) / 1000));
            questionStartTime += elapsed * 1000;
            const id = question.question_id;
            const previous = pending.get(id);
            pending.set(id, {
                question_id: id,
                selected_option: question.selected_option || null,
                marked_for_review: Boolean(question.marked_for_review),
                time_spent: (previous?.time_spent || 0) + elapsed,
            });
        }
        return flushSaves();
    }

    function flushSaves() {
        if (!saving) {
            saving = drainSaves().finally(() => { saving = null; });
        }
        return saving;
    }

    async function drainSaves() {
        while (pending.size) {
            const [id, snapshot] = pending.entries().next().value;
            setStatus('Saving…');
            try {
                const result = await postJSON(config.answerUrl, snapshot);
                if (result.status === 409) {
                    setInterfaceEditable(false);
                    setStatus('Attempt closed');
                    pending.clear();
                    return false;
                }
                if (!result.ok || !result.data.success) throw new Error('Save failed');
                const latest = pending.get(id);
                if (latest === snapshot) {
                    pending.delete(id);
                } else {
                    latest.time_spent -= snapshot.time_spent;
                }
            } catch {
                setStatus('Unsaved - retrying automatically...');
                showWarning('Answer not saved. Retry before leaving this question.');
                return false;
            }
        }
        setStatus('Saved');
        if (warningBox?.textContent.includes('Answer not saved.')) hideWarning();
        return true;
    }

    async function submitAttempt(isAutomatic = false) {
        if (isSubmitting) return;
        isSubmitting = true;
        if (isAutomatic && submitModal.open) submitModal.close();
        optionsContainer.querySelectorAll('input').forEach(input => { input.disabled = true; });
        submitButton.disabled = true;
        confirmSubmitButton.disabled = true;
        confirmSubmitButton.textContent = 'Submitting…';
        try {
            // Lock the controls without dropping the last change from the queue.
            const saved = await saveCurrentQuestion();
            if (!saved && editable && !isAutomatic && remaining > 0) {
                throw new Error('Could not save your answers. Check your connection and retry submission.');
            }
            const result = await postJSON(config.submitUrl, {});
            if (!result.ok || !result.data.success) {
                throw new Error(result.data.error || 'Submission failed. Please retry.');
            }
            window.location.href = result.data.result_url;
        } catch (error) {
            isSubmitting = false;
            setInterfaceEditable(editable);
            submitButton.disabled = false;
            confirmSubmitButton.disabled = false;
            confirmSubmitButton.textContent = 'Retry submission';
            const message = error.message || 'Connection issue. Please retry submission.';
            submitSummary.textContent = message;
            showWarning(message);
        }
    }


    // ------------------------------------------------------------
    // Navigation
    // ------------------------------------------------------------

    async function goTo(index) {
        if (!editable || navigating || isSubmitting || index < 0 ||
            index >= config.questions.length || index === current) return;
        navigating = true;
        const saved = await saveCurrentQuestion();
        navigating = false;
        if (!saved || !editable || isSubmitting) return;
        current = index;
        render();
        questionText.focus?.({preventScroll: true});
        questionPanel.scrollIntoView?.({block: 'start'});
    }

    // ------------------------------------------------------------
    // Review
    // ------------------------------------------------------------

    async function toggleReview() {
        if (!editable || isSubmitting) {
            return;
        }

        const question = config.questions[current];

        question.marked_for_review =
            !question.marked_for_review;

        renderPalette();

        if (reviewButton) {
            reviewButton.textContent =
                question.marked_for_review
                    ? 'Unmark Review'
                    : 'Mark for Review';
        }

        await saveCurrentQuestion();
    }


    // ------------------------------------------------------------
    // Timer
    // ------------------------------------------------------------

    function tickTimer() {
        if (remaining <= 0) {
            if (editable && !isSubmitting) {
                setInterfaceEditable(false);
                submitAttempt(true);
            }
            return;
        }

        remaining = Math.max(0, remaining - 1);

        const el = document.getElementById('timer-display');

        el.textContent = formatTime(remaining);
        if (submitModal.open) document.getElementById('review-time').textContent = el.textContent;

        el.className =
            'fw-bold fs-5 ' +
            (
                remaining < 60
                    ? 'text-danger'
                    : remaining < 300
                        ? 'text-warning'
                        : ''
            );

        if (remaining <= 0 && editable && !isSubmitting) {
            setInterfaceEditable(false);

            showWarning(
                'Time is up. Submitting your test...'
            );

            submitAttempt(true);
        }
    }


    async function syncTimer() {
        try {
            const result =
                await getJSON(config.timerUrl);

            if (isSubmitting || !result.ok) {
                return;
            }

            const data = result.data;

            if (
                typeof data.remaining_seconds ===
                'number'
            ) {
                remaining =
                    Math.max(
                        0,
                        data.remaining_seconds
                    );
            }

            if (
                typeof data.editable ===
                'boolean'
            ) {
                setInterfaceEditable(
                    data.editable
                );
            }

            updateTimerDisplay();

            if (
                typeof data.attempt_status ===
                'string' &&
                data.attempt_status !==
                'in_progress'
            ) {
                setInterfaceEditable(false);
                window.location.replace(config.resultUrl);
            }

        } catch (error) {
            /*
             * Do not stop the local timer merely because
             * synchronization temporarily failed.
             */
        }
    }


    // ------------------------------------------------------------
    // Security / anti-cheat event logging
    // ------------------------------------------------------------

    async function logSecurityEvent(eventType) {
        try {
            await postJSON(
                config.securityUrl,
                {
                    event_type: eventType,
                }
            );
        } catch (error) {
            /*
             * Security telemetry failure must not crash
             * the examination interface.
             */
        }
    }


    // Tab/window visibility
    document.addEventListener(
        'visibilitychange',
        function () {
            if (document.hidden) {
                logSecurityEvent('tab_switch');

                showWarning(
                    'Leaving the exam window has been detected. ' +
                    'This activity has been recorded.'
                );
            }
        }
    );


    // Fullscreen exit
    document.addEventListener(
        'fullscreenchange',
        function () {
            if (!document.fullscreenElement) {
                logSecurityEvent(
                    'fullscreen_exit'
                );
            }
        }
    );


    // Copy
    if (questionPanel) {
        questionPanel.addEventListener(
            'copy',
            function (event) {
                event.preventDefault();

                logSecurityEvent(
                    'copy_attempt'
                );
            }
        );


        // Paste
        questionPanel.addEventListener(
            'paste',
            function (event) {
                event.preventDefault();

                logSecurityEvent(
                    'paste_attempt'
                );
            }
        );


        // Right click
        questionPanel.addEventListener(
            'contextmenu',
            function (event) {
                event.preventDefault();

                logSecurityEvent(
                    'right_click'
                );
            }
        );
    }


    // ------------------------------------------------------------
    // Idle detection
    // ------------------------------------------------------------

    let lastActivityTime = Date.now();
    let idleLogged = false;

    [
        'mousemove',
        'keydown',
        'click',
        'touchstart',
    ].forEach(eventName => {
        document.addEventListener(
            eventName,
            function () {
                lastActivityTime = Date.now();
                idleLogged = false;
            }
        );
    });


    setInterval(function () {
        if (!editable || idleLogged) {
            return;
        }

        const idleSeconds =
            (Date.now() - lastActivityTime) / 1000;

        if (
            idleSeconds >=
            IDLE_THRESHOLD_SECONDS
        ) {
            logSecurityEvent('idle');

            idleLogged = true;
        }
    }, 10000);


    // ------------------------------------------------------------
    // Fullscreen button
    // ------------------------------------------------------------

    if (questionPanel) {
        const fullscreenButton =
            document.createElement('button');

        fullscreenButton.type = 'button';
        fullscreenButton.textContent =
            'Enter Fullscreen';

        fullscreenButton.className =
            'btn btn-outline-primary btn-sm mb-2';

        fullscreenButton.addEventListener(
            'click',
            function () {
                if (
                    document.documentElement
                        .requestFullscreen
                ) {
                    document.documentElement
                        .requestFullscreen()
                        .catch(() => {});
                }
            }
        );

        questionPanel.prepend(
            fullscreenButton
        );
    }


    // ------------------------------------------------------------
    // Button event handlers
    // ------------------------------------------------------------

    if (previousButton) {
        previousButton.addEventListener(
            'click',
            function () {
                goTo(current - 1);
            }
        );
    }


    if (nextButton) {
        nextButton.addEventListener(
            'click',
            function () {
                goTo(current + 1);
            }
        );
    }


    if (reviewButton) {
        reviewButton.addEventListener(
            'click',
            toggleReview
        );
    }
    if (submitButton) {
        submitButton.addEventListener(
            'click',
            function () {
                if (!editable || isSubmitting) {
                    return;
                }

                const total = config.questions.length;

                const answered = config.questions.filter(
                    question => question.selected_option
                ).length;

                const marked = config.questions.filter(
                    question => question.marked_for_review
                ).length;

                if (submitSummary) {
                    submitSummary.textContent =
                        `Answered: ${answered} / ${total}. ` +
                        `Unanswered: ${total - answered}. ` +
                        `Marked for review: ${marked}.`;
                    document.getElementById('review-time').textContent = timerDisplay.textContent;
                    document.getElementById('review-save').textContent = saveStatus.textContent;
                    if (submitModal.showModal) submitModal.showModal();
                    else if (window.confirm(submitSummary.textContent + ' Submit now?')) submitAttempt();
                }
            }
        );
    }

    document.getElementById('btn-cancel-submit').addEventListener('click', () => {
        submitModal.close();
    });

    if (confirmSubmitButton) {
        confirmSubmitButton.addEventListener(
            'click',
            function () {
                submitAttempt(false);
            }
        );
    }


    // ------------------------------------------------------------
    // Initialization
    // ------------------------------------------------------------

    window.addEventListener?.('offline', () => setStatus('Unsaved changes may be pending. Reconnect to save.'));
    window.addEventListener?.('online', () => {
        if (!isSubmitting && editable) {
            syncTimer();
            if (pending.size) flushSaves();
            else setStatus('Autosave ready');
        }
    });
    setInterval(() => {
        if (pending.size && !saving && editable && !isSubmitting && navigator.onLine) flushSaves();
    }, 5000);

    render();
    updateTimerDisplay();

    setInterval(
        tickTimer,
        1000
    );

    setInterval(
        syncTimer,
        AUTOSAVE_SYNC_SECONDS * 1000
    );

})();