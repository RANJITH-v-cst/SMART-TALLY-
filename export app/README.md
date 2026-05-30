# Tally Balance Sheet Export System 🚀

A professional, production-ready full-stack system that connects to **Tally ERP** via XML, parses hierarchical Balance Sheet data, generates audit-ready Excel spreadsheets with custom indentations and spacings, and displays an elegant glassmorphism web dashboard to trigger exports and manage downloads.

---

## 📂 Project Architecture

```
export app/
├── backend/
│   ├── exports/                # Output directory for generated Excel files
│   ├── services/
│   │   ├── tally_service.py    # Connects to Tally, manages HTTP/XML, and includes offline mock fallback
│   │   └── excel_service.py    # Formats & styles sheets via openpyxl with indentation layout rules
│   ├── utils/
│   │   └── xml_parser.py       # Parses sequential BSNAME/BSAMT nodes & calculates spacing depths
│   ├── main.py                 # FastAPI application, CORS middlewares, and download routing
│   └── requirements.txt        # Python backend package dependencies
├── frontend/
│   ├── index.html              # Sleek, semantic glassmorphic HTML user interface
│   ├── styles.css              # Vanilla CSS theme with curated dark-mode HSL gradients & loading spinners
│   └── app.js                  # Javascript logic for API integration, progress simulator, and status badges
└── README.md                   # Complete system manual & execution instructions
```

---

## ⚡ Key System Features

1. **Automated XML Integration**: Automatically handles POST XML envelopes directly to Tally ERP at `http://localhost:9000`.
2. **Offline Testing Fallback (Simulation Mode)**: If Tally ERP is not currently running, the backend automatically detects connectivity offline and gracefully loads a highly detailed mock corporate balance sheet. This ensures the user can test the entire pipeline (frontend UI, metadata board, Excel compilation, and formatting) out of the box.
3. **Leading Space Parser (Indentation Logic)**: Analyzes `DSPDISPNAME` spacing sequences in XML:
   - **Level 0 (Main Group)**: 0 leading spaces $\rightarrow$ Standard bold uppercase styling.
   - **Level 1 (Sub Group)**: 2 to 4 leading spaces $\rightarrow$ Native Excel indent level 1.
   - **Level 2 (Ledger)**: 6+ leading spaces $\rightarrow$ Native Excel indent level 2, italicized and muted.
4. **Professional Accounting Formatting**:
   - Spacing: Inserts an empty spacer row dynamically *before* every Level 0 Main Group (e.g. Capital Account, Current Liabilities, Fixed Assets).
   - Totals: Highlights summary rows with a double-underline accounting border and light slate fill.
   - Alignments: Automatically right-aligns figures and sets number cell format to double-decimal currency (`#,##0.00`).
   - Column Auto-fit: Calculates cell text widths (factoring in indentation padding) to auto-adjust columns, preventing truncated numbers.

---

## 🔧 Backend Setup & Execution

### 1. Requirements
Ensure you have **Python 3.8+** installed on your system.

### 2. Installation
Open your terminal (PowerShell, command prompt, or bash), navigate to the project directory, and install backend dependencies:
```bash
# Navigate to the backend directory
cd backend

# Install required python packages
pip install -r requirements.txt
```

### 3. Run FastAPI Server
Start the backend server using Uvicorn:
```bash
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```
Once started, the backend API will be live at `http://localhost:8000`. You can inspect and test the interactive Swagger API documentation directly at `http://localhost:8000/docs`.

---

## 🌐 Frontend Execution

The frontend is a beautifully optimized Single Page Application built on standard web standards (HTML5, CSS3, ES6 JavaScript) which avoids node build tooling, making it **100% stable, zero-config, and instantly runnable**.

### To run the frontend:
1. Open the [frontend/index.html](file:///c:/Users/ranji/OneDrive/Desktop/export%20app/frontend/index.html) file directly in any modern browser (e.g. Google Chrome, Microsoft Edge, Safari) by double-clicking it.
2. Alternatively, serve the `frontend/` directory using a simple HTTP server or VS Code's Live Server:
   ```bash
   # From root project folder using Python
   python -m http.server 3000
   ```
   Then open `http://localhost:3000` in your web browser.

---

## 📊 Tally ERP Configuration Guide

To fetch live corporate balance sheets from your active Tally ERP / TallyPrime instance:
1. **Open Tally ERP / TallyPrime** and load your desired active company.
2. **Enable XML API Service**:
   - Go to **Gateway of Tally** $\rightarrow$ **F1: Help** (or **Alt+O** / Settings) $\rightarrow$ **Settings** $\rightarrow$ **Connectivity**.
   - Ensure the option **"TallyPrime acts as both"** (Client and Server) is selected.
   - Verify that the **Port** is set to **`9000`** (which matches the URL `http://localhost:9000` hardcoded in our connector).
3. **Verify Settings**:
   - Open a browser and type `http://localhost:9000`. You should see an XML response or standard Tally HTTP response block.
4. **Trigger Export**: 
   - Refresh our frontend interface. The live status badge will immediately turn green and read **"Tally Connected"**.
   - Click **"Export Balance Sheet"** to extract and view your actual live company sheet!
