let controlsInitialized = false;

async function startCrawl() {
    const payload = {
        url: document.getElementById('seedUrl').value.trim(),
        depth: Number(document.getElementById('depthInput').value),
        workers: Number(document.getElementById('workersInput').value),
        queue: Number(document.getElementById('queueInput').value),
        rps: Number(document.getElementById('rpsInput').value),
    };

    if (!payload.url) {
        alert('Please enter a URL to crawl');
        return;
    }

    try {
        const response = await fetch('/api/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || 'Failed to start crawl');
        }

        document.getElementById('crawlMessage').textContent =
            `Crawling ${data.seed_url} in session #${data.session_id}`;
        document.getElementById('resultsSection').style.display = 'none';
        document.getElementById('pagesSection').style.display = 'none';
        await updateStats();
        await loadSessions();
    } catch (error) {
        console.error('Error starting crawl:', error);
        alert(error.message);
    }
}

async function stopCrawl() {
    try {
        const response = await fetch('/api/stop', { method: 'POST' });
        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || 'Failed to stop crawl');
        }

        document.getElementById('crawlMessage').textContent =
            'Crawl stopped. Indexed pages remain searchable in history.';
        await updateStats();
        await loadSessions();
    } catch (error) {
        console.error('Error stopping crawl:', error);
        alert(error.message);
    }
}

async function updateStats() {
    try {
        const response = await fetch('/api/stats');
        const data = await response.json();

        document.getElementById('crawled').textContent = data.crawled.toLocaleString();
        document.getElementById('queued').textContent = data.queued.toLocaleString();
        document.getElementById('errors').textContent = data.errors.toLocaleString();
        document.getElementById('activeFetches').textContent = data.active_fetches.toLocaleString();
        document.getElementById('pages').textContent = data.pages.toLocaleString();
        document.getElementById('tokens').textContent = data.tokens.toLocaleString();
        document.getElementById('sessionCount').textContent = data.session_count.toLocaleString();
        document.getElementById('aggregatePages').textContent = data.aggregate_pages.toLocaleString();
        document.getElementById('elapsed').textContent = Math.round(data.elapsed) + 's';
        document.getElementById('seedUrlDisplay').textContent = data.seed_url || 'Not started yet';

        if (data.defaults && !controlsInitialized) {
            document.getElementById('depthInput').value = data.defaults.depth;
            document.getElementById('workersInput').value = data.defaults.workers;
            document.getElementById('queueInput').value = data.defaults.queue;
            document.getElementById('rpsInput').value = data.defaults.rps;
            controlsInitialized = true;
        }

        const statusEl = document.getElementById('status');
        if (data.running) {
            statusEl.textContent = 'INDEXING';
            statusEl.style.color = '#ff2d2d';
            document.getElementById('stopHint').textContent =
                'Crawl is active. Stop only if you need to interrupt it. Best practice: wait for Queued = 0 and In Flight = 0.';
        } else if (data.seed_url) {
            statusEl.textContent = (data.session_status || 'complete').toUpperCase();
            statusEl.style.color = '#d7dbe0';
            if (data.queued === 0 && data.active_fetches === 0) {
                document.getElementById('stopHint').textContent =
                    'Crawl is finished. You can search now; no need to press Stop.';
            } else {
                document.getElementById('stopHint').textContent =
                    'Crawl is winding down. Wait for Queued = 0 and In Flight = 0 for a clean finish.';
            }
        } else {
            statusEl.textContent = 'IDLE';
            statusEl.style.color = '#d7dbe0';
            document.getElementById('stopHint').textContent =
                'Set your crawl options, then press Start Crawl. Nothing runs until you start it.';
        }
    } catch (error) {
        console.error('Error fetching stats:', error);
    }
}

