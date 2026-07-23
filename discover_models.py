import httpx
import os
from dotenv import load_dotenv

load_dotenv(override=True)

API_KEY = os.getenv("OPENROUTER_API_KEY", "")

print("\n" + "=" * 70)
print("  DISCOVERING FREE MODELS AVAILABLE ON OPENROUTER")
print("=" * 70)

# Fetch the full model list from OpenRouter
try:
    with httpx.Client(timeout=30) as client:
        response = client.get(
            "https://openrouter.ai/api/v1/models",
            headers={"Authorization": f"Bearer {API_KEY}"},
        )
    
    if response.status_code != 200:
        print(f"❌ Failed to fetch models: {response.status_code}")
        print(response.text)
        exit(1)
    
    data = response.json()
    all_models = data.get("data", [])
    print(f"\n📊 Total models on OpenRouter: {len(all_models)}")
    
    # Filter for FREE models (prompt price = 0 AND completion price = 0)
    free_models = []
    for model in all_models:
        pricing = model.get("pricing", {})
        prompt_price = float(pricing.get("prompt", "1"))
        completion_price = float(pricing.get("completion", "1"))
        
        if prompt_price == 0 and completion_price == 0:
            free_models.append({
                "id": model.get("id"),
                "name": model.get("name", ""),
                "context": model.get("context_length", 0),
            })
    
    print(f"🆓 Free models available: {len(free_models)}\n")
    print("=" * 70)
    
    # Sort by context length (largest first = usually better)
    free_models.sort(key=lambda x: x["context"], reverse=True)
    
    # Show all free models
    for i, m in enumerate(free_models, 1):
        print(f"{i:2}. {m['id']}")
        print(f"    Name: {m['name']}")
        print(f"    Context: {m['context']:,} tokens\n")
    
    print("=" * 70)
    print("🧪 NOW TESTING TOP 6 MODELS TO SEE WHICH ACTUALLY WORK...")
    print("=" * 70)
    
    # Test each model with a real API call
    working = []
    for model_info in free_models[:10]:
        model_id = model_info["id"]
        print(f"\nTesting: {model_id}")
        
        try:
            with httpx.Client(timeout=30) as client:
                resp = client.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {API_KEY}",
                        "Content-Type": "application/json",
                        "HTTP-Referer": "https://github.com/blog-planner-agent",
                        "X-Title": "Blog Planner Agent",
                    },
                    json={
                        "model": model_id,
                        "messages": [{"role": "user", "content": "hi"}],
                        "max_tokens": 10,
                    },
                )
            
            if resp.status_code == 200:
                reply = resp.json()["choices"][0]["message"]["content"][:40]
                print(f"   ✅ WORKS! Reply: {reply}")
                working.append(model_id)
            else:
                err = resp.json().get("error", {}).get("message", "Unknown")[:80]
                print(f"   ❌ Failed: {err}")
        except Exception as e:
            print(f"   ❌ Error: {str(e)[:80]}")
    
    # Final recommendation
    print("\n" + "=" * 70)
    print("💡 RECOMMENDED .ENV CONFIGURATION")
    print("=" * 70)
    
    if len(working) >= 1:
        print("\nCopy this into your .env file:\n")
        print(f"PRIMARY_MODEL={working[0]}")
        for i in range(1, min(4, len(working))):
            print(f"FALLBACK_MODEL_{i}={working[i]}")
        if len(working) < 4:
            # Fill remaining with the first working one
            for i in range(len(working), 4):
                print(f"FALLBACK_MODEL_{i}={working[0]}")
    else:
        print("\n❌ NO models worked. Check your account status at:")
        print("   https://openrouter.ai/settings/credits")
    
    print("\n" + "=" * 70 + "\n")
    
except Exception as e:
    print(f"\n❌ Error: {e}")