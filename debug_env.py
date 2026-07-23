import os
from pathlib import Path

print("=" * 50)
print("  .ENV DEBUG CHECKER")
print("=" * 50)

# Check 1: Current directory
print(f"\n📂 Current dir: {Path.cwd()}")

# Check 2: .env file exists?
env_path = Path(".env")
print(f"📄 .env exists: {env_path.exists()}")

if env_path.exists():
    print(f"📄 .env size: {env_path.stat().st_size} bytes")
    print(f"\n📄 .env content:")
    print("-" * 30)
    content = env_path.read_text(encoding='utf-8-sig')  # utf-8-sig handles BOM
    for i, line in enumerate(content.splitlines(), 1):
        if 'API_KEY' in line:
            # Mask the key for security
            parts = line.split('=', 1)
            if len(parts) == 2 and parts[1].strip():
                masked = parts[1][:8] + '...' + parts[1][-4:] if len(parts[1]) > 12 else '***'
                print(f"  Line {i}: {parts[0]}={masked}")
            else:
                print(f"  Line {i}: {line}  ← ⚠️  EMPTY VALUE!")
        else:
            print(f"  Line {i}: {line}")
    print("-" * 30)

# Check 3: Try loading with dotenv
print("\n🔄 Testing python-dotenv load...")
try:
    from dotenv import load_dotenv
    load_dotenv(override=True)
    key = os.getenv("OPENROUTER_API_KEY", "")
    if key and key != "your_openrouter_api_key_here":
        print(f"✅ Key loaded! Starts with: {key[:12]}...")
    elif key == "your_openrouter_api_key_here":
        print("⚠️  Key is still the placeholder - please replace it!")
    else:
        print("❌ Key is EMPTY after loading .env")
except ImportError:
    print("❌ python-dotenv not installed!")
    print("   Run: pip install python-dotenv")

print("\n" + "=" * 50)
