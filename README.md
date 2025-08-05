# Flights Award MCP

A Model Context Protocol (MCP) server collection for searching award flights across multiple airlines using browser automation.

## Overview

This project provides MCP servers that automate the search for award flights on airline websites. Each airline implementation uses Playwright to control a real browser with persistent login state, enabling seamless award flight searches without manual intervention.

## Supported Airlines

- **Cathay Pacific** - Search for Asia Miles award flights with flexible date ranges and cabin class filtering

*More airlines will be added in future releases.*

## Quick Start

### Cathay Pacific

Navigate to the Cathay Pacific directory and install dependencies:

```bash
cd cathay
uv sync
uv run playwright install chromium
```

Run the MCP server:
```bash
uv run python cathay_playwright.py
```

### Available Tools (Cathay Pacific)

1. **cathay_login_check**: Check login status on Cathay Pacific website
2. **cathay_search_awards**: Search for award flights between airports
3. **cathay_get_airports**: Get list of supported airports

### Example Usage

```json
{
  "name": "cathay_search_awards",
  "arguments": {
    "origin": "HKG",
    "destination": "NRT", 
    "start_date": "20250305",
    "days": 10,
    "cabin_class": "Y",
    "adults": 1
  }
}
```

## How It Works

1. **Persistent Browser State**: Each airline server maintains login state in a dedicated browser profile
2. **First-Time Setup**: Open browser window for manual login to airline website
3. **Automated Searches**: Once logged in, all searches are automated via API calls and page parsing
4. **Real-Time Data**: Gets live award availability directly from airline systems

## Requirements

- Python 3.12+
- Playwright
- Active airline loyalty program account
- MCP client (like Claude Desktop)

## Cabin Classes

- `Y`: Economy
- `P`: Premium Economy  
- `J`: Business
- `F`: First Class