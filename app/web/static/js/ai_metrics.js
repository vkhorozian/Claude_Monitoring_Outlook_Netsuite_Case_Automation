async function loadMetrics() {
  const period = document.getElementById('metrics-period').value;
  const res = await fetch('/api/ai/metrics?period=' + encodeURIComponent(period));
  if (!res.ok) {
    document.getElementById('metrics-note').textContent = 'Failed to load metrics (' + res.status + ')';
    return;
  }
  const data = await res.json();
  document.getElementById('metrics-note').textContent = data.estimated_note || '';
  const cards = document.getElementById('metrics-cards');
  const rows = [
    ['Requests', data.total_requests],
    ['Successful', data.successful],
    ['Failed', data.failed],
    ['Retries', data.retries],
    ['Input tokens', data.input_tokens],
    ['Output tokens', data.output_tokens],
    ['Total tokens', data.total_tokens],
    ['Est. cost USD', (data.estimated_cost_usd || 0).toFixed(4)],
    ['Avg cost/req', (data.avg_cost_per_request || 0).toFixed(4)],
    ['Avg tokens/req', Math.round(data.avg_tokens_per_request || 0)],
    ['Avg duration ms', Math.round(data.avg_duration_ms || 0)],
    ['Prompt failure rate', ((data.error_rate || 0) * 100).toFixed(1) + '%'],
  ];
  cards.innerHTML = rows.map(([k, v]) =>
    `<div class="stat-card"><div class="stat-label">${k}</div><div class="stat-value">${v}</div></div>`
  ).join('');
  document.getElementById('metrics-by-model').textContent = JSON.stringify(data.by_model || [], null, 2);

  const series = data.series || [];
  const ctx = document.getElementById('metrics-chart');
  if (!ctx) return;
  if (window._metricsChart) window._metricsChart.destroy();
  const tickColor = '#c5c9d0';
  const gridColor = 'rgba(243, 244, 246, 0.12)';
  window._metricsChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels: series.map(s => s.day),
      datasets: [
        {
          label: 'Est. cost USD',
          data: series.map(s => s.cost),
          yAxisID: 'y',
          borderColor: '#f97316',
          backgroundColor: 'rgba(249, 115, 22, 0.18)',
          pointBackgroundColor: '#f97316',
          tension: 0.25,
        },
        {
          label: 'Tokens',
          data: series.map(s => s.tokens),
          yAxisID: 'y1',
          borderColor: '#38bdf8',
          backgroundColor: 'rgba(56, 189, 248, 0.15)',
          pointBackgroundColor: '#38bdf8',
          tension: 0.25,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: true,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: {
          labels: {
            color: tickColor,
            font: { family: '"Outfit", "Segoe UI", sans-serif', size: 13, weight: '600' },
            padding: 14,
          },
        },
        tooltip: {
          titleColor: '#f3f4f6',
          bodyColor: '#e5e7eb',
          backgroundColor: 'rgba(20, 21, 24, 0.92)',
          borderColor: 'rgba(107, 115, 125, 0.65)',
          borderWidth: 1,
        },
      },
      scales: {
        x: {
          ticks: {
            color: tickColor,
            font: { family: '"Outfit", "Segoe UI", sans-serif', size: 12 },
            maxRotation: 45,
            minRotation: 0,
          },
          grid: { color: gridColor },
          border: { color: 'rgba(107, 115, 125, 0.55)' },
        },
        y: {
          type: 'linear',
          position: 'left',
          title: {
            display: true,
            text: 'Est. cost (USD)',
            color: tickColor,
            font: { family: '"Outfit", "Segoe UI", sans-serif', size: 12, weight: '600' },
          },
          ticks: {
            color: tickColor,
            font: { family: '"Outfit", "Segoe UI", sans-serif', size: 12 },
          },
          grid: { color: gridColor },
          border: { color: 'rgba(107, 115, 125, 0.55)' },
        },
        y1: {
          type: 'linear',
          position: 'right',
          title: {
            display: true,
            text: 'Tokens',
            color: tickColor,
            font: { family: '"Outfit", "Segoe UI", sans-serif', size: 12, weight: '600' },
          },
          ticks: {
            color: tickColor,
            font: { family: '"Outfit", "Segoe UI", sans-serif', size: 12 },
          },
          grid: { drawOnChartArea: false },
          border: { color: 'rgba(107, 115, 125, 0.55)' },
        },
      },
    },
  });
}

document.getElementById('metrics-refresh').addEventListener('click', loadMetrics);
document.getElementById('metrics-period').addEventListener('change', loadMetrics);
document.getElementById('metrics-clear').addEventListener('click', async () => {
  if (!confirm('Clear AI usage logs? Emails and NetSuite case links are kept.')) return;
  const res = await fetch('/api/ai/metrics/clear', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ confirm: 'DELETE' }),
  });
  alert(res.ok ? 'Cleared' : 'Failed');
  loadMetrics();
});
loadMetrics();
