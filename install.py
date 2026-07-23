# install.py
# Smart installer for Blog Planner Agent
# Run this ONCE to set up everything:  python install.py

import sys
import subprocess
import importlib
import os
from pathlib import Path


# ============================================================
# COLORS FOR TERMINAL (no rich yet, it might not be installed)
# ============================================================
class Colors:
    GREEN  = "\033[92m"
    RED    = "\033[91m"
    YELLOW = "\033[93m"
    BLUE   = "\033[94m"
    CYAN   = "\033[96m"
    BOLD   = "\033[1m"
    RESET  = "\033[0m"

def green(text):  return f"{Colors.GREEN}{text}{Colors.RESET}"
def red(text):    return f"{Colors.RED}{text}{Colors.RESET}"
def yellow(text): return f"{Colors.YELLOW}{text}{Colors.RESET}"
def blue(text):   return f"{Colors.BLUE}{text}{Colors.RESET}"
def cyan(text):   return f"{Colors.CYAN}{text}{Colors.RESET}"
def bold(text):   return f"{Colors.BOLD}{text}{Colors.RESET}"


# ============================================================
# ALL PACKAGES WE NEED
# Each entry: (pip_name, import_name, description)
# ============================================================
REQUIRED_PACKAGES = [
    # pip install name      # import name          # description
    ("httpx",               "httpx",               "HTTP client for API calls & scraping"),
    ("beautifulsoup4",      "bs4",                 "HTML parser for web scraping"),
    ("lxml",                "lxml",                "Fast XML/HTML parser"),
    ("python-dotenv",       "dotenv",              "Load .env config files"),
    ("rich",                "rich",                "Beautiful terminal UI"),
    ("markdownify",         "markdownify",         "Convert HTML to Markdown"),
    ("Jinja2",              "jinja2",              "HTML template engine"),
    ("python-slugify",      "slugify",             "Generate URL slugs from text"),
]


# ============================================================
# FOLDERS TO CREATE
# ============================================================
REQUIRED_FOLDERS = [
    "llm",
    "scrapers",
    "ranker",
    "research",
    "writer",
    "seo",
    "utils",
    "templates",
    "output",
]


# ============================================================
# HELPER FUNCTIONS
# ============================================================
def print_header():
    print("\n" + "=" * 60)
    print(bold("   BLOG PLANNER AGENT — INSTALLER"))
    print("=" * 60 + "\n")


def print_section(title: str):
    print(f"\n{cyan(bold(f'▶ {title}'))}")
    print("-" * 40)


def check_python_version() -> bool:
    """Make sure Python 3.10+ is being used."""
    version = sys.version_info
    version_str = f"{version.major}.{version.minor}.{version.micro}"

    if version.major < 3 or (version.major == 3 and version.minor < 10):
        print(red(f"  ✗ Python {version_str} is too old"))
        print(yellow("    Please install Python 3.10 or newer"))
        print(yellow("    Download: https://www.python.org/downloads/"))
        return False
    else:
        print(green(f"  ✓ Python {version_str} — OK"))
        return True


def check_pip() -> bool:
    """Make sure pip is available."""
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "--version"],
            capture_output=True,
            check=True,
        )
        print(green("  ✓ pip — OK"))
        return True
    except subprocess.CalledProcessError:
        print(red("  ✗ pip not found"))
        print(yellow("    Try: python -m ensurepip --upgrade"))
        return False


def is_package_installed(import_name: str) -> bool:
    """Check if a package can be imported (already installed)."""
    try:
        importlib.import_module(import_name)
        return True
    except ImportError:
        return False


def install_package(pip_name: str) -> bool:
    """
    Install a single package using pip.

    Returns:
        True if installed successfully, False otherwise
    """
    try:
        result = subprocess.run(
            [
                sys.executable, "-m", "pip", "install",
                pip_name,
                "--quiet",          # suppress pip output
                "--no-warn-script-location",
            ],
            capture_output=True,
            text=True,
            timeout=120,            # 2 min max per package
        )

        if result.returncode == 0:
            return True
        else:
            return False

    except subprocess.TimeoutExpired:
        return False
    except Exception:
        return False


def install_from_requirements() -> bool:
    """
    Install all packages from requirements.txt at once.
    Faster than installing one by one.

    Returns:
        True if successful
    """
    req_file = Path("requirements.txt")
    if not req_file.exists():
        return False

    try:
        result = subprocess.run(
            [
                sys.executable, "-m", "pip", "install",
                "-r", "requirements.txt",
                "--quiet",
            ],
            capture_output=True,
            text=True,
            timeout=300,            # 5 min max for all packages
        )
        return result.returncode == 0
    except Exception:
        return False


