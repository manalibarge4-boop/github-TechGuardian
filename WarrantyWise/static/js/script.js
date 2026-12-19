
// Close flash messages when the user clicks the OK button
document.addEventListener("DOMContentLoaded", function () {

    const closeButtons = document.querySelectorAll(".flash-close");

    closeButtons.forEach(function (button) {

        button.addEventListener("click", function () {

            const message = button.parentElement;

            message.style.transition = "opacity 0.3s ease, transform 0.3s ease";
            message.style.opacity = "0";
            message.style.transform = "translateX(20px)";

            setTimeout(function () {
                message.remove();
            }, 300);

        });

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

