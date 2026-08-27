const emailId = location.pathname.split('/')[2];

function formatProjectLabel(item) {
  const name = item.name || ('Project ' + item.id);
  const customer = item.customerName ? ' · ' + item.customerName : '';
  return name + customer + ' (ID ' + item.id + ')';
}

function formatCustomerLabel(item) {
  const name = item.name || ('Customer ' + item.id);
  return name + ' (ID ' + item.id + ')';
}

function setLookupHint(hintId, message) {
  const hint = document.getElementById(hintId);
  if (hint) hint.textContent = message;
}

function applyProjectSelection(item) {
  if (!item) return;
  const projectInput = document.querySelector('[name="ns_project_id"]');
  if (projectInput && item.id) projectInput.value = String(item.id);
  const customerInput = document.querySelector('[name="ns_customer_id"]');
  if (customerInput && item.customerId) {
    customerInput.value = String(item.customerId);
  }
}

function populateLookupSelect(selectId, hintId, items, idField, formatLabel, onSelect) {
  const select = document.getElementById(selectId);
  if (!select) return;

  select.innerHTML = '';
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = items.length ? '— Select from results —' : '— No matches —';
  select.appendChild(placeholder);

  items.forEach((item) => {
    if (!item || !item.id) return;
    const opt = document.createElement('option');
    opt.value = String(item.id);
    opt.textContent = formatLabel(item);
    opt._lookupItem = item;
    select.appendChild(opt);
  });

  select.disabled = items.length === 0;
  const idInput = document.querySelector('[name="' + idField + '"]');

  if (items.length === 0) {
    setLookupHint(hintId, 'No matches. Try a different search term.');
  } else if (items.length === 1) {
    select.value = String(items[0].id);
    if (idInput) idInput.value = String(items[0].id);
    if (onSelect) onSelect(items[0]);
    setLookupHint(hintId, '1 match found — ID filled automatically. Change selection if needed.');
  } else {
    setLookupHint(hintId, items.length + ' matches — pick one from the list.');
  }
}

function bindLookupSelect(selectId, idField, onSelect) {
  const select = document.getElementById(selectId);
  if (!select) return;
  select.addEventListener('change', () => {
    const idInput = document.querySelector('[name="' + idField + '"]');
    if (idInput) idInput.value = select.value || '';
    if (onSelect) {
      const idx = select.selectedIndex;
      const item = select.options[idx]?._lookupItem;
      if (item) onSelect(item);
    }
  });
}

async function runLookup(kind, q, selectId, hintId, idField, formatLabel, onSelect) {
  setLookupHint(hintId, 'Searching…');
  const select = document.getElementById(selectId);
  if (select) {
    select.disabled = true;
    select.innerHTML = '<option value="">Searching…</option>';
  }

  const res = await fetch('/api/resolve/lookups/' + kind + '?q=' + encodeURIComponent(q || ''));
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (select) {
      select.innerHTML = '<option value="">— Lookup failed —</option>';
      select.disabled = true;
    }
    setLookupHint(hintId, data.detail || 'Lookup failed. Check NetSuite connection.');
    return;
  }

  const items = Array.isArray(data.items) ? data.items : [];
  populateLookupSelect(selectId, hintId, items, idField, formatLabel, onSelect);
}

function showResolveStatus(message, type) {
  const el = document.getElementById('resolve-result');
  if (!el) return;
  el.textContent = message;
  el.className = 'resolve-status' + (type ? ' resolve-status--' + type : '');
}

function formatResolveResponse(data, createCase) {
  if (createCase && data.case) {
    const num = data.case.netsuite_case_number || data.case.caseNumber;
    if (num) {
      return 'NetSuite case created: ' + num + '. Redirecting to email…';
    }
    return 'Case creation finished. Redirecting to email…';
  }
  if (data.ready_for_netsuite) {
    return 'Saved. Project linked — ready to create a NetSuite case.';
  }
  return 'Saved. Add a project ID to mark this request ready for NetSuite.';
}

bindLookupSelect('project-results', 'ns_project_id', applyProjectSelection);
bindLookupSelect('customer-results', 'ns_customer_id');

document.querySelectorAll('[data-lookup]').forEach((btn) => {
  btn.addEventListener('click', () => {
    const kind = btn.getAttribute('data-lookup');
    if (kind === 'projects') {
      runLookup(
        'projects',
        document.getElementById('project-q').value,
        'project-results',
        'project-results-hint',
        'ns_project_id',
        formatProjectLabel,
        applyProjectSelection
      );
    } else if (kind === 'customers') {
      runLookup(
        'customers',
        document.getElementById('customer-q').value,
        'customer-results',
        'customer-results-hint',
        'ns_customer_id',
        formatCustomerLabel
      );
    }
  });
});

document.getElementById('resolve-form')?.addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const form = ev.target;
  const action = ev.submitter?.value || 'save';
  const fd = new FormData(form);
  const payload = Object.fromEntries(fd.entries());
  payload.mark_ready = true;
  payload.create_case = action === 'create';

  showResolveStatus('Saving…', 'pending');
  const res = await fetch('/api/emails/' + encodeURIComponent(emailId) + '/resolve', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));

  if (!res.ok) {
    showResolveStatus(data.detail || 'Save failed. Check required fields and try again.', 'error');
    return;
  }

  showResolveStatus(formatResolveResponse(data, payload.create_case), 'success');
  if (res.ok && payload.create_case) {
    setTimeout(() => { location.href = '/emails/' + encodeURIComponent(emailId); }, 1200);
  }
});

// Pre-fill search boxes from AI hints when empty
(function prefillSearchHints() {
  const hints = document.querySelector('#resolve-form > p.muted');
  if (!hints) return;
  const text = hints.textContent || '';
  const projectMatch = text.match(/project=([^,]+)/);
  const customerMatch = text.match(/customer=([^,]+)/);
  const projectQ = document.getElementById('project-q');
  const customerQ = document.getElementById('customer-q');
  if (projectQ && !projectQ.value && projectMatch) {
    const hint = projectMatch[1].trim();
    if (hint && hint !== '—') projectQ.value = hint.split(' - ')[0].trim();
  }
  if (customerQ && !customerQ.value && customerMatch) {
    const hint = customerMatch[1].trim();
    if (hint && hint !== '—') customerQ.value = hint;
  }
})();
