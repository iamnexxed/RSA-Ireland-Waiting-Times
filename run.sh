
#!/bin/bash

set -e

cd "$(dirname "$0")"

echo "======================================"
echo " RSA Waiting Time Scraper"
echo "======================================"

# Check Python
if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: Python 3 is not installed."
    exit 1
fi

# Create virtual environment
if [ ! -d ".venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv .venv
fi

# Activate environment
source .venv/bin/activate

# Install dependencies
echo "Installing dependencies..."
python -m pip install --upgrade pip
python -m pip install playwright

# Install Chromium
echo "Checking Chromium..."
python -m playwright install chromium

# Execute scraper
echo ""
echo "Starting scraper..."
echo "======================================"

python -u rsa_waiting_times.py

echo ""
echo "======================================"
echo "All tasks completed!"
echo "======================================"

echo "Generated files:"
echo " - rsa_waiting_times.csv"
echo " - rsa_waiting_times.md"

