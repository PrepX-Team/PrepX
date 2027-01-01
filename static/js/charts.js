(() => {
    'use strict';
    // Server-rendered tables remain open if the library or canvas is unavailable.
    if (!window.Chart) return;
    const charts = JSON.parse(document.getElementById('portal-chart-data').textContent);
    const instances = [];
    const colors = () => {
        const theme = getComputedStyle(document.documentElement);
        const read = key => theme.getPropertyValue('--plot-' + key).trim();
        return {text: read('text'), grid: read('grid'), gold: read('gold'), green: read('green')};
    };

    function draw(canvas) {
        const data = charts[canvas.dataset.chart];
        const line = data.kind === 'line';
        const horizontal = data.kind === 'horizontal';
        const distribution = data.kind === 'distribution';
        const entries = data.points;
        const labels = entries.map(p => p.label);
        const colorset = colors();
        const accent = line || distribution ? colorset.gold : colorset.green;
        const area = canvas.parentElement;
        const scroll = area.parentElement;
        const table = scroll.nextElementSibling;
        if (horizontal) area.style.height = Math.max(250, entries.length * 42) + 'px';
        if (data.kind === 'bar') area.style.minWidth = entries.length * 31 + 'px';
        const values = {
            min: 0, max: data.maximum, border: {display: false},
            grid: {color: colorset.grid}, ticks: {
                color: colorset.text, precision: 0, maxTicksLimit: 6,
                callback: value => data.unit === '%' ? value + '%' : value,
            },
        };
        const categories = {
            grid: {display: false}, border: {display: false},
            ticks: {
                color: colorset.text, maxRotation: distribution ? 42 : 0,
                autoSkip: line, maxTicksLimit: line ? 6 : undefined,
                callback: index => {
                    const text = labels[index];
                    const limit = area.clientWidth < 390 ? 14 : 26;
                    return horizontal && text.length > limit ? text.slice(0, limit - 1) + '…' : text;
                },
            },
        };
        const firstRender = scroll.hidden;
        scroll.hidden = false;
        try {
            const chart = new Chart(canvas, {
                type: line ? 'line' : 'bar',
                data: {labels, datasets: [{
                    data: entries.map(p => p.value),
                    backgroundColor: line ? accent + '22' : accent,
                    borderColor: accent, borderWidth: line ? 3 : 0,
                    pointBackgroundColor: accent, pointRadius: 4, pointHoverRadius: 6,
                    clip: 6, fill: line, tension: 0.27, cubicInterpolationMode: 'monotone',
                    borderRadius: 6, maxBarThickness: horizontal ? 20 : 44,
                }]},
                options: {
                    responsive: true, maintainAspectRatio: false, animation: false,
                    layout: {padding: {top: 6, right: 6}},
                    indexAxis: horizontal ? 'y' : 'x',
                    interaction: {mode: 'index', intersect: false, axis: horizontal ? 'y' : 'x'},
                    scales: horizontal ? {x: values, y: categories} : {x: categories, y: values},
                    plugins: {
                        legend: {display: false},
                        tooltip: {callbacks: {
                            label: ctx => ctx.raw + (data.unit === '%' ? '%' : ' ' + data.unit),
                            afterLabel: ctx => entries[ctx.dataIndex].detail || '',
                        }},
                    },
                },
            });
            if (!chart.ctx) throw new Error('Canvas unavailable');
            instances.push(chart);
            if (firstRender) table.open = false;
        } catch {
            scroll.hidden = true;
            table.open = true;
        }
    }

    document.querySelectorAll('canvas[data-chart]').forEach(draw);
    document.addEventListener('prepx:theme', () => {
        for (const chart of instances) chart.destroy();
        instances.length = 0;
        document.querySelectorAll('canvas[data-chart]').forEach(draw);
    });
})();
