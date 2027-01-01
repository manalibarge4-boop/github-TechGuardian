
// Close flash messages when the user clicks the OK button

document.addEventListener("DOMContentLoaded", function () {

    const closeButtons = document.querySelectorAll(".flash-close");

    closeButtons.forEach(function (button) {

        const message = button.parentElement;

        function closeMessage() {

            if (!message.isConnected) {
                return;
            }

            message.style.transition = "opacity 0.3s ease, transform 0.3s ease";
            message.style.opacity = "0";
            message.style.transform = "translateX(20px)";

            setTimeout(function () {
                message.remove();
            }, 300);

        }

        // Close message when user clicks OK
        button.addEventListener("click", closeMessage);

    });

    // Automatically close only the logout message after 5 seconds
    const logoutMessages = document.querySelectorAll(".logout-message");

    logoutMessages.forEach(function (message) {

        setTimeout(function () {

            message.style.transition = "opacity 0.3s ease";
            message.style.opacity = "0";

            setTimeout(function () {
                message.remove();
            }, 300);

        }, 5000);

    });

});


// Warranty Search and Filter
document.addEventListener("DOMContentLoaded", function () {

    const searchInput = document.getElementById("warrantySearch");
    const statusFilter = document.getElementById("warrantyStatusFilter");
    const warrantyRows = document.querySelectorAll(".warranty-table tbody tr");

    function filterWarranties() {

        const searchValue = searchInput.value.toLowerCase().trim();
        const selectedStatus = statusFilter.value.toLowerCase();

        warrantyRows.forEach(function (row) {

            // Skip the empty-state row
            if (!row.querySelector(".warranty-status")) {
                return;
            }

            const equipmentName = row.cells[0].textContent.toLowerCase();
            const providerName = row.cells[1].textContent.toLowerCase();
            const warrantyStatus = row.querySelector(".warranty-status").textContent.toLowerCase().trim();

            const matchesSearch =
                equipmentName.includes(searchValue) ||
                providerName.includes(searchValue);

            const matchesStatus =
                selectedStatus === "all" ||
                warrantyStatus === selectedStatus;

            if (matchesSearch && matchesStatus) {
                row.style.display = "";
            } else {
                row.style.display = "none";
            }

        });

    }

    if (searchInput && statusFilter) {

        searchInput.addEventListener("input", filterWarranties);
        statusFilter.addEventListener("change", filterWarranties);

    }

});

// Dashboard Search
document.addEventListener("DOMContentLoaded", function () {

    const searchInput = document.getElementById("dashboardSearch");
    const searchResults = document.getElementById("searchResults");
    const searchDataElement = document.getElementById("dashboardSearchData");

    // Check whether dashboard search elements exist
    if (!searchInput || !searchResults || !searchDataElement) {
        return;
    }

    // Read equipment and warranty data from Flask
    const searchData = JSON.parse(searchDataElement.textContent);

    // Combine equipment and warranty records
    const allRecords = [
        ...searchData.equipment.map(item => ({
            ...item,
            type: "Equipment"
        })),

        ...searchData.warranties.map(item => ({
            ...item,
            type: "Warranty"
        }))
    ];

    // Search when the user types
    searchInput.addEventListener("input", function () {

        const searchValue = this.value.toLowerCase().trim();

        searchResults.innerHTML = "";

        if (searchValue === "") {
            searchResults.style.display = "none";
            return;
        }

        // Find matching records
        const filteredResults = allRecords.filter(function (item) {

            return (
                item.title.toLowerCase().includes(searchValue) ||
                item.details.toLowerCase().includes(searchValue)
            );

        });

        searchResults.style.display = "block";

        // Show message if no results are found
        if (filteredResults.length === 0) {

            const noResults = document.createElement("div");
            noResults.className = "search-no-results";
            noResults.textContent = "No results found.";

            searchResults.appendChild(noResults);
            return;
        }

        // Display matching results
        filteredResults.forEach(function (item) {

            const resultItem = document.createElement("a");
            resultItem.className = "search-result-item";
            resultItem.href = item.url;

            const resultTitle = document.createElement("div");
            resultTitle.className = "search-result-title";
            resultTitle.textContent = item.title;

            const resultType = document.createElement("div");
            resultType.className = "search-result-type";
            resultType.textContent = item.type;

            resultItem.appendChild(resultTitle);
            resultItem.appendChild(resultType);

            searchResults.appendChild(resultItem);

        });

    });

    // Hide results when clicking outside the search bar
    document.addEventListener("click", function (event) {

        if (!event.target.closest(".header-search-container")) {
            searchResults.style.display = "none";
        }

    });

});