def create_folders():
    """Create all required project folders with __init__.py files."""
    for folder in REQUIRED_FOLDERS:
        folder_path = Path(folder)

        # Create folder
        folder_path.mkdir(exist_ok=True)

        # Add __init__.py for Python packages (not output/templates)
        if folder not in ["output", "templates"]:
            init_file = folder_path / "__init__.py"
            if not init_file.exists():
                init_file.write_text(f"# {folder}/__init__.py\n")

    print(green(f"  ✓ Created {len(REQUIRED_FOLDERS)} project folders"))


def create_env_file():
    """Copy .env.example to .env if .env doesn't exist."""
    env_file = Path(".env")
    env_example = Path(".env.example")

    if env_file.exists():
        print(yellow("  ⚠ .env file already exists — skipping"))
        return

    if env_example.exists():
        # Copy the example file
        env_file.write_text(env_example.read_text())
        print(green("  ✓ Created .env from .env.example"))
    else:
        # Create a minimal .env file
        env_content = """# Blog Planner Agent Configuration
# Get your free API key from: https://openrouter.ai/keys
OPENROUTER_API_KEY=your_openrouter_api_key_here

# Models (free tier)
PRIMARY_MODEL=meta-llama/llama-4-maverick:free
FALLBACK_MODEL_1=deepseek/deepseek-chat-v3-0324:free
FALLBACK_MODEL_2=google/gemini-2.0-flash-exp:free
FALLBACK_MODEL_3=qwen/qwen3-235b-a22b:free
"""
        env_file.write_text(env_content)
        print(green("  ✓ Created .env file"))

    print(yellow("  ⚠ Remember to add your OpenRouter API key to .env!"))


def check_env_key() -> tuple[bool, bool]:
    """Check if API keys have been set in .env.

    Returns:
        (openrouter_set, nara_set)
    """
    env_file = Path(".env")
    if not env_file.exists():
        return False, False

    openrouter_set = False
    nara_set = False

    content = env_file.read_text()
    for line in content.splitlines():
        if line.startswith("OPENROUTER_API_KEY="):
            value = line.split("=", 1)[1].strip()
            if value and value != "your_openrouter_api_key_here":
                openrouter_set = True
        elif line.startswith("NARA_API_KEY="):
            value = line.split("=", 1)[1].strip()
            if value and value != "your_nara_api_key_here":
                nara_set = True
    return openrouter_set, nara_set


def run_verification() -> dict[str, bool]:
    """
    Verify all packages are correctly installed by importing them.

    Returns:
        Dictionary of {package_name: is_working}
    """
    results = {}

    for pip_name, import_name, description in REQUIRED_PACKAGES:
        try:
            importlib.import_module(import_name)
            results[pip_name] = True
        except ImportError:
            results[pip_name] = False

    return results


def print_next_steps(openrouter_set: bool, nara_set: bool):
    """Print what to do next after installation."""
    print(f"\n{'=' * 60}")
    print(bold("   NEXT STEPS"))
    print("=" * 60)

    step = 1

    # Determine which provider is in use
    provider = os.getenv("LLM_PROVIDER", "openrouter")
    needs_openrouter = provider in ("openrouter", "chain")
    needs_nara = provider in ("nara", "chain")

    if needs_openrouter and not openrouter_set:
        print(f"\n  {bold(f'Step {step}:')} Add your OpenRouter API key")
        print(f"  {yellow('→')} Get free key: {cyan('https://openrouter.ai/keys')}")
        print(f"  {yellow('→')} Open {bold('.env')} and replace:")
        print(f"      {red('OPENROUTER_API_KEY=your_openrouter_api_key_here')}")
        print(f"      with your actual key:")
        print(f"      {green('OPENROUTER_API_KEY=sk-or-v1-...')}")
        step += 1

    if needs_nara and not nara_set:
        print(f"\n  {bold(f'Step {step}:')} Add your Nara Router API key")
        print(f"  {yellow('→')} Get key: {cyan('https://router.bynara.id/docs')}")
        print(f"  {yellow('→')} Open {bold('.env')} and replace:")
        print(f"      {red('NARA_API_KEY=your_nara_api_key_here')}")
        print(f"      with your actual key:")
        print(f"      {green('NARA_API_KEY=sk-nry-...')}")
        step += 1

    if provider == "chain":
        print(f"\n  {bold(f'Step {step}:')} Configure your model chain")
        print(f"  {yellow('→')} Open {bold('.env')} and set MODEL_CHAIN:")
        print(f"      {green('MODEL_CHAIN=nara/nemotron-3-ultra, openrouter/meta-llama/llama-4-maverick:free')}")
        step += 1

    print(f"\n  {bold(f'Step {step}:')} Test the LLM connection")
    if provider == "nara":
        print(f"  {yellow('→')} Run: {cyan('python llm/nara_router_client.py')}")
    else:
        print(f"  {yellow('→')} Run: {cyan('python llm/openrouter_client.py')}")
    step += 1

    print(f"\n  {bold(f'Step {step}:')} Start the agent")
    print(f"  {yellow('→')} Run: {cyan('python main.py')}")

    print(f"\n{'=' * 60}\n")


