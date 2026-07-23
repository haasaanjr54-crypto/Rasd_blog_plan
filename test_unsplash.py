# test_unsplash.py
# Quick test to verify Unsplash API key works

import httpx
import os
from dotenv import load_dotenv

load_dotenv(override=True)

ACCESS_KEY = os.getenv("UNSPLASH_ACCESS_KEY", "")

print("\n" + "=" * 60)
print("   UNSPLASH API — CONNECTION TEST")
print("=" * 60)

if not ACCESS_KEY:
    print("\n❌ UNSPLASH_ACCESS_KEY not found in .env!")
    print("   Add this to your .env file:")
    print("   UNSPLASH_ACCESS_KEY=your_access_key_here")
    exit(1)

print(f"\n🔑 Access Key: {ACCESS_KEY[:10]}...{ACCESS_KEY[-4:]}")
print(f"   Length: {len(ACCESS_KEY)} chars")

# Test 1: Simple search
print("\n🧪 Test 1: Searching for 'artificial intelligence'...")

try:
    response = httpx.get(
        "https://api.unsplash.com/search/photos",
        params={
            "query": "artificial intelligence",
            "per_page": 3,
            "orientation": "landscape",
        },
        headers={
            "Authorization": f"Client-ID {ACCESS_KEY}",
            "Accept-Version": "v1",
        },
        timeout=15,
    )

    print(f"   Status: {response.status_code}")

    if response.status_code == 200:
        data = response.json()
        total = data.get("total", 0)
        results = data.get("results", [])
        
        print(f"   ✅ Success! Found {total:,} photos total")
        print(f"   ✅ Got {len(results)} results")
        
        # Show rate limit info
        remaining = response.headers.get("X-Ratelimit-Remaining", "?")
        limit = response.headers.get("X-Ratelimit-Limit", "?")
        print(f"\n📊 Rate Limit: {remaining}/{limit} remaining this hour")
        
        # Show first 3 results
        print(f"\n🖼️  Top 3 results:")
        for i, photo in enumerate(results[:3], 1):
            print(f"\n   {i}. Photo by {photo['user']['name']}")
            print(f"      Description: {photo.get('alt_description', 'N/A')[:60]}")
            print(f"      URL (thumb): {photo['urls']['thumb']}")
            print(f"      URL (regular): {photo['urls']['regular'][:80]}...")
        
        print("\n" + "=" * 60)
        print("   ✅ UNSPLASH IS READY!")
        print("=" * 60 + "\n")
    
    elif response.status_code == 401:
        print("   ❌ 401 Unauthorized — API key is invalid")
        print("   Check your ACCESS KEY at: https://unsplash.com/oauth/applications")
    
    elif response.status_code == 403:
        print("   ❌ 403 Forbidden — Account may not be verified yet")
        print("   Check your email for Unsplash verification")
    
    elif response.status_code == 429:
        print("   ⚠️  429 Rate Limited — Wait 1 hour")
    
    else:
        print(f"   ❌ Unexpected error: {response.status_code}")
        print(f"   Response: {response.text[:200]}")

except httpx.RequestError as e:
    print(f"   ❌ Network error: {e}")
except Exception as e:
    print(f"   ❌ Error: {e}")