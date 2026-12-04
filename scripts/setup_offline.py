"""One-time setup. Needs the internet once; afterwards the application runs offline.

    python scripts/setup_offline.py            install what is missing
    python scripts/setup_offline.py --check    only say whether everything is there
"""
import argparse
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODULES = ["flask", "bcrypt", "plotly", "dotenv", "numpy", "pandas", "scipy", "sklearn",
           "nltk", "matplotlib", "pytest"]
NLTK_DATA = ["stopwords", "wordnet"]


def missing_modules():
    return [name for name in MODULES if importlib.util.find_spec(name) is None]


def has_corpus(name):
    import nltk
    for path in (f"corpora/{name}", f"corpora/{name}.zip"):
        try:
            nltk.data.find(path)
            return True
        except LookupError:
            pass
    return False


def missing():
    packages = missing_modules()
    if packages:
        return packages
    return [name for name in NLTK_DATA if not has_corpus(name)]


def install():
    if missing_modules():
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r",
                               str(ROOT / "requirements.txt")])
        importlib.invalidate_caches()
    import nltk
    for name in NLTK_DATA:
        if not has_corpus(name):
            # NLTK_DATA lets an online host keep the data inside the project folder.
            nltk.download(name, download_dir=os.getenv("NLTK_DATA"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    if not parser.parse_args().check:
        install()
    left = missing()
    if left:
        sys.exit("Still missing: " + ", ".join(left) + ". Connect to the internet and run "
                 "python scripts/setup_offline.py")
    print("Everything needed is installed. The application can run without the internet.")


if __name__ == "__main__":
    main()
