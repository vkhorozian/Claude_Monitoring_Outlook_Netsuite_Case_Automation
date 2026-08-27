(function () {
    var filtersToggle = document.getElementById("emails-filters-toggle");
    var filtersBody = document.getElementById("emails-filters-panel-body");
    if (filtersToggle && filtersBody) {
        var storageKey = "emailsFiltersOpen";
        var filtersForcedOpen = filtersToggle.classList.contains("is-open");
        if (!filtersForcedOpen) {
            try {
                if (localStorage.getItem(storageKey) === "1") {
                    filtersToggle.classList.add("is-open");
                    filtersBody.classList.add("is-open");
                    filtersBody.hidden = false;
                    filtersToggle.setAttribute("aria-expanded", "true");
                }
            } catch (e) {}
        }
        filtersToggle.addEventListener("click", function () {
            var open = !filtersBody.classList.contains("is-open");
            filtersToggle.classList.toggle("is-open", open);
            filtersBody.classList.toggle("is-open", open);
            filtersBody.hidden = !open;
            filtersToggle.setAttribute("aria-expanded", open ? "true" : "false");
            try {
                localStorage.setItem(storageKey, open ? "1" : "0");
            } catch (e) {}
        });
    }

    var table = document.getElementById("emails-table");
    if (!table) {
        return;
    }

    var tablePanel = document.getElementById("emails-table-panel");
    var undoSeconds = 120;
    var confirmDelete = true;
    var selectionDockEnabled = true;
    if (tablePanel) {
        undoSeconds = Math.max(15, Math.min(600, parseInt(tablePanel.getAttribute("data-undo-seconds") || "120", 10) || 120));
        confirmDelete = tablePanel.getAttribute("data-confirm-delete") !== "false";
        selectionDockEnabled = tablePanel.getAttribute("data-selection-dock") !== "false";
    }

    var selectAll = document.getElementById("select-all-emails");
    var deleteBtn = document.getElementById("delete-selected-btn");
    var analyzeSelectedBtn = document.getElementById("analyze-selected-btn");
    var clearSelectionBtn = document.getElementById("clear-selection-btn");
    var analyzeDockBtn = document.getElementById("analyze-selected-dock-btn");
    var clearDockBtn = document.getElementById("clear-selection-dock-btn");
    var jumpToRemoveBtn = document.getElementById("jump-to-remove-dock-btn");
    var selectionDock = document.getElementById("emails-selection-dock");
    var tableHeader = document.querySelector(".emails-table-header");
    var selectedCountEl = document.getElementById("selected-count");
    var dockSelectedCountEl = document.getElementById("dock-selected-count");
    var statusEl = document.getElementById("emails-delete-status");
    var headerInView = true;
    var bulkAnalyzeInFlight = false;
    var analysisPollTimer = null;
    var ANALYSIS_POLL_MS = 4000;
    var ANALYSIS_POLL_MAX_ATTEMPTS = 45;
    var ACTIVE_AI_STATUSES = { pending: true, processing: true };

    function stopAnalysisWatch() {
        if (analysisPollTimer) {
            clearTimeout(analysisPollTimer);
            analysisPollTimer = null;
        }
    }

    function isAnalysisTerminal(result) {
        if (!result || !result.ok || !result.data) {
            return true;
        }
        var status = result.data.processing_status;
        return !status || !ACTIVE_AI_STATUSES[status];
    }

    function fetchAnalysisStatus(emailId) {
        return fetch("/api/emails/" + encodeURIComponent(emailId) + "/analysis")
            .then(function (response) {
                return response.json().then(function (data) {
                    return { ok: response.ok, data: data };
                }).catch(function () {
                    return { ok: response.ok, data: null };
                });
            })
            .catch(function () {
                return { ok: false, data: null };
            });
    }

    function watchAnalysisCompletion(ids) {
        var unique = [];
        var seen = {};
        (ids || []).forEach(function (id) {
            if (!id || seen[id]) {
                return;
            }
            seen[id] = true;
            unique.push(id);
        });
        if (!unique.length) {
            return;
        }

        stopAnalysisWatch();
        var attempts = 0;
        setStatus("Waiting for AI…", null);

        function tick() {
            attempts += 1;
            Promise.all(unique.map(fetchAnalysisStatus)).then(function (results) {
                var allDone = results.every(isAnalysisTerminal);
                if (allDone) {
                    stopAnalysisWatch();
                    setStatus("AI finished — refreshing…", "success");
                    window.location.reload();
                    return;
                }
                if (attempts >= ANALYSIS_POLL_MAX_ATTEMPTS) {
                    stopAnalysisWatch();
                    setStatus("Still waiting for AI — refresh the page when ready.", null);
                    return;
                }
                setStatus("Waiting for AI… (" + attempts + ")", null);
                analysisPollTimer = setTimeout(tick, ANALYSIS_POLL_MS);
            });
        }

        analysisPollTimer = setTimeout(tick, ANALYSIS_POLL_MS);
    }

    function rowCheckboxes() {
        return Array.prototype.slice.call(table.querySelectorAll(".email-select"));
    }

    function selectedIds() {
        return rowCheckboxes()
            .filter(function (cb) { return cb.checked; })
            .map(function (cb) { return cb.value; });
    }

    function updateSelectionDock() {
        if (!selectionDock) {
            return;
        }
        var count = selectedIds().length;
        var show = selectionDockEnabled && count > 0 && !headerInView;
        selectionDock.hidden = !show;
        selectionDock.classList.toggle("is-visible", show);
    }

    function updateSelectionUi() {
        var ids = selectedIds();
        var count = ids.length;
        if (selectedCountEl) {
            selectedCountEl.textContent = String(count);
        }
        if (dockSelectedCountEl) {
            dockSelectedCountEl.textContent = String(count);
        }
        if (deleteBtn) {
            deleteBtn.disabled = count === 0;
        }
        if (analyzeSelectedBtn) {
            analyzeSelectedBtn.disabled = count === 0;
        }
        if (clearSelectionBtn) {
            clearSelectionBtn.hidden = count === 0;
        }
        if (analyzeDockBtn) {
            analyzeDockBtn.disabled = count === 0;
        }
        if (selectAll) {
            var boxes = rowCheckboxes();
            if (!boxes.length) {
                selectAll.checked = false;
                selectAll.indeterminate = false;
            } else {
                selectAll.checked = count === boxes.length;
                selectAll.indeterminate = count > 0 && count < boxes.length;
            }
        }
        updateSelectionDock();
    }

    function setStatus(text, kind) {
        if (!statusEl) {
            return;
        }
        statusEl.textContent = text;
        statusEl.className = "settings-status" + (kind ? " is-" + kind : "");
    }

    function markRowQueued(emailId) {
        var row = table.querySelector('tr[data-email-id="' + emailId + '"]');
        if (!row) {
            return;
        }
        var actions = row.querySelector(".email-row-actions");
        if (actions) {
            var btn = actions.querySelector(".email-analyze-btn");
            var slot = actions.querySelector(".email-analyze-slot");
            if (btn) {
                var muted = document.createElement("span");
                muted.className = "email-analyze-slot is-muted";
                muted.textContent = "Queued";
                btn.replaceWith(muted);
            } else if (slot) {
                slot.textContent = "Queued";
                slot.className = "email-analyze-slot is-muted";
            }
        }
        var badge = row.querySelector(".badge[class*='badge-ai-']");
        if (badge) {
            badge.className = "badge badge-ai-pending";
            badge.textContent = "Queued";
        }
    }

    function queueAnalyze(emailId) {
        return fetch("/api/emails/" + emailId + "/analyze", { method: "POST" })
            .then(function (response) {
                return response.json().then(function (data) {
                    return { ok: response.ok, data: data };
                });
            });
    }

    function setAnalyzeBusy(busy) {
        if (analyzeSelectedBtn) {
            analyzeSelectedBtn.disabled = busy || selectedIds().length === 0;
        }
        if (analyzeDockBtn) {
            analyzeDockBtn.disabled = busy || selectedIds().length === 0;
            analyzeDockBtn.textContent = busy ? "Queuing…" : "Analyze selected";
        }
        if (analyzeSelectedBtn && !busy) {
            analyzeSelectedBtn.textContent = "Analyze selected";
        } else if (analyzeSelectedBtn && busy) {
            analyzeSelectedBtn.textContent = "Queuing…";
        }
    }

    function runBulkAnalyze() {
        if (bulkAnalyzeInFlight) {
            return;
        }
        var ids = selectedIds();
        if (!ids.length) {
            return;
        }
        bulkAnalyzeInFlight = true;
        setAnalyzeBusy(true);
        // Clear immediately so the dock closes and Analyze can't be clicked again.
        clearSelection();
        setStatus("Queuing…", null);

        fetch("/api/emails/analyze", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email_ids: ids }),
        })
            .then(function (response) {
                return response.json().then(function (data) {
                    return { ok: response.ok, data: data };
                });
            })
            .then(function (result) {
                if (!result.ok) {
                    var detail = result.data && result.data.detail;
                    throw new Error(typeof detail === "string" ? detail : "Bulk analyze failed");
                }
                var queuedIds = result.data.queued_ids || [];
                queuedIds.forEach(markRowQueued);
                setStatus(result.data.message || "Done.", "success");
                watchAnalysisCompletion(queuedIds);
            })
            .catch(function (err) {
                setStatus(err.message, "error");
            })
            .finally(function () {
                bulkAnalyzeInFlight = false;
                setAnalyzeBusy(false);
                updateSelectionUi();
            });
    }

    if (tableHeader && "IntersectionObserver" in window) {
        var observer = new IntersectionObserver(
            function (entries) {
                entries.forEach(function (entry) {
                    headerInView = entry.isIntersecting;
                    updateSelectionDock();
                });
            },
            { root: null, threshold: 0, rootMargin: "-8px 0px 0px 0px" }
        );
        observer.observe(tableHeader);
    }

    table.addEventListener("change", function (event) {
        var target = event.target;
        if (!target || target.classList.contains("email-select")) {
            updateSelectionUi();
        }
    });

    table.addEventListener("click", function (event) {
        var btn = event.target.closest(".email-analyze-btn");
        if (!btn || !table.contains(btn)) {
            return;
        }
        var emailId = btn.getAttribute("data-email-id");
        if (!emailId) {
            return;
        }
        btn.disabled = true;
        btn.textContent = "Queuing…";
        queueAnalyze(emailId)
            .then(function (result) {
                if (!result.ok) {
                    var detail = result.data && result.data.detail;
                    throw new Error(typeof detail === "string" ? detail : "Analyze failed");
                }
                markRowQueued(emailId);
                setStatus(result.data.message || "Queued.", "success");
                watchAnalysisCompletion([emailId]);
            })
            .catch(function (err) {
                btn.disabled = false;
                btn.textContent = "Analyze";
                setStatus(err.message, "error");
            });
    });

    if (selectAll) {
        selectAll.addEventListener("change", function () {
            var checked = selectAll.checked;
            rowCheckboxes().forEach(function (cb) {
                cb.checked = checked;
            });
            updateSelectionUi();
        });
    }

    function clearSelection() {
        rowCheckboxes().forEach(function (cb) {
            cb.checked = false;
        });
        if (selectAll) {
            selectAll.checked = false;
            selectAll.indeterminate = false;
        }
        updateSelectionUi();
    }

    if (analyzeSelectedBtn) {
        analyzeSelectedBtn.addEventListener("click", runBulkAnalyze);
    }
    if (analyzeDockBtn) {
        analyzeDockBtn.addEventListener("click", runBulkAnalyze);
    }
    if (clearSelectionBtn) {
        clearSelectionBtn.addEventListener("click", clearSelection);
    }
    if (clearDockBtn) {
        clearDockBtn.addEventListener("click", clearSelection);
    }

    var undoToast = document.getElementById("emails-undo-toast");
    var undoToastMessage = document.getElementById("emails-undo-toast-message");
    var undoToastTimer = document.getElementById("emails-undo-toast-timer");
    var undoBtn = document.getElementById("emails-undo-btn");
    var pendingUndoIds = null;
    var undoExpireTimer = null;
    var undoCountdownTimer = null;
    var undoExpiresAt = 0;

    function clearUndoTimers() {
        if (undoExpireTimer) {
            window.clearTimeout(undoExpireTimer);
            undoExpireTimer = null;
        }
        if (undoCountdownTimer) {
            window.clearInterval(undoCountdownTimer);
            undoCountdownTimer = null;
        }
    }

    function hideUndoToast() {
        clearUndoTimers();
        pendingUndoIds = null;
        if (undoToast) {
            undoToast.hidden = true;
            undoToast.classList.remove("is-visible");
        }
    }

    function purgePendingUndo() {
        var ids = pendingUndoIds ? pendingUndoIds.slice() : [];
        hideUndoToast();
        if (!ids.length) {
            return;
        }
        fetch("/api/emails/purge-deleted", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ email_ids: ids }),
        }).catch(function () { /* best-effort permanent cleanup */ });
    }

    function updateUndoCountdown() {
        if (!undoToastTimer || !undoExpiresAt) {
            return;
        }
        var remaining = Math.max(0, Math.ceil((undoExpiresAt - Date.now()) / 1000));
        var mins = Math.floor(remaining / 60);
        var secs = remaining % 60;
        undoToastTimer.textContent = mins + ":" + (secs < 10 ? "0" : "") + secs;
        if (remaining <= 0) {
            purgePendingUndo();
        }
    }

    function showUndoToast(ids, message, expiresSeconds) {
        clearUndoTimers();
        pendingUndoIds = ids.slice();
        var seconds = expiresSeconds || 120;
        undoExpiresAt = Date.now() + seconds * 1000;
        if (undoToastMessage) {
            undoToastMessage.textContent = message || ("Removed " + ids.length + " email(s).");
        }
        if (undoToast) {
            undoToast.hidden = false;
            undoToast.classList.add("is-visible");
        }
        updateUndoCountdown();
        undoCountdownTimer = window.setInterval(updateUndoCountdown, 250);
        undoExpireTimer = window.setTimeout(purgePendingUndo, seconds * 1000);
    }

    function removeRowsFromTable(ids) {
        ids.forEach(function (emailId) {
            var row = table.querySelector('tr[data-email-id="' + emailId + '"]');
            if (row) {
                row.remove();
            }
        });
        var countEl = document.getElementById("emails-count");
        if (countEl) {
            var current = parseInt(countEl.textContent, 10);
            if (!isNaN(current)) {
                countEl.textContent = String(Math.max(0, current - ids.length));
            }
        }
        if (!table.querySelector("tbody tr[data-email-id]")) {
            var tbody = table.querySelector("tbody");
            if (tbody) {
                tbody.innerHTML = '<tr><td colspan="9" class="empty-state">No emails match your filters.</td></tr>';
            }
        }
        updateSelectionUi();
    }

    if (jumpToRemoveBtn && deleteBtn) {
        jumpToRemoveBtn.addEventListener("dblclick", function (event) {
            event.preventDefault();
            deleteBtn.scrollIntoView({ behavior: "smooth", block: "center" });
            deleteBtn.classList.add("is-jump-target");
            window.setTimeout(function () {
                deleteBtn.classList.remove("is-jump-target");
            }, 1400);
            try {
                deleteBtn.focus({ preventScroll: true });
            } catch (err) {
                deleteBtn.focus();
            }
        });
    }

    if (undoBtn) {
        undoBtn.addEventListener("click", function () {
            var ids = pendingUndoIds ? pendingUndoIds.slice() : [];
            if (!ids.length) {
                hideUndoToast();
                return;
            }
            undoBtn.disabled = true;
            undoBtn.textContent = "Restoring…";
            clearUndoTimers();
            fetch("/api/emails/undo-delete", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ email_ids: ids }),
            })
                .then(function (response) {
                    return response.json().then(function (data) {
                        return { ok: response.ok, data: data };
                    });
                })
                .then(function (result) {
                    if (!result.ok) {
                        var detail = result.data && result.data.detail;
                        throw new Error(typeof detail === "string" ? detail : "Undo failed");
                    }
                    window.location.reload();
                })
                .catch(function (err) {
                    setStatus(err.message, "error");
                    undoBtn.disabled = false;
                    undoBtn.textContent = "Undo";
                    showUndoToast(ids, "Remove still undoable.", Math.max(5, Math.ceil((undoExpiresAt - Date.now()) / 1000)));
                });
        });
    }

    if (deleteBtn) {
        deleteBtn.addEventListener("click", function () {
            var ids = selectedIds();
            if (!ids.length) {
                return;
            }
            var noun = ids.length === 1 ? "email" : "emails";
            if (confirmDelete) {
                if (!window.confirm(
                    "Are you sure you want to remove " + ids.length + " selected " + noun + " from the local database?\n\n" +
                    "You can Undo for a short time after. This does not delete mail in Outlook."
                )) {
                    return;
                }
            }

            if (pendingUndoIds && pendingUndoIds.length) {
                purgePendingUndo();
            }

            deleteBtn.disabled = true;
            setStatus("Removing…", null);

            fetch("/api/emails/delete", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ email_ids: ids }),
            })
                .then(function (response) {
                    return response.json().then(function (data) {
                        return { ok: response.ok, data: data };
                    });
                })
                .then(function (result) {
                    if (!result.ok) {
                        var detail = result.data && result.data.detail;
                        throw new Error(typeof detail === "string" ? detail : "Delete failed");
                    }
                    var removedIds = result.data.email_ids || ids;
                    removeRowsFromTable(removedIds);
                    clearSelection();
                    setStatus(result.data.message || "Removed.", "success");
                    showUndoToast(
                        removedIds,
                        result.data.message || ("Removed " + removedIds.length + " email(s)."),
                        result.data.undo_expires_seconds || undoSeconds
                    );
                })
                .catch(function (err) {
                    setStatus(err.message, "error");
                    updateSelectionUi();
                });
        });
    }

    updateSelectionUi();
})();