// Dashboard Notifications
document.addEventListener("DOMContentLoaded", function () {

    const notificationBtn = document.getElementById("notificationBtn");
    const notificationDropdown = document.getElementById("notificationDropdown");
    const notificationCount = document.getElementById("notificationCount");
    const notificationList = document.getElementById("notificationList");
    const notificationDataElement = document.getElementById("dashboardNotificationData");

    if (!notificationBtn || !notificationDropdown || !notificationDataElement) {
        return;
    }

    // Read notification data from Flask
    const notifications = JSON.parse(notificationDataElement.textContent);

    // Count only unread notifications
    const unreadCount = notifications.filter(function (item) {
        return !item.read;
    }).length;

    if (unreadCount > 0) {
        notificationCount.textContent = unreadCount;
        notificationCount.style.display = "flex";
    } else {
        notificationCount.style.display = "none";
    }

    // Display notifications
    if (notifications.length === 0) {

        const emptyMessage = document.createElement("div");
        emptyMessage.className = "notification-empty";
        emptyMessage.textContent = "You're all caught up! No notifications.";

        notificationList.appendChild(emptyMessage);

    } else {

        notifications.forEach(function (item) {

            // Main notification row
            const notificationItem = document.createElement("div");

            notificationItem.className = item.read
                ? "notification-item notification-read"
                : "notification-item notification-unread";

            // Form to open warranty and mark notification as read
            const openForm = document.createElement("form");
            openForm.method = "POST";
            openForm.action = item.mark_read_url;
            openForm.className = "notification-open-form";

            const openButton = document.createElement("button");
            openButton.type = "submit";
            openButton.className = "notification-open-btn";

            const notificationIcon = document.createElement("div");

            const details = document.createElement("div");
            details.className = "notification-item-details";

            const title = document.createElement("h4");
            title.textContent = item.equipment_name;

            const description = document.createElement("p");

            if (item.type === "expired") {

                notificationIcon.className = "notification-icon notification-expired";
                notificationIcon.textContent = "!";

                description.textContent =
                    "Warranty expired " + item.days_remaining +
                    (item.days_remaining === 1 ? " day ago" : " days ago");

            } else {

                notificationIcon.className = "notification-icon notification-expiring";
                notificationIcon.textContent = "!";

                if (item.days_remaining === 0) {
                    description.textContent = "Warranty expires today";
                } else if (item.days_remaining === 1) {
                    description.textContent = "Warranty expires tomorrow";
                } else {
                    description.textContent =
                        "Warranty expires in " + item.days_remaining + " days";
                }
            }

            details.appendChild(title);
            details.appendChild(description);

            openButton.appendChild(notificationIcon);
            openButton.appendChild(details);

            openForm.appendChild(openButton);

            // Form to delete notification
            const deleteForm = document.createElement("form");
            deleteForm.method = "POST";
            deleteForm.action = item.delete_url;
            deleteForm.className = "notification-delete-form";

            const deleteButton = document.createElement("button");
            deleteButton.type = "submit";
            deleteButton.className = "notification-delete-btn";
            deleteButton.textContent = "🗑";
            deleteButton.setAttribute("aria-label", "Delete notification");
            deleteButton.title = "Delete notification";

            deleteForm.appendChild(deleteButton);

            notificationItem.appendChild(openForm);
            notificationItem.appendChild(deleteForm);

            notificationList.appendChild(notificationItem);

        });
    }

    // Open and close notification dropdown
    notificationBtn.addEventListener("click", function () {

        if (notificationDropdown.style.display === "block") {
            notificationDropdown.style.display = "none";
        } else {
            notificationDropdown.style.display = "block";
        }

    });

    // Close dropdown when clicking outside
    document.addEventListener("click", function (event) {

        if (!event.target.closest(".notification-container")) {
            notificationDropdown.style.display = "none";
        }

    });

});

// EDIT PROFILE MODAL

const editProfileModal = document.getElementById("editProfileModal");

const editProfileBtn = document.querySelector(".edit-profile-btn");

const closeProfileModal = document.getElementById("closeProfileModal");

const cancelProfileModal = document.getElementById("cancelProfileModal");