# ============================================================
# MAIN INSTALLER
# ============================================================
def main():
    print_header()

    all_good = True

    # --------------------------------------------------------
    # STEP 1: Check Python version
    # --------------------------------------------------------
    print_section("Checking Python Version")
    if not check_python_version():
        print(red("\n✗ Cannot continue — Python 3.10+ required"))
        sys.exit(1)

    if not check_pip():
        print(red("\n✗ Cannot continue — pip is required"))
        sys.exit(1)

    # --------------------------------------------------------
    # STEP 2: Install packages
    # --------------------------------------------------------
    print_section("Installing Packages")

    # First try: install all at once from requirements.txt
    print("  Installing from requirements.txt...")

    if Path("requirements.txt").exists():
        bulk_success = install_from_requirements()

        if bulk_success:
            print(green("  ✓ All packages installed successfully"))
        else:
            print(yellow("  ⚠ Bulk install had issues — trying one by one..."))

            # Second try: install packages individually
            failed = []
            for pip_name, import_name, description in REQUIRED_PACKAGES:
                if is_package_installed(import_name):
                    print(green(f"  ✓ {pip_name:<20} already installed"))
                    continue

                print(f"  Installing {pip_name}...", end="", flush=True)
                success = install_package(pip_name)

                if success:
                    print(green(" ✓"))
                else:
                    print(red(" ✗ FAILED"))
                    failed.append(pip_name)
                    all_good = False

            if failed:
                print(red(f"\n  ✗ Failed to install: {', '.join(failed)}"))
                print(yellow("  Try manually: pip install " + " ".join(failed)))
    else:
        print(yellow("  ⚠ requirements.txt not found — installing packages manually..."))
        failed = []
        for pip_name, import_name, description in REQUIRED_PACKAGES:
            print(f"  Installing {pip_name}...", end="", flush=True)
            success = install_package(pip_name)
            if success:
                print(green(" ✓"))
            else:
                print(red(" ✗"))
                failed.append(pip_name)

        if failed:
            print(red(f"\n  Failed: {', '.join(failed)}"))
            all_good = False

    # --------------------------------------------------------
    # STEP 3: Verify all imports work
    # --------------------------------------------------------
    print_section("Verifying Installations")

    verification = run_verification()
    all_verified = True

    for pip_name, import_name, description in REQUIRED_PACKAGES:
        working = verification.get(pip_name, False)
        status = green(f"✓ {pip_name:<20}") if working else red(f"✗ {pip_name:<20}")
        print(f"  {status} {description}")
        if not working:
            all_verified = False
            all_good = False

    # --------------------------------------------------------
    # STEP 4: Create project folders
    # --------------------------------------------------------
    print_section("Creating Project Structure")
    create_folders()

    # Show folder structure
    print(f"\n  {bold('Project folders:')}")
    for folder in REQUIRED_FOLDERS:
        icon = "📁"
        print(f"    {icon} {folder}/")

    # --------------------------------------------------------
    # STEP 5: Create .env file
    # --------------------------------------------------------
    print_section("Setting Up Configuration")
    create_env_file()

    # Check if API keys are already set
    openrouter_set, nara_set = check_env_key()
    if openrouter_set:
        print(green("  ✓ OpenRouter API key is configured"))
    else:
        print(yellow("  ⚠ OpenRouter API key not set yet"))
    if nara_set:
        print(green("  ✓ Nara Router API key is configured"))
    else:
        print(yellow("  ⚠ Nara Router API key not set yet"))

    # --------------------------------------------------------
    # FINAL SUMMARY
    # --------------------------------------------------------
    print(f"\n{'=' * 60}")
    print(bold("   INSTALLATION SUMMARY"))
    print("=" * 60)

    if all_good and all_verified:
        print(green(f"\n  ✅ Installation complete! Everything is ready."))
    else:
        print(yellow(f"\n  ⚠ Installation finished with some warnings."))
        print(yellow("    Check the errors above and fix manually if needed."))

    # Package summary table
    total = len(REQUIRED_PACKAGES)
    passed = sum(1 for v in verification.values() if v)
    failed_count = total - passed

    print(f"\n  Packages : {green(f'{passed}/{total} installed')}", end="")
    if failed_count > 0:
        print(f" {red(f'({failed_count} failed)')}", end="")
    print()

    print(f"  Folders  : {green(f'{len(REQUIRED_FOLDERS)} created')}")
    config_status = "ready" if (openrouter_set or nara_set) else "needs API key"
    print(f"  Config   : {green(f'.env {config_status}') if (openrouter_set or nara_set) else yellow(f'.env {config_status}')}")

    # Show next steps
    print_next_steps(openrouter_set, nara_set)


if __name__ == "__main__":
    main()