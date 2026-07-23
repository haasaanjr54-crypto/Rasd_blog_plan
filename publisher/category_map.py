# publisher/category_map.py
# Maps blog planner categories to backend vertical enum values.

CATEGORY_TO_VERTICAL = {
    # AI & Machine Learning
    "ai": "ai_adoption",
    "ai & machine learning": "ai_adoption",
    "artificial intelligence": "ai_adoption",
    "machine learning": "ai_adoption",
    "deep learning": "ai_adoption",
    "llm": "ai_adoption",
    "generative ai": "ai_adoption",
    "gen ai": "ai_adoption",

    # Software Development
    "software development": "software_development",
    "programming": "software_development",
    "web development": "software_development",
    "mobile development": "software_development",
    "devops": "software_development",
    "cloud computing": "software_development",
    "api": "software_development",
    "open source": "software_development",

    # Cybersecurity
    "cybersecurity": "software_development",
    "security": "software_development",
    "infosec": "software_development",

    # Saudi Digital Transformation
    "saudi arabia": "saudi_digital_transformation",
    "digital transformation": "saudi_digital_transformation",
    "vision 2030": "saudi_digital_transformation",
    "government tech": "saudi_digital_transformation",

    # Startup & Product
    "startup": "startup_product_strategy",
    "product strategy": "startup_product_strategy",
    "entrepreneurship": "startup_product_strategy",
    "venture capital": "startup_product_strategy",

    # SaaS
    "saas": "saas_growth",
    "software as a service": "saas_growth",
    "subscription": "saas_growth",

    # E-commerce
    "e-commerce": "ecommerce_tech",
    "ecommerce": "ecommerce_tech",
    "online retail": "ecommerce_tech",
    "fintech": "ecommerce_tech",

    # Marketing
    "marketing": "marketing_automation",
    "digital marketing": "marketing_automation",
    "seo": "marketing_automation",
    "content marketing": "marketing_automation",
    "social media": "marketing_automation",

    # Enterprise
    "enterprise": "enterprise_systems",
    "crm": "enterprise_systems",
    "erp": "enterprise_systems",
    "business intelligence": "enterprise_systems",
    "data analytics": "enterprise_systems",

    # Technology News (fallback)
    "technology news": "ai_adoption",
    "tech news": "ai_adoption",
    "technology": "ai_adoption",
    "tech": "ai_adoption",
}

DEFAULT_VERTICAL = "ai_adoption"


def map_category_to_vertical(category_en: str) -> str:
    """
    Map a blog planner category string to a backend vertical enum value.

    Args:
        category_en: English category name from blog planner (e.g., "AI & Machine Learning")

    Returns:
        One of the 8 backend vertical enum values
    """
    if not category_en:
        return DEFAULT_VERTICAL

    normalized = category_en.lower().strip()
    return CATEGORY_TO_VERTICAL.get(normalized, DEFAULT_VERTICAL)
