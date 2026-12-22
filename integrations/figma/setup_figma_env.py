#!/usr/bin/env python3
"""
Script to help configure Figma integration for mAgent.
This script verifies the setup and provides instructions.
"""

import os
from pathlib import Path

def check_figma_setup():
    """Check if Figma integration is properly configured."""
    
    # Check if MAGENT_FIGMA_ROOT is set
    figma_root = os.environ.get('MAGENT_FIGMA_ROOT', '')
    
    print("=== Figma Integration Setup Check ===")
    
    if not figma_root:
        print("❌ MAGENT_FIGMA_ROOT environment variable is NOT set")
        print("   Set it to the folder of your opencode-figma clone")
        return False
    else:
        print(f"✅ MAGENT_FIGMA_ROOT is set to: {figma_root}")
        
        # Check if the path exists and has required files
        root_path = Path(figma_root)
        if not root_path.exists():
            print("❌ The path does not exist")
            return False
            
        if not (root_path / 'src' / 'index.js').exists():
            print("❌ Missing src/index.js - this is required for Figma integration")
            return False
            
        if not (root_path / 'package.json').exists():
            print("❌ Missing package.json - npm install may be needed")
            return False
            
        print("✅ Required files found in the opencode-figma directory")
        
        # Check if node is available
        import shutil
        node_path = shutil.which('node')
        if not node_path:
            print("❌ Node.js not found in PATH - required for Figma tools")
            return False
        else:
            print(f"✅ Node.js found at: {node_path}")
            
        print("\n=== Next Steps ===")
        print("1. Make sure Figma Desktop is running with a design file open")
        print("2. Run 'npm install' in your opencode-figma directory")
        print("3. Then you can use mAgent's figma_* tools")
        
        return True

if __name__ == "__main__":
    check_figma_setup()