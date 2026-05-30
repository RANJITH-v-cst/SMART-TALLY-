// API Configuration
const BACKEND_URL = window.location.port === "8000" ? window.location.origin : "http://localhost:8000";


// DOM Elements
const healthBadge = document.getElementById("healthBadge");
const badgeText = document.getElementById("badgeText");

const actionView = document.getElementById("actionView");
const loadingView = document.getElementById("loadingView");
const successView = document.getElementById("successView");

const exportBtn = document.getElementById("exportBtn");
const downloadBtn = document.getElementById("downloadBtn");
const resetLink = document.getElementById("resetLink");
const errorPanel = document.getElementById("errorPanel");
const errorMsg = document.getElementById("errorMsg");

const loadingSub = document.getElementById("loadingSub");

// Metadata Display Fields
const metaCompany = document.getElementById("metaCompany");
const metaFile = document.getElementById("metaFile");
const metaMode = document.getElementById("metaMode");
const metaItems = document.getElementById("metaItems");

// Loading Progress Messages Simulator
const progressSteps = [
    "Establishing handshake with Tally ERP on port 9000...",
    "Querying default XML Balance Sheet report...",
    "Injecting explosion flags and loading account nodes...",
    "Extracting DSPDISPNAME and counting leading spaces...",
    "Reconstructing group hierarchy and indentation depths...",
    "Formatting cells, bolding headers, and aligning numbers...",
    "Drawing accounting double underline borders...",
    "Writing final uvicorn server export file...",
    "Completing excel compilation and styling..."
];

let downloadUrl = "";

// 1. Initialize Health Checks
async function checkTallyHealth() {
    try {
        setHealthBadgeState("checking", "Checking...");
        
        const response = await fetch(`${BACKEND_URL}/health`, { method: 'GET' });
        if (!response.ok) throw new Error("Backend responded with error status");
        
        const data = await response.json();
        
        if (data.tally_connection) {
            setHealthBadgeState("connected", "Tally Connected");
        } else {
            setHealthBadgeState("simulated", "Simulation Mode");
        }
    } catch (error) {
        console.error("Health check failed:", error);
        setHealthBadgeState("offline", "Server Offline");
    }
}

function setHealthBadgeState(stateClass, label) {
    // Reset classes
    healthBadge.className = "health-badge";
    healthBadge.classList.add(stateClass);
    badgeText.textContent = label;
}

// 2. Export Button Action Handler
exportBtn.addEventListener("click", async () => {
    hideError();
    showView("loading");
    
    // Animate loading text to show progress to user
    let stepIndex = 0;
    loadingSub.textContent = progressSteps[0];
    
    const progressInterval = setInterval(() => {
        if (stepIndex < progressSteps.length - 1) {
            stepIndex++;
            loadingSub.textContent = progressSteps[stepIndex];
        }
    }, 800);
    
    try {
        const response = await fetch(`${BACKEND_URL}/export-balance-sheet`, {
            method: 'GET'
        });
        
        clearInterval(progressInterval);
        
        if (!response.ok) {
            const errData = await response.json();
            throw new Error(errData.detail || "Failed to parse XML balance sheet from Tally.");
        }
        
        const data = await response.json();
        
        // Handle success metadata
        metaCompany.textContent = data.companyName;
        metaFile.textContent = data.filename;
        metaMode.textContent = data.isMockData ? "Simulated Fallback" : "Live Tally Database";
        metaItems.textContent = `${data.itemCount} accounts/groups`;
        
        // Configure download URL
        downloadUrl = `${BACKEND_URL}${data.downloadUrl}`;
        
        // Show success screen
        showView("success");
        checkTallyHealth(); // Update health badge state after action completes
        
    } catch (error) {
        clearInterval(progressInterval);
        console.error("Export process failed:", error);
        
        // Display beautiful errors
        showView("action");
        showError(error.message);
    }
});

// 3. Download Trigger Handler
downloadBtn.addEventListener("click", () => {
    if (downloadUrl) {
        window.open(downloadUrl, "_blank");
    } else {
        showError("Invalid download URL. Please export again.");
    }
});

// 4. Reset & Go Back Handler
resetLink.addEventListener("click", () => {
    showView("action");
    hideError();
});

// Helper functions for UI states
function showView(view) {
    actionView.style.display = "none";
    loadingView.style.display = "none";
    successView.style.display = "none";
    
    if (view === "action") {
        actionView.style.display = "flex";
    } else if (view === "loading") {
        loadingView.style.display = "flex";
    } else if (view === "success") {
        successView.style.display = "flex";
    }
}

function showError(msg) {
    errorMsg.textContent = msg;
    errorPanel.style.display = "block";
    
    // Scroll error into view nicely
    errorPanel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function hideError() {
    errorPanel.style.display = "none";
    errorMsg.textContent = "";
}

// Perform initial check on launch
document.addEventListener("DOMContentLoaded", () => {
    checkTallyHealth();
    // Re-check health every 15 seconds dynamically
    setInterval(checkTallyHealth, 15000);
});
