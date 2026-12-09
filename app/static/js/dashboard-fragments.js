// Cancel superseded filter requests and preserve filters owned by other cards.
(function () {
    const requests = new Map();
    function controlledNames(form) {
        return Array.from(form.elements).filter(function (input) {
            return input.name && input.type !== 'hidden' && input.type !== 'submit';
        }).map(function (input) { return input.name; });
    }
    function searchForForm(form, clear) {
        const params = new URLSearchParams(window.location.search);
        const names = new Set(controlledNames(form));
        names.forEach(function (name) { params.delete(name); });
        if (!clear) {
            const values = new FormData(form);
            names.forEach(function (name) {
                values.getAll(name).forEach(function (value) { if (value !== '') params.append(name, value); });
            });
        }
        const query = params.toString();
        return query ? '?' + query : '';
    }
    function aborted() {
        const error = new Error('Request cancelled');
        error.name = 'AbortError';
        return error;
    }
    function cancellable(promise, signal) {
        if (signal.aborted) return Promise.reject(aborted());
        return new Promise(function (resolve, reject) {
            function cancel() { reject(aborted()); }
            signal.addEventListener('abort', cancel, {once: true});
            promise.then(function (value) {
                signal.removeEventListener('abort', cancel);
                resolve(value);
            }, function (error) {
                signal.removeEventListener('abort', cancel);
                reject(error);
            });
        });
    }
    async function fetchText(url, options = {}) {
        const controller = new AbortController();
        let timedOut = false;
        const timeout = setTimeout(function () {
            timedOut = true;
            controller.abort();
        }, options.timeoutMs || 20000);
        try {
            const response = await cancellable(fetch(url, {
                cache: 'no-store', signal: controller.signal
            }), controller.signal);
            if (!response.ok) throw new Error('Unable to load this section. Please try again.');
            return await cancellable(response.text(), controller.signal);
        } catch (error) {
            if (timedOut) throw new Error('The request timed out. Please try again.');
            throw error;
        } finally {
            clearTimeout(timeout);
        }
    }
    async function replace(options) {
        let target = document.querySelector(options.selector);
        if (!target) return;
        const ongoing = requests.get(options.selector);
        if (ongoing && ongoing.requestUrl === options.url) return;
        const baseline = new URLSearchParams(window.location.search);
        const requested = new URLSearchParams(options.search);
        const changedNames = new Set([...baseline.keys(), ...requested.keys()]);
        for (const name of changedNames) {
            if (JSON.stringify(baseline.getAll(name)) === JSON.stringify(requested.getAll(name))) changedNames.delete(name);
        }
        const previous = requests.get(options.selector);
        if (previous) previous.abort();
        const controller = new AbortController();
        controller.requestUrl = options.url;
        requests.set(options.selector, controller);
        target.setAttribute('aria-busy', 'true');
        let delayTimer;
        let timeout;
        let timedOut = false;
        try {
            if (options.debounceMs > 0) {
                await cancellable(new Promise(function (resolve) {
                    delayTimer = setTimeout(resolve, options.debounceMs);
                }), controller.signal);
            }
            timeout = setTimeout(function () {
                timedOut = true;
                controller.abort();
            }, options.timeoutMs || 20000);
            const response = await cancellable(fetch(options.url, {
                signal: controller.signal, cache: 'no-store'
            }), controller.signal);
            if (!response.ok) throw new Error('The dashboard could not update. Please try again.');
            const html = await cancellable(response.text(), controller.signal);
            if (requests.get(options.selector) !== controller || controller.signal.aborted) return;
            if (options.expectedSelector) {
                const content = document.createElement('div');
                content.innerHTML = html;
                if (!content.querySelector(options.expectedSelector)) {
                    throw new Error('The dashboard returned an incomplete response. Please try again.');
                }
            }
            if (options.replaceRoot) {
                const holder = document.createElement('div');
                holder.innerHTML = html.trim();
                if (!holder.firstElementChild || !holder.firstElementChild.matches(options.selector)) {
                    throw new Error('The dashboard returned an unexpected response. Please try again.');
                }
                const replacement = holder.firstElementChild;
                target.replaceWith(replacement);
                target = replacement;
            } else target.innerHTML = html;
            const merged = new URLSearchParams(window.location.search);
            changedNames.forEach(function (name) {
                merged.delete(name);
                requested.getAll(name).forEach(function (value) { merged.append(name, value); });
            });
            const query = merged.toString();
            window.history.replaceState(null, '', window.location.pathname + (query ? '?' + query : '') + window.location.hash);
            if (options.onUpdated) options.onUpdated();
        } catch (error) {
            if ((timedOut || error.name !== 'AbortError') && requests.get(options.selector) === controller) {
                if (typeof window.showModal === 'function') window.showModal('Unable to update', timedOut ? 'The request timed out. Please try again.' : error.message);
            }
        } finally {
            clearTimeout(delayTimer);
            clearTimeout(timeout);
            if (requests.get(options.selector) === controller) {
                target.removeAttribute('aria-busy');
                requests.delete(options.selector);
            }
        }
    }
    window.NocDashboardFragments = { replace: replace, searchForForm: searchForForm, fetchText: fetchText };
})();
