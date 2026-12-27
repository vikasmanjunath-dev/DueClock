#!/usr/bin/env python3
"""
DueClock Server Launcher
Starts the DueClock statutory engine, API services, and Buyer Portal on port 8000.
"""

import os

import uvicorn

def main():
    print("=" * 65)
    print(" ⏱️  DueClock: Statutory-Clock & Section 43B(h) Autopilot OS")
    print("=" * 65)
    print(" • Cloud API & Core:        http://127.0.0.1:8000")
    print(" • API Docs (Swagger):      http://127.0.0.1:8000/docs")
    print(" • Buyer No-Login Portal:   http://127.0.0.1:8000/p/inv_critical_overdue")
    print(f" • Executive Master UI:     file://{os.path.join(os.path.dirname(os.path.abspath(__file__)), 'index.html')}")
    print("=" * 65)
    print(" WARNING: old prototype. Its interest rate is fixed at 19.5% and its figures are not reliable.")
    print(" For real use:  python -m dueclock.core.cli serve")
    
    uvicorn.run("dueclock.app:app", host="127.0.0.1", port=8000, reload=True)

if __name__ == "__main__":
    main()
