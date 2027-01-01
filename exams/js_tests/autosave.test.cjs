// Run with node --test exams/js_tests/autosave.test.cjs. No browser packages required.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {runInNewContext} = require('node:vm');

const source = readFileSync(join(__dirname, '../../static/js/exam.js'), 'utf8');
const nextTurn = () => new Promise(resolve => setImmediate(resolve));
const ok = () => ({ok: true, status: 200, json: async () => ({success: true, result_url: '/result'})});

function practicePage() {
    // Minimal DOM for the real practice script, with manually released HTTP responses.
    function element() {
        return {
            textContent: '', children: [], dataset: {}, classList: {add() {}, remove() {}},
            appendChild(child) { this.children.push(child); },
            prepend() {},
            showModal() { this.open = true; },
            close() { this.open = false; },
            set innerHTML(value) { this.children = []; },
            querySelectorAll() { return this.children.map(wrapper => wrapper.children[0]); },
            addEventListener(event, callback) { this[event] = callback; },
        };
    }
    const elements = {};
    const get = id => elements[id] ??= element();
    get('exam-config').textContent = JSON.stringify({
        editable: true, remainingSeconds: 300, answerUrl: '/answer',
        submitUrl: '/submit', securityUrl: '/security',
        questions: [1, 2].map(question_id => ({question_id, text: 'Question', options: {}})),
    });
    const requests = [];
    const window = {location: {}};
    runInNewContext(source, {
        window, setInterval() {},
        document: {getElementById: get, createElement: element, addEventListener() {}},
        fetch(url, init) {
            if (url === '/security') return Promise.resolve(ok());
            return new Promise((resolve, reject) => requests.push({
                url, data: JSON.parse(init.body), finish: () => resolve(ok()), reject,
            }));
        },
    });
    const choose = index => {
        const input = get('q-options').children[index].children[0];
        input.change({target: input});
    };
    return {requests, choose, get, window};
}

test('a newer answer cannot be overtaken by submission', async () => {
    const {requests, choose, get, window} = practicePage();
    choose(0);
    choose(1);
    get('btn-confirm-submit').click();
    assert.equal(requests.length, 1);
    assert.equal(requests[0].data.selected_option, 'A');
    requests[0].finish();
    await nextTurn();
    assert.equal(requests.length, 2);
    assert.equal(requests[1].data.selected_option, 'B');
    assert.equal(requests[1].data.question_id, 1);
    requests[1].finish();
    await nextTurn();
    assert.equal(requests[2].url, '/submit');
    requests[2].finish();
    await nextTurn();
    assert.equal(window.location.href, '/result');
});

test('network failure keeps the answer and blocks submission until retry', async () => {
    const {requests, choose, get} = practicePage();
    choose(2);
    get('btn-confirm-submit').click();
    requests[0].reject(new Error('Offline'));
    await nextTurn();
    assert.equal(requests.length, 1);
    assert.match(get('save-status').textContent, /Unsaved/);
    assert.match(get('submit-summary').textContent, /retry/i);
    assert.equal(get('btn-confirm-submit').disabled, false);
    get('btn-confirm-submit').click();
    assert.equal(requests[1].data.selected_option, 'C');
    requests[1].finish();
    await nextTurn();
    assert.equal(requests[2].url, '/submit');
    requests[2].finish();
});

test('navigation waits for the original question to save', async () => {
    const {requests, choose, get} = practicePage();
    choose(0);
    get('btn-next').click();
    assert.match(get('q-progress').textContent, /1 of 2/);
    requests[0].reject(new Error('Offline'));
    await nextTurn();
    assert.match(get('q-progress').textContent, /1 of 2/);
    get('btn-next').click();
    assert.equal(requests[1].data.question_id, 1);
    requests[1].finish();
    await nextTurn();
    assert.match(get('q-progress').textContent, /2 of 2/);
});

test('review shows current counts and cancelling preserves the selected answer', async () => {
    const {requests, choose, get} = practicePage();
    choose(0);
    requests[0].finish();
    await nextTurn();
    get('btn-submit').click();
    assert.equal(get('submitModal').open, true);
    assert.match(get('submit-summary').textContent, /Answered: 1 \/ 2. Unanswered: 1/);
    assert.equal(get('review-save').textContent, 'Saved');
    assert.equal(get('review-time').textContent, get('timer-display').textContent);
    get('btn-cancel-submit').click();
    assert.equal(get('submitModal').open, false);
    get('btn-submit').click();
    assert.match(get('submit-summary').textContent, /Answered: 1/);
    assert.equal(requests.length, 1);
});
