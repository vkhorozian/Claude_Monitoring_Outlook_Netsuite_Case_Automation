async function jsonFetch(url, opts) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}

function escapeHtml(value) {
  return String(value == null ? '' : value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function setNsStatus(el, message, type) {
  if (!el) return;
  el.className = 'ns-result' + (type ? ' ns-result--' + type : '');
  el.innerHTML = '<p class="ns-result-message">' + escapeHtml(message) + '</p>';
}

function renderConnectionHtml(data) {
  const sandbox = data.sandbox ? 'Sandbox' : 'Production';
  const rows = [
    ['Status', data.ok ? 'Connected' : 'Failed'],
    ['Account', data.account_masked || '—'],
    ['Environment', sandbox],
    ['Cases found', data.total_cases != null ? String(data.total_cases) : '—'],
    ['Round-trip', data.duration_ms != null ? data.duration_ms + ' ms' : '—'],
  ];
  return (
    '<p class="ns-result-message">Connection OK — credentials stayed masked.</p>' +
    '<dl class="ns-kv">' +
    rows.map(([k, v]) =>
      '<div class="ns-kv-row"><dt>' + escapeHtml(k) + '</dt><dd>' + escapeHtml(v) + '</dd></div>'
    ).join('') +
    '</dl>'
  );
}

function renderItemsTable(kind, items) {
  if (!items.length) {
    return '<p class="muted">No matches.</p>';
  }

  if (kind === 'projects') {
    return (
      '<div class="ns-table-wrap"><table class="data-table ns-table">' +
      '<thead><tr><th>Project</th><th>Customer</th><th>ID</th></tr></thead><tbody>' +
      items.map((item) =>
        '<tr>' +
        '<td>' + escapeHtml(item.name || '—') + '</td>' +
        '<td>' + escapeHtml(item.customerName || '—') + '</td>' +
        '<td class="mono">' + escapeHtml(item.id || '') + '</td>' +
        '</tr>'
      ).join('') +
      '</tbody></table></div>'
    );
  }

  if (kind === 'customers') {
    return (
      '<div class="ns-table-wrap"><table class="data-table ns-table">' +
      '<thead><tr><th>Customer</th><th>ID</th></tr></thead><tbody>' +
      items.map((item) =>
        '<tr>' +
        '<td>' + escapeHtml(item.name || '—') + '</td>' +
        '<td class="mono">' + escapeHtml(item.id || '') + '</td>' +
        '</tr>'
      ).join('') +
      '</tbody></table></div>'
    );
  }

  if (kind === 'contacts') {
    return (
      '<div class="ns-table-wrap"><table class="data-table ns-table">' +
      '<thead><tr><th>Contact</th><th>Email</th><th>Phone</th><th>ID</th></tr></thead><tbody>' +
      items.map((item) =>
        '<tr>' +
        '<td>' + escapeHtml(item.name || '—') + '</td>' +
        '<td>' + escapeHtml(item.email || '—') + '</td>' +
        '<td>' + escapeHtml(item.phone || '—') + '</td>' +
        '<td class="mono">' + escapeHtml(item.id || '') + '</td>' +
        '</tr>'
      ).join('') +
      '</tbody></table></div>'
    );
  }

  return '<pre class="code-block">' + escapeHtml(JSON.stringify(items, null, 2)) + '</pre>';
}

function renderOptions(groups) {
  const order = ['priorities', 'caseTypes', 'categories', 'technicians', 'statuses', 'timeZones'];
  const labels = {
    priorities: 'Priorities',
    caseTypes: 'Case types',
    categories: 'Categories',
    technicians: 'Assigned / technicians',
    statuses: 'Statuses',
    timeZones: 'Time zones',
  };
  const keys = order.filter((k) => Array.isArray(groups[k]));
  Object.keys(groups || {}).forEach((k) => {
    if (!keys.includes(k) && Array.isArray(groups[k])) keys.push(k);
  });

  if (!keys.length) {
    return '<p class="muted">No option lists returned.</p>';
  }

  return keys.map((key) => {
    const list = groups[key] || [];
    return (
      '<section class="ns-option-group">' +
      '<h3>' + escapeHtml(labels[key] || key) +
      ' <span class="muted">(' + list.length + ')</span></h3>' +
      '<ul class="ns-option-list">' +
      list.map((opt) =>
        '<li><span>' + escapeHtml(opt.name || '—') + '</span>' +
        '<span class="mono muted">ID ' + escapeHtml(opt.id || '') + '</span></li>'
      ).join('') +
      '</ul></section>'
    );
  }).join('');
}

function renderLookupHtml(kind, data) {
  const payload = data.items != null ? data.items : data;
  const duration = data.duration_ms != null ? ' · ' + data.duration_ms + ' ms' : '';

  if (kind === 'options') {
    const groups = payload && typeof payload === 'object' && !Array.isArray(payload)
      ? payload
      : {};
    return (
      '<p class="ns-result-message">Option lists loaded' + escapeHtml(duration) + '</p>' +
      renderOptions(groups)
    );
  }

  const items = Array.isArray(payload) ? payload : [];
  const count = items.length;
  return (
    '<p class="ns-result-message">' + count + ' ' + escapeHtml(kind) +
    (count === 1 ? ' match' : ' matches') + escapeHtml(duration) + '</p>' +
    renderItemsTable(kind, items)
  );
}

document.getElementById('ns-test-connection').addEventListener('click', async () => {
  const el = document.getElementById('ns-connection-result');
  setNsStatus(el, 'Testing connection…', 'pending');
  try {
    const data = await jsonFetch('/api/netsuite/connection');
    el.className = 'ns-result ns-result--success';
    el.innerHTML = renderConnectionHtml(data);
  } catch (e) {
    setNsStatus(el, String(e.message || e), 'error');
  }
});

document.getElementById('ns-lookup-run').addEventListener('click', async () => {
  const kind = document.getElementById('ns-lookup-kind').value;
  const q = document.getElementById('ns-lookup-q').value;
  const el = document.getElementById('ns-lookup-result');
  setNsStatus(el, 'Running lookup…', 'pending');
  try {
    let url = '/api/netsuite/lookups/' + kind + '?q=' + encodeURIComponent(q);
    // Contacts need a customer or project id — keep simple q path; API may error with guidance
    const data = await jsonFetch(url);
    el.className = 'ns-result ns-result--success';
    el.innerHTML = renderLookupHtml(kind, data);
  } catch (e) {
    setNsStatus(el, String(e.message || e), 'error');
  }
});

document.getElementById('ns-create-run').addEventListener('click', async () => {
  if (!confirm('Create a real NetSuite sandbox case?')) return;
  const el = document.getElementById('ns-create-result');
  el.textContent = 'Creating…';
  try {
    const payload = JSON.parse(document.getElementById('ns-create-json').value);
    el.textContent = JSON.stringify(
      await jsonFetch('/api/netsuite/cases/test-create', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }),
      null,
      2,
    );
  } catch (e) {
    el.textContent = String(e);
  }
});

async function refreshOps() {
  const el = document.getElementById('ns-ops-list');
  try {
    el.textContent = JSON.stringify(await jsonFetch('/api/netsuite/ops?limit=40'), null, 2);
  } catch (e) {
    el.textContent = String(e);
  }
}
document.getElementById('ns-ops-refresh').addEventListener('click', refreshOps);
document.getElementById('ns-ops-clear').addEventListener('click', async () => {
  if (!confirm('Clear NetSuite diagnostic logs only?')) return;
  await jsonFetch('/api/netsuite/ops/clear', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ confirm: 'DELETE' }),
  });
  refreshOps();
});
refreshOps();
