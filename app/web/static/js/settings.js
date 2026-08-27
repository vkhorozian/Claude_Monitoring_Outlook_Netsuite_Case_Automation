(function () {
    var bootstrap = window.SETTINGS_BOOTSTRAP || { monitoredFolders: [] };
    var rowsEl = document.getElementById("folder-rows");
    var form = document.getElementById("ingestion-settings-form");
    var statusEl = document.getElementById("settings-status");
    var addBtn = document.getElementById("add-folder-row");
    var folderStatus = document.getElementById("outlook-folder-status");
    if (!rowsEl || !form) {
        return;
    }

    var outlookFolders = [];
    var mailboxes = [];

    function parseOptionalInt(inputEl, fallback) {
        if (!inputEl || String(inputEl.value).trim() === "") {
            return fallback;
        }
        clampNumericInput(inputEl);
        var n = Math.round(Number(inputEl.value));
        return Number.isFinite(n) ? n : fallback;
    }

    function clampNumericInput(input) {
        if (!input || String(input.value).trim() === "") {
            return;
        }
        var min = Number(input.min);
        var max = Number(input.max);
        var n = Math.round(Number(input.value));
        if (!Number.isFinite(n)) {
            input.value = "";
            return;
        }
        if (Number.isFinite(max) && n > max) {
            n = max;
        }
        if (Number.isFinite(min) && n < min) {
            n = min;
        }
        input.value = String(n);
    }

    function bindNumericHintFields() {
        form.querySelectorAll(".settings-input-placeholder-hint[type='number']:not(.settings-currency-input)").forEach(function (input) {
            input.addEventListener("change", function () {
                clampNumericInput(input);
            });
            input.addEventListener("blur", function () {
                clampNumericInput(input);
            });
        });
    }

    function clampCurrencyInput(input) {
        if (!input || String(input.value).trim() === "") {
            return;
        }
        var min = Number(input.min);
        var max = Number(input.max);
        if (!Number.isFinite(min)) {
            min = 0;
        }
        var n = Math.round(Number(input.value));
        if (!Number.isFinite(n)) {
            input.value = "";
            return;
        }
        if (Number.isFinite(max) && n > max) {
            n = max;
        }
        if (n < min) {
            n = min;
        }
        input.value = String(n);
    }

    function clampAllCurrencyInputs() {
        form.querySelectorAll(".settings-currency-input").forEach(clampCurrencyInput);
    }

    function bindCurrencyFields() {
        document.querySelectorAll("[data-currency-field]").forEach(function (wrap) {
            var input = wrap.querySelector("input");
            if (!input) {
                return;
            }
            function syncHasValue() {
                wrap.classList.toggle("has-value", String(input.value).trim() !== "");
            }
            function onEdit() {
                clampCurrencyInput(input);
                syncHasValue();
            }
            input.addEventListener("input", syncHasValue);
            input.addEventListener("change", onEdit);
            input.addEventListener("blur", onEdit);
            syncHasValue();
        });
    }

    function parseOptionalUsd(inputEl) {
        if (!inputEl || String(inputEl.value).trim() === "") {
            return 0;
        }
        clampCurrencyInput(inputEl);
        var n = Number(inputEl.value);
        return Number.isFinite(n) ? Math.round(n) : 0;
    }

    function parseOptionalPrice(inputEl) {
        return parseOptionalUsd(inputEl);
    }

    function bindAiSliders() {
        function syncConfidence(el) {
            var display = document.getElementById("ai-confidence-display");
            if (!el || !display) {
                return;
            }
            var pct = Math.round(Number(el.value) * 100);
            display.textContent = pct + "%";
            el.setAttribute("aria-valuetext", pct + " percent");
        }
        function syncInterval(el) {
            var display = document.getElementById("ai-interval-display");
            if (!el || !display) {
                return;
            }
            var seconds = Number(el.value);
            display.textContent = seconds + "s";
            el.setAttribute("aria-valuetext", seconds + " seconds");
        }
        function syncRetryPills() {
            Array.prototype.forEach.call(
                document.querySelectorAll(".settings-retry-pill"),
                function (pill) {
                    var input = pill.querySelector('input[type="radio"]');
                    pill.classList.toggle("is-selected", !!(input && input.checked));
                }
            );
        }

        form.addEventListener("input", function (event) {
            var target = event.target;
            if (!target || !target.id) {
                return;
            }
            if (target.id === "ai-confidence-threshold") {
                syncConfidence(target);
            } else if (target.id === "ai-processing-interval") {
                syncInterval(target);
            }
        });
        form.addEventListener("change", function (event) {
            var target = event.target;
            if (!target) {
                return;
            }
            if (target.id === "ai-confidence-threshold") {
                syncConfidence(target);
            } else if (target.id === "ai-processing-interval") {
                syncInterval(target);
            } else if (target.name === "max_ai_retries") {
                syncRetryPills();
            }
        });

        syncConfidence(document.getElementById("ai-confidence-threshold"));
        syncInterval(document.getElementById("ai-processing-interval"));
        syncRetryPills();
    }
    bindAiSliders();
    bindCurrencyFields();
    bindNumericHintFields();

    function collectMailboxes() {
        mailboxes = [];
        outlookFolders.forEach(function (item) {
            if (mailboxes.indexOf(item.mailbox) === -1) {
                mailboxes.push(item.mailbox);
            }
        });
    }

    function foldersForMailbox(mailbox) {
        return outlookFolders.filter(function (item) {
            if (!mailbox) {
                return true;
            }
            return item.mailbox === mailbox;
        });
    }

    function option(value, label, selected) {
        var el = document.createElement("option");
        el.value = value;
        el.textContent = label;
        if (selected) {
            el.selected = true;
        }
        return el;
    }

    function fillMailboxSelect(select, current) {
        select.innerHTML = "";
        select.appendChild(option("", "(default account)", current === ""));
        mailboxes.forEach(function (name) {
            select.appendChild(option(name, name, name === current));
        });
        if (current && mailboxes.indexOf(current) === -1) {
            select.appendChild(option(current, current + " (saved)", true));
        }
    }

    function fillFolderSelect(select, mailbox, current) {
        var folders = foldersForMailbox(mailbox);
        select.innerHTML = "";
        select.appendChild(option("", "Select a folder…", !current));
        var seen = {};
        folders.forEach(function (item) {
            if (seen[item.folder]) {
                return;
            }
            seen[item.folder] = true;
            var label = item.path !== item.folder ? item.folder + "  (" + item.path + ")" : item.folder;
            select.appendChild(option(item.folder, label, item.folder === current));
        });
        select.appendChild(option("__custom__", "Custom folder name…", false));
        if (current && !seen[current]) {
            select.appendChild(option(current, current + " (saved)", true));
        }
    }

    function folderRowCount() {
        return rowsEl.querySelectorAll(".settings-folder-row").length;
    }

    function updateRemoveButtons() {
        var count = folderRowCount();
        Array.prototype.forEach.call(
            rowsEl.querySelectorAll("[data-remove-folder]"),
            function (btn) {
                btn.disabled = false;
                btn.title = count <= 1
                    ? "Remove this folder row (save to apply; add another folder before saving if needed)"
                    : "Remove this folder from the list";
            }
        );
    }

    function jumpToSaveButton(event) {
        if (event) {
            event.preventDefault();
        }
        var btn = document.getElementById("save-ingestion-settings-btn");
        if (!btn) {
            return;
        }
        // Temporary bottom padding so short pages can still scroll the button to viewport center.
        var root = document.documentElement;
        var priorPadding = root.style.paddingBottom;
        root.style.paddingBottom = Math.round(window.innerHeight / 2) + "px";

        var rect = btn.getBoundingClientRect();
        var absoluteTop = window.scrollY + rect.top;
        var target = absoluteTop - (window.innerHeight / 2) + (rect.height / 2);
        window.scrollTo({ top: Math.max(0, target), behavior: "smooth" });

        btn.classList.add("save-btn-highlight");
        window.setTimeout(function () {
            btn.classList.remove("save-btn-highlight");
            root.style.paddingBottom = priorPadding;
        }, 1600);
    }

    var jumpLink = document.getElementById("jump-to-save-settings");
    if (jumpLink) {
        jumpLink.addEventListener("click", jumpToSaveButton);
    }

    function setSaveBusy(busy) {
        var btn = document.getElementById("save-ingestion-settings-btn");
        if (btn) {
            btn.disabled = busy;
        }
        if (addBtn) {
            addBtn.disabled = busy;
        }
    }

    function pollIngestionStatus(attempt) {
        var maxAttempts = 45;
        var n = attempt || 0;
        return fetch("/api/settings/ingestion/status")
            .then(function (response) {
                return response.json().then(function (data) {
                    return { ok: response.ok, data: data };
                });
            })
            .then(function (result) {
                if (!result.ok) {
                    throw new Error(result.data.detail || "Could not check ingestion status");
                }
                var status = result.data.status;
                if (status === "applied") {
                    statusEl.textContent =
                        result.data.message || "Ingestion settings applied";
                    statusEl.className = "settings-status is-ok";
                    window.setTimeout(function () {
                        window.location.reload();
                    }, 900);
                    return;
                }
                if (status === "failed") {
                    throw new Error(
                        result.data.message ||
                            "Failed to reload settings. Restart start.bat if the database or log path changed."
                    );
                }
                if (n >= maxAttempts) {
                    throw new Error(
                        "Timed out waiting for ingestion to apply settings. " +
                            "Check the start.bat console."
                    );
                }
                statusEl.textContent =
                    result.data.message || "Settings saved. Applying changes...";
                statusEl.className = "settings-status is-pending";
                return new Promise(function (resolve) {
                    window.setTimeout(function () {
                        resolve(pollIngestionStatus(n + 1));
                    }, 1000);
                });
            });
    }

    function removeFolderRow(row) {
        if (!row || !row.parentNode) {
            return;
        }
        row.remove();
        updateRemoveButtons();
        if (statusEl) {
            statusEl.innerHTML =
                'Folder removed from list. Click <a href="#save-ingestion-settings-btn" class="save-settings-jump-link js-jump-to-save">Save ingestion settings</a> to apply.';
            statusEl.className = "settings-status";
            var link = statusEl.querySelector(".js-jump-to-save");
            if (link) {
                link.addEventListener("click", jumpToSaveButton);
            }
        }
    }

    function refreshExistingRows() {
        Array.prototype.forEach.call(rowsEl.querySelectorAll(".settings-folder-row"), function (row) {
            var mailboxSelect = row.querySelector(".folder-mailbox");
            var folderSelect = row.querySelector(".folder-name");
            var mailbox = mailboxSelect.value;
            var folder = folderSelect.value === "__custom__" ? "" : folderSelect.value;
            fillMailboxSelect(mailboxSelect, mailbox);
            fillFolderSelect(folderSelect, mailboxSelect.value, folder);
        });
        updateRemoveButtons();
    }

    function addRow(mailbox, folder) {
        mailbox = mailbox || "";
        folder = folder || "";

        var row = document.createElement("div");
        row.className = "settings-folder-row";

        var mailboxSelect = document.createElement("select");
        mailboxSelect.className = "folder-mailbox settings-control";
        fillMailboxSelect(mailboxSelect, mailbox);

        var folderFields = document.createElement("div");
        folderFields.className = "settings-folder-fields";

        var folderSelect = document.createElement("select");
        folderSelect.className = "folder-name settings-control";
        fillFolderSelect(folderSelect, mailboxSelect.value, folder);

        var customInput = document.createElement("input");
        customInput.type = "text";
        customInput.className = "folder-custom settings-control";
        customInput.placeholder = "Type Outlook folder name";
        customInput.style.display = "none";

        var removeBtn = document.createElement("button");
        removeBtn.type = "button";
        removeBtn.className = "btn btn-secondary btn-sm";
        removeBtn.textContent = "Remove";
        removeBtn.setAttribute("data-remove-folder", "1");

        mailboxSelect.addEventListener("change", function () {
            fillFolderSelect(folderSelect, mailboxSelect.value, "");
            customInput.style.display = "none";
            customInput.value = "";
        });

        folderSelect.addEventListener("change", function () {
            if (folderSelect.value === "__custom__") {
                customInput.style.display = "";
                customInput.focus();
            } else {
                customInput.style.display = "none";
                customInput.value = "";
            }
        });

        folderFields.appendChild(folderSelect);
        folderFields.appendChild(customInput);
        row.appendChild(mailboxSelect);
        row.appendChild(folderFields);
        row.appendChild(removeBtn);
        rowsEl.appendChild(row);
        updateRemoveButtons();
    }

    rowsEl.addEventListener("click", function (event) {
        var target = event.target;
        if (!target || !target.closest) {
            return;
        }
        var removeBtn = target.closest("[data-remove-folder]");
        if (!removeBtn) {
            return;
        }
        event.preventDefault();
        var row = removeBtn.closest(".settings-folder-row");
        removeFolderRow(row);
    });

    var initial = bootstrap.monitoredFolders.length
        ? bootstrap.monitoredFolders
        : [{ mailbox: "", folder: "Inbox" }];
    initial.forEach(function (item) {
        addRow(item.mailbox, item.folder);
    });

    fetch("/api/settings/outlook-folders")
        .then(function (response) { return response.json(); })
        .then(function (data) {
            outlookFolders = data.folders || [];
            collectMailboxes();
            refreshExistingRows();
            if (folderStatus) {
                if (data.error) {
                    folderStatus.textContent = data.error + " You can still type a folder name with Custom folder name. It must match Outlook exactly.";
                    folderStatus.className = "settings-banner";
                } else if (outlookFolders.length) {
                    folderStatus.textContent = "Folders were read from your local Outlook profile. Choose from the list, or use Custom folder name.";
                    folderStatus.className = "note";
                } else {
                    folderStatus.textContent = "No Outlook mail folders were found. Use Custom folder name and type the name exactly as it appears in Outlook.";
                    folderStatus.className = "note";
                }
            }
        })
        .catch(function () {
            if (folderStatus) {
                folderStatus.textContent = "Could not load Outlook folders. Use Custom folder name and type the name exactly as it appears in Outlook.";
                folderStatus.className = "settings-banner";
            }
        });

    if (addBtn) {
        addBtn.addEventListener("click", function () {
            addRow("", "");
        });
    }

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        clampAllCurrencyInputs();
        form.querySelectorAll(".settings-input-placeholder-hint[type='number']:not(.settings-currency-input)").forEach(clampNumericInput);
        var folders = [];
        Array.prototype.forEach.call(rowsEl.querySelectorAll(".settings-folder-row"), function (row) {
            var mailbox = row.querySelector(".folder-mailbox").value;
            var folderSelect = row.querySelector(".folder-name");
            var custom = row.querySelector(".folder-custom");
            var folder = folderSelect.value === "__custom__" ? custom.value.trim() : folderSelect.value;
            if (folder) {
                folders.push({ mailbox: mailbox, folder: folder });
            }
        });

        if (!folders.length) {
            statusEl.textContent = "Add at least one folder.";
            statusEl.className = "settings-status is-error";
            return;
        }

        var body = {
            monitored_folders: folders,
            polling_interval_seconds: Number(form.polling_interval_seconds.value),
            initial_sync_period: form.initial_sync_period.value,
            sqlite_db_path: form.sqlite_db_path.value.trim(),
            log_dir: form.log_dir.value.trim(),
            log_level: form.log_level.value,
            web_page_size: Number(form.web_page_size.value),
            web_refresh_interval_seconds: Number(form.web_refresh_interval_seconds.value),
            web_live_poll_seconds: Number(form.web_live_poll_seconds.value),
            email_undo_expires_seconds: Number(form.email_undo_expires_seconds.value),
            email_confirm_delete: Boolean(form.email_confirm_delete && form.email_confirm_delete.checked),
            email_selection_dock: Boolean(form.email_selection_dock && form.email_selection_dock.checked),
            claude_model: form.claude_model.value.trim(),
            ai_max_tokens: Number(form.ai_max_tokens.value),
            ai_auto_process: Boolean(form.ai_auto_process && form.ai_auto_process.checked),
            max_ai_retries: Number(
                (form.querySelector('input[name="max_ai_retries"]:checked') || {}).value || 3
            ),
            ai_processing_interval: Number(form.ai_processing_interval.value),
            ai_confidence_threshold: Number(form.ai_confidence_threshold.value),
            allow_dev_tools: Boolean(form.allow_dev_tools && form.allow_dev_tools.checked),
            ai_spend_alert_threshold_usd: parseOptionalUsd(form.ai_spend_alert_threshold_usd),
            ai_spend_hard_limit_usd: parseOptionalUsd(form.ai_spend_hard_limit_usd),
            ai_spend_alert_email: (form.ai_spend_alert_email && form.ai_spend_alert_email.value) || "",
            ai_spend_alert_cooldown_hours: parseOptionalInt(form.ai_spend_alert_cooldown_hours, 24),
            ai_price_input_usd_per_mtok: parseOptionalPrice(form.ai_price_input_usd_per_mtok),
            ai_price_output_usd_per_mtok: parseOptionalPrice(form.ai_price_output_usd_per_mtok),
            ai_stuck_processing_timeout_seconds: parseOptionalInt(form.ai_stuck_processing_timeout_seconds, 600),
        };

        statusEl.textContent = "Saving…";
        statusEl.className = "settings-status";
        setSaveBusy(true);
        fetch("/api/settings/ingestion", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        })
            .then(function (response) {
                return response.json().then(function (data) {
                    return { ok: response.ok, data: data };
                });
            })
            .then(function (result) {
                if (!result.ok) {
                    throw new Error(result.data.detail || "Save failed");
                }
                var status = result.data.status;
                if (status === "not_running") {
                    statusEl.textContent =
                        result.data.message || "Settings saved. Start start.bat to apply.";
                    statusEl.className = "settings-status is-ok";
                    window.setTimeout(function () {
                        window.location.reload();
                    }, 900);
                    return;
                }
                if (status === "applying") {
                    statusEl.textContent =
                        result.data.message || "Settings saved. Applying changes...";
                    statusEl.className = "settings-status is-pending";
                    return pollIngestionStatus(0);
                }
                if (status === "ready" || status === "applied") {
                    statusEl.textContent = result.data.message || "Settings saved.";
                    statusEl.className = "settings-status is-ok";
                    window.setTimeout(function () {
                        window.location.reload();
                    }, 900);
                    return;
                }
                statusEl.textContent = result.data.message || "Settings saved.";
                statusEl.className =
                    status === "failed" ? "settings-status is-error" : "settings-status is-ok";
                setSaveBusy(false);
            })
            .catch(function (err) {
                statusEl.textContent = err.message;
                statusEl.className = "settings-status is-error";
                setSaveBusy(false);
            });
    });

    var clearDbBtn = document.getElementById("clear-database-btn");
    var syncNowBtn = document.getElementById("sync-now-btn");
    var testingStatus = document.getElementById("testing-tools-status");

    function setTestingStatus(text, kind) {
        if (!testingStatus) {
            return;
        }
        testingStatus.textContent = text;
        testingStatus.className = "settings-status" + (kind ? " is-" + kind : "");
    }

    function setTestingBusy(busy) {
        if (clearDbBtn) {
            clearDbBtn.disabled = busy;
        }
        if (syncNowBtn) {
            syncNowBtn.disabled = busy;
        }
    }

    function parseApiError(response, data) {
        var detail = data && data.detail;
        if (typeof detail === "string") {
            return detail;
        }
        if (Array.isArray(detail) && detail.length) {
            return detail.map(function (item) { return item.msg || String(item); }).join("; ");
        }
        return "Request failed (" + response.status + ")";
    }

    if (clearDbBtn) {
        clearDbBtn.addEventListener("click", function () {
            if (!window.confirm(
                "Delete ALL emails and AI analysis data from the database?\n\nThis cannot be undone."
            )) {
                return;
            }
            setTestingBusy(true);
            setTestingStatus("Clearing database…", null);
            fetch("/api/settings/database/clear", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ confirm: "DELETE" }),
            })
                .then(function (response) {
                    return response.json().then(function (data) {
                        return { ok: response.ok, data: data };
                    });
                })
                .then(function (result) {
                    if (!result.ok) {
                        throw new Error(parseApiError({ status: 0 }, result.data));
                    }
                    setTestingStatus(result.data.message, "ok");
                })
                .catch(function (err) {
                    setTestingStatus(err.message, "error");
                })
                .finally(function () {
                    setTestingBusy(false);
                });
        });
    }

    if (syncNowBtn) {
        syncNowBtn.addEventListener("click", function () {
            setTestingBusy(true);
            setTestingStatus("Syncing from Outlook… this may take a minute.", null);
            fetch("/api/settings/ingestion/sync-now", { method: "POST" })
                .then(function (response) {
                    return response.json().then(function (data) {
                        return { ok: response.ok, data: data };
                    });
                })
                .then(function (result) {
                    if (!result.ok) {
                        throw new Error(parseApiError({ status: 0 }, result.data));
                    }
                    var d = result.data;
                    setTestingStatus(
                        d.message +
                            " (discovered: " + d.discovered +
                            ", processed: " + d.processed +
                            ", skipped: " + d.skipped_duplicate +
                            ", failed: " + d.failed + ")",
                        "ok"
                    );
                })
                .catch(function (err) {
                    setTestingStatus(err.message, "error");
                })
                .finally(function () {
                    setTestingBusy(false);
                });
        });
    }

    function refreshSpendStatus() {
        var el = document.getElementById("ai-spend-status");
        if (!el) return;
        fetch("/api/ai/spend")
            .then(function (r) { return r.json(); })
            .then(function (d) {
                el.textContent = d.ai_paused
                    ? ("Paused: " + (d.pause_reason || "yes") + " · est $" + Number(d.cumulative_cost_usd || 0).toFixed(4))
                    : ("Running · est $" + Number(d.cumulative_cost_usd || 0).toFixed(4));
            })
            .catch(function () {});
    }
    var pauseBtn = document.getElementById("ai-pause-btn");
    var resumeBtn = document.getElementById("ai-resume-btn");
    if (pauseBtn) {
        pauseBtn.addEventListener("click", function () {
            fetch("/api/ai/spend/pause", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ paused: true, reason: "manual_pause" }),
            }).then(refreshSpendStatus);
        });
    }
    if (resumeBtn) {
        resumeBtn.addEventListener("click", function () {
            if (!confirm("Resume AI processing?")) return;
            fetch("/api/ai/spend/pause", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ paused: false }),
            }).then(refreshSpendStatus);
        });
    }
    refreshSpendStatus();

    document.querySelectorAll(".settings-info-tip").forEach(function (btn) {
        btn.addEventListener("click", function (ev) {
            ev.preventDefault();
            ev.stopPropagation();
            var open = btn.classList.contains("is-open");
            document.querySelectorAll(".settings-info-tip.is-open").forEach(function (other) {
                if (other !== btn) other.classList.remove("is-open");
            });
            btn.classList.toggle("is-open", !open);
        });
    });
    document.addEventListener("click", function (ev) {
        if (!ev.target.closest(".settings-info-tip")) {
            document.querySelectorAll(".settings-info-tip.is-open").forEach(function (btn) {
                btn.classList.remove("is-open");
            });
        }
    });
})();