async function performSearch() {
    const query = document.getElementById('query').value.trim();
    if (!query) {
        alert('Please enter a search query');
        return;
    }

    try {
        const response = await fetch(`/api/search?q=${encodeURIComponent(query)}`);
        const data = await response.json();

        const resultsSection = document.getElementById('resultsSection');
        const resultsTitle = document.getElementById('resultsTitle');
        const resultsList = document.getElementById('results');

        resultsTitle.textContent = `Results for "${query}" (${data.count})`;

        if (data.results.length === 0) {
            resultsList.innerHTML = '<div class="no-results">No results found</div>';
        } else {
            resultsList.innerHTML = data.results.map((result) => `
                <div class="result-item">
                    <div class="result-session">Session #${result.session_id} · ${escapeHtml(result.seed_url)} · ${escapeHtml(result.session_status)}</div>
                    <a class="result-url" href="${escapeAttribute(result.url)}" target="_blank" rel="noreferrer">${escapeHtml(result.url)}</a>
                    ${result.snippet ? `<div class="result-snippet">"${escapeHtml(result.snippet)}"</div>` : ''}
                    <div class="result-meta">
                        <span>Source: ${escapeHtml(result.source_url || 'seed')}</span>
                        <span>Depth: ${result.depth}</span>
                        <span>Score: ${result.score.toFixed(0)}</span>
                    </div>
                </div>
            `).join('');
        }

        resultsSection.style.display = 'block';
        document.getElementById('pagesSection').style.display = 'none';
    } catch (error) {
        console.error('Error performing search:', error);
        alert(`Search failed: ${error.message}`);
    }
}

async function togglePages() {
    const pagesSection = document.getElementById('pagesSection');

    if (pagesSection.style.display === 'none') {
        try {
            const response = await fetch('/api/pages');
            const data = await response.json();
            const pagesList = document.getElementById('pages-list');

            if (data.pages.length === 0) {
                pagesList.innerHTML = '<div class="no-results">No pages crawled yet</div>';
            } else {
                pagesList.innerHTML = data.pages.map((page) => `
                    <div class="page-item">
                        <div class="result-session">Session #${page.session_id} · ${escapeHtml(page.seed_url)} · ${escapeHtml(page.session_status)}</div>
                        <a class="page-item-url" href="${escapeAttribute(page.url)}" target="_blank" rel="noreferrer">${escapeHtml(page.url)}</a>
                        <div class="page-item-meta">
                            ${page.title ? `<strong>${escapeHtml(page.title)}</strong> · ` : ''}
                            Depth: ${page.depth} · Via: ${escapeHtml(page.source_url || 'seed')}
                        </div>
                    </div>
                `).join('');
            }

            pagesSection.style.display = 'block';
            document.getElementById('resultsSection').style.display = 'none';
        } catch (error) {
            console.error('Error fetching pages:', error);
            alert(`Failed to fetch pages: ${error.message}`);
        }
    } else {
        pagesSection.style.display = 'none';
    }
}

async function loadSessions() {
    try {
        const response = await fetch('/api/sessions');
        const data = await response.json();
        const sessionList = document.getElementById('sessionList');

        if (!data.sessions.length) {
            sessionList.innerHTML = '<div class="no-results">No crawl sessions yet</div>';
            return;
        }

        sessionList.innerHTML = data.sessions.map((session) => `
            <div class="session-card ${escapeHtml(session.status)}">
                <div class="session-top">
                    <span class="session-id">Session #${session.session_id}</span>
                    <span class="session-status">${escapeHtml(session.status)}</span>
                </div>
                <div class="session-seed">${escapeHtml(session.seed_url)}</div>
                <div class="session-meta">
                    <span>${session.pages} pages</span>
                    <span>${session.tokens} tokens</span>
                </div>
            </div>
        `).join('');
    } catch (error) {
        console.error('Error loading sessions:', error);
    }
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function escapeAttribute(text) {
    return String(text).replace(/"/g, '&quot;');
}

document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('query').addEventListener('keypress', (event) => {
        if (event.key === 'Enter') {
            performSearch();
        }
    });

    document.getElementById('seedUrl').addEventListener('keypress', (event) => {
        if (event.key === 'Enter') {
            startCrawl();
        }
    });

    updateStats();
    loadSessions();
    setInterval(updateStats, 500);
    setInterval(loadSessions, 2000);
});
