#!/usr/bin/env python3
"""
Verify Figma integration setup for mAgent.
This script checks if all requirements are met for Figma integration.
"""

import os
from pathlib import Path

def verify_figma_setup():
    """Verify that Figma integration is properly configured."""
    
    print("=== Verifying Figma Integration Setup ===")
    
    # Check 1: MAGENT_FIGMA_ROOT environment variable
    figma_root = os.environ.get('MAGENT_FIGMA_ROOT', '').strip()
    
    if not figma_root:
        print("❌ FAIL: MAGENT_FIGMA_ROOT environment variable is NOT set")
        print("   Please set it to the folder of your opencode-figma clone")
        return False
    
    print(f"✅ MAGENT_FIGMA_ROOT is set to: {figma_root}")
    
    # Check 2: Path exists
    root_path = Path(figma_root)
    if not root_path.exists():
        print("❌ FAIL: The path does not exist")
        return False
    
    print("✅ Path exists")
    
    # Check 3: Required files
    required_files = [
        root_path / 'src' / 'index.js',
        root_path / 'package.json'
    ]
    
    for file_path in required_files:
        if not file_path.exists():
            print(f"❌ FAIL: Missing required file: {file_path}")
            return False
    
    print("✅ All required files found")
    
    # Check 4: Node.js availability
    import shutil
    node_path = shutil.which('node')
    if not node_path:
        print("❌ FAIL: Node.js not found in PATH")
        print("   Please install Node.js (version 18+) and ensure it's in your PATH")
        return False
    
    print(f"✅ Node.js found at: {node_path}")
    
    # Check 5: Bridge script exists
    bridge_script = Path(__file__).resolve().parents[2] / 'magent' / 'bridge' / 'figma_invoke.mjs'
    if not bridge_script.exists():
        print("❌ FAIL: Bridge script missing")
        return False
    
    print("✅ Bridge script exists")
    
    print("\n🎉 SUCCESS: Figma integration appears to be properly configured!")
    print("\nNext steps:")
    print("1. Make sure Figma Desktop is running with a design file open")
    print("2. Run 'npm install' in your opencode-figma directory")
    print("3. You can now use mAgent's figma_* tools")
    
    return True

if __name__ == "__main__":
    verify_figma_setup()