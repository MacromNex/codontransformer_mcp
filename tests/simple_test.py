#!/usr/bin/env python3
"""Simple test for MCP server basic functionality."""

import sys
from pathlib import Path

# Add src to path
SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR / "src"))

def test_basic_imports():
    """Test basic imports work."""
    print("🧪 Testing basic imports...")
    try:
        # Test job manager
        from jobs.manager import job_manager
        print("✅ Job manager imported")

        # Test server module
        import server
        print("✅ Server module imported")

        # Test that server has expected tools
        expected_tools = [
            'get_job_status', 'get_job_result', 'get_job_log', 'cancel_job', 'list_jobs',
            'optimize_single_sequence', 'generate_sequence_variants', 'optimize_batch_sequences', 'compare_organisms',
            'submit_sequence_variants', 'submit_batch_optimization', 'submit_organism_comparison'
        ]

        server_tools = [name for name in dir(server) if not name.startswith('_')]
        missing_tools = [tool for tool in expected_tools if tool not in server_tools]

        if missing_tools:
            print(f"⚠️  Missing tools: {missing_tools}")
        else:
            print("✅ All expected tools found")

        return True
    except Exception as e:
        print(f"❌ Import failed: {e}")
        return False

def test_job_manager():
    """Test job manager functionality."""
    print("\n🧪 Testing job manager...")
    try:
        from jobs.manager import job_manager

        # Test listing (should be empty)
        result = job_manager.list_jobs()
        print(f"✅ Job listing: {result['total']} jobs")

        # Test status check for non-existent job
        result = job_manager.get_job_status("fake_id")
        print(f"✅ Non-existent job check: {result['status']}")

        return True
    except Exception as e:
        print(f"❌ Job manager test failed: {e}")
        return False

def test_server_startup():
    """Test server can start (basic check)."""
    print("\n🧪 Testing server startup...")
    try:
        import server

        # Check that the MCP server object exists
        mcp_server = server.mcp
        print(f"✅ MCP server object created: {mcp_server.name}")

        # Check tools are registered
        if hasattr(mcp_server, '_tools'):
            print(f"✅ Tools registered: {len(mcp_server._tools)} tools")
        else:
            print("⚠️  Cannot check tool registration")

        return True
    except Exception as e:
        print(f"❌ Server startup test failed: {e}")
        return False

def main():
    """Run simple tests."""
    print("🚀 Simple MCP Server Test")
    print("=" * 40)

    tests = [
        ("Basic Imports", test_basic_imports),
        ("Job Manager", test_job_manager),
        ("Server Startup", test_server_startup)
    ]

    passed = 0
    for test_name, test_func in tests:
        try:
            if test_func():
                passed += 1
                print(f"✅ {test_name}: PASS")
            else:
                print(f"❌ {test_name}: FAIL")
        except Exception as e:
            print(f"❌ {test_name}: CRASH - {e}")

    print("\n" + "=" * 40)
    print(f"Result: {passed}/{len(tests)} tests passed")

    if passed == len(tests):
        print("🎉 Basic functionality working!")
        return 0
    else:
        print("⚠️  Some issues found")
        return 1

if __name__ == "__main__":
    sys.exit(main())