document.addEventListener("DOMContentLoaded", () => {
    // --- File Upload: drag-and-drop + file name display ---
    const dropZone = document.getElementById("drop-zone");
    const fileInput = document.getElementById("csv_file");
    const fileNameEl = document.getElementById("file-name");

    if (dropZone && fileInput) {
        ["dragenter", "dragover"].forEach((evt) => {
            dropZone.addEventListener(evt, (e) => {
                e.preventDefault();
                dropZone.classList.add("border-blue-400", "bg-blue-50");
            });
        });

        ["dragleave", "drop"].forEach((evt) => {
            dropZone.addEventListener(evt, (e) => {
                e.preventDefault();
                dropZone.classList.remove("border-blue-400", "bg-blue-50");
            });
        });

        dropZone.addEventListener("drop", (e) => {
            if (e.dataTransfer.files.length) {
                fileInput.files = e.dataTransfer.files;
                showFileName(e.dataTransfer.files[0].name);
            }
        });

        fileInput.addEventListener("change", () => {
            if (fileInput.files.length) {
                showFileName(fileInput.files[0].name);
            }
        });
    }

    function showFileName(name) {
        if (fileNameEl) {
            fileNameEl.textContent = name;
            fileNameEl.classList.remove("hidden");
        }
    }

    // --- Analysis: loading state on submit ---
    const analyzeBtn = document.getElementById("analyze-btn");
    if (analyzeBtn) {
        analyzeBtn.closest("form").addEventListener("submit", () => {
            analyzeBtn.disabled = true;
            analyzeBtn.textContent = "Analyzing... (this may take a moment)";
            analyzeBtn.classList.add("opacity-75", "cursor-not-allowed");
        });
    }

    // --- Results: table filtering by flag category ---
    const filterBtns = document.querySelectorAll("[data-filter]");
    if (filterBtns.length) {
        filterBtns.forEach((btn) => {
            btn.addEventListener("click", () => {
                const filter = btn.dataset.filter;

                // Update button styles
                filterBtns.forEach((b) => {
                    if (b === btn) {
                        b.className =
                            "px-3 py-1 rounded-full bg-gray-800 text-white transition-colors";
                    } else {
                        b.className =
                            "px-3 py-1 rounded-full bg-gray-100 text-gray-700 hover:bg-gray-200 transition-colors";
                    }
                });

                // Filter table rows
                document.querySelectorAll("tbody tr[data-category]").forEach((row) => {
                    if (filter === "all" || row.dataset.category === filter) {
                        row.style.display = "";
                    } else {
                        row.style.display = "none";
                    }
                });
            });
        });
    }
});
