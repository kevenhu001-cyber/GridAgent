import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "vendor/proliferate/apps/desktop"
PRODUCT = ROOT / "vendor/proliferate/apps/packages/product-client"


def test_gridagent_desktop_brand_identity():
    original = (ROOT / "desktop/branding/gridagent-logo.webp").read_bytes()
    assert (DESKTOP / "public/gridagent-logo.webp").read_bytes() == original
    assert (PRODUCT / "src/assets/gridagent-logo.webp").read_bytes() == original
    config = json.loads((DESKTOP / "src-tauri/tauri.conf.json").read_text(encoding="utf-8"))
    assert config["productName"] == "GridAgent"
    assert config["app"]["windows"][0]["title"] == "GridAgent"
    assert config["bundle"]["publisher"] == "TopoDrive"
    assert "Adex Hu" in config["bundle"]["copyright"]
    assert "gridagent-logo.webp" in (DESKTOP / "index.html").read_text(encoding="utf-8")
    general = PRODUCT / "src/components/settings/panes/GeneralPane.tsx"
    assert all(name in general.read_text(encoding="utf-8") for name in ("GridAgent", "TopoDrive", "Adex Hu"))
