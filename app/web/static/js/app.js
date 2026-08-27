document.addEventListener("DOMContentLoaded", function () {
    var toggleBtn = document.getElementById("toggle-read-btn");
    if (!toggleBtn) {
        return;
    }

    toggleBtn.addEventListener("click", function () {
        var emailId = toggleBtn.getAttribute("data-email-id");
        var isRead = toggleBtn.getAttribute("data-is-read") === "true";
        var newIsRead = !isRead;

        fetch("/api/emails/" + emailId, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ is_read: newIsRead }),
        })
            .then(function (response) {
                if (!response.ok) {
                    throw new Error("Failed to update read status");
                }
                return response.json();
            })
            .then(function () {
                toggleBtn.setAttribute("data-is-read", newIsRead ? "true" : "false");
                toggleBtn.textContent = "Mark as " + (newIsRead ? "Unread" : "Read");
                var label = document.getElementById("read-status-label");
                if (label) {
                    label.textContent = newIsRead ? "Read" : "Unread";
                }
            })
            .catch(function (err) {
                alert("Error updating read status: " + err.message);
            });
    });
});