// Open modal
if (editProfileBtn && editProfileModal) {
    editProfileBtn.addEventListener("click", function () {
        editProfileModal.style.display = "flex";
    });
}

// Close modal using X button
if (closeProfileModal && editProfileModal) {
    closeProfileModal.addEventListener("click", function () {
        editProfileModal.style.display = "none";
    });
}

// Close modal using Cancel button
if (cancelProfileModal && editProfileModal) {
    cancelProfileModal.addEventListener("click", function () {
        editProfileModal.style.display = "none";
    });
}

// Close modal by clicking outside
if (editProfileModal) {
    editProfileModal.addEventListener("click", function (event) {
        if (event.target === editProfileModal) {
            editProfileModal.style.display = "none";
        }
    });
}

// CHANGE PASSWORD MODAL

const changePasswordModal = document.getElementById("changePasswordModal");
const changePasswordBtn = document.getElementById("changePasswordBtn");
const closePasswordModal = document.getElementById("closePasswordModal");
const cancelPasswordModal = document.getElementById("cancelPasswordModal");

// Open modal
if (changePasswordBtn && changePasswordModal) {
    changePasswordBtn.addEventListener("click", function () {
        changePasswordModal.style.display = "flex";
    });

    changePasswordBtn.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            changePasswordModal.style.display = "flex";
        }
    });
}

// Close modal using X
if (closePasswordModal && changePasswordModal) {
    closePasswordModal.addEventListener("click", function () {
        changePasswordModal.style.display = "none";
    });
}

// Close modal using Cancel
if (cancelPasswordModal && changePasswordModal) {
    cancelPasswordModal.addEventListener("click", function () {
        changePasswordModal.style.display = "none";
    });
}

// Close modal by clicking outside
if (changePasswordModal) {
    changePasswordModal.addEventListener("click", function (event) {
        if (event.target === changePasswordModal) {
            changePasswordModal.style.display = "none";
        }
    });
}
 
// ACCOUNT PROTECTION MODAL

const accountProtectionModal = document.getElementById("accountProtectionModal");
const accountProtectionBtn = document.getElementById("accountProtectionBtn");
const closeProtectionModal = document.getElementById("closeProtectionModal");
const doneProtectionModal = document.getElementById("doneProtectionModal");

// Open modal
if (accountProtectionBtn && accountProtectionModal) {
    accountProtectionBtn.addEventListener("click", function () {
        accountProtectionModal.style.display = "flex";
    });

    accountProtectionBtn.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            accountProtectionModal.style.display = "flex";
        }
    });
}

// Close using X
if (closeProtectionModal && accountProtectionModal) {
    closeProtectionModal.addEventListener("click", function () {
        accountProtectionModal.style.display = "none";
    });
}

// Close using Got It
if (doneProtectionModal && accountProtectionModal) {
    doneProtectionModal.addEventListener("click", function () {
        accountProtectionModal.style.display = "none";
    });
}

// Close by clicking outside
if (accountProtectionModal) {
    accountProtectionModal.addEventListener("click", function (event) {
        if (event.target === accountProtectionModal) {
            accountProtectionModal.style.display = "none";
        }
    });
}

// PRIVACY INFORMATION MODAL

const privacyInformationModal = document.getElementById("privacyInformationModal");
const privacyInformationBtn = document.getElementById("privacyInformationBtn");
const closePrivacyModal = document.getElementById("closePrivacyModal");
const donePrivacyModal = document.getElementById("donePrivacyModal");

// Open modal
if (privacyInformationBtn && privacyInformationModal) {
    privacyInformationBtn.addEventListener("click", function () {
        privacyInformationModal.style.display = "flex";
    });

    privacyInformationBtn.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            privacyInformationModal.style.display = "flex";
        }
    });
}

// Close using X
if (closePrivacyModal && privacyInformationModal) {
    closePrivacyModal.addEventListener("click", function () {
        privacyInformationModal.style.display = "none";
    });
}

// Close using Got It
if (donePrivacyModal && privacyInformationModal) {
    donePrivacyModal.addEventListener("click", function () {
        privacyInformationModal.style.display = "none";
    });
}

// Close by clicking outside
if (privacyInformationModal) {
    privacyInformationModal.addEventListener("click", function (event) {
        if (event.target === privacyInformationModal) {
            privacyInformationModal.style.display = "none";
        }
    });
}