import os
import json
from pathlib import Path

def test_web_app_structure():
    base_dir = Path(__file__).parent.parent / "web"
    assert base_dir.exists()
    
    pkg_json_path = base_dir / "package.json"
    assert pkg_json_path.exists()
    
    with open(pkg_json_path) as f:
        pkg = json.load(f)
    assert pkg["name"] == "brain-llm-web"
    assert "devDependencies" in pkg
    assert "svelte" in pkg["devDependencies"]
    assert "@sveltejs/kit" in pkg["devDependencies"]
    
    # Check routes
    routes_dir = base_dir / "src" / "routes"
    assert (routes_dir / "+page.svelte").exists()
    assert (routes_dir / "conversations" / "+page.svelte").exists()
    assert (routes_dir / "conversations" / "[id]" / "+page.svelte").exists()
    assert (routes_dir / "stats" / "+page.svelte").exists()
    
    # Check components
    comp_dir = base_dir / "src" / "lib" / "components"
    assert (comp_dir / "Navbar.svelte").exists()
    assert (comp_dir / "MarkdownViewer.svelte").exists()
    assert (comp_dir / "PlatformBadge.svelte").exists()
    
    # Check build output
    build_dir = base_dir / "build"
    assert build_dir.exists(), "Web app must be built with pnpm run build"
    assert (build_dir / "index.js").exists()


def test_pricing_model_matching():
    import subprocess
    script = """
import fs from 'fs';
const LITELLM = JSON.parse(fs.readFileSync('apps/llm-archive/web/src/lib/litellm-prices.json', 'utf8'));
const TABLE = LITELLM.models;

const PROVIDER_PREFIXES = ['anthropic', 'openai', 'deepseek', 'gemini', 'xai', 'mistral', 'groq', 'openrouter'];
const EXTENDED_PREFIXES = [
  ...PROVIDER_PREFIXES,
  'openrouter/anthropic',
  'openrouter/openai',
  'openrouter/google',
  'openrouter/deepseek',
  'openrouter/x-ai'
];

function getPricingForModel(modelName, platform) {
  const raw = (modelName || '').toLowerCase().trim();
  if (!raw) return null;
  if (raw.startsWith('ollama') || raw.startsWith('local') || (platform || '').toLowerCase() === 'ollama') {
    return { id: 'local' };
  }
  if (TABLE[raw]) return { id: raw };

  const stripped = raw.replace(/\\s*\\([^)]*\\)/g, '').replace(/\\s*\\[[^\\]]*\\]/g, '').trim();
  const slug = stripped.replace(/[\\s_]+/g, '-').replace(/-+/g, '-').replace(/^-+|-+$/g, '');
  const noThinking = slug.replace(/-thinking$/, '');
  const undated = noThinking.replace(/-\\d{8}$/, '').replace(/-latest$/, '');

  const baseForms = new Set([raw, stripped, slug, noThinking, undated]);
  for (const b of [...baseForms]) {
    baseForms.add(b.replace(/(\\d+)-(\\d+)/g, '$1.$2'));
    baseForms.add(b.replace(/(\\d+)\\.(\\d+)/g, '$1-$2'));
  }

  const names = new Set();
  for (const b of baseForms) {
    if (!b) continue;
    names.add(b);
    names.add(b.replace(/^models\\//, ''));
    if (b.includes('/')) {
      names.add(b.slice(b.indexOf('/') + 1));
      names.add(b.slice(b.lastIndexOf('/') + 1));
    }
  }

  const plat = (platform || '').toLowerCase();
  if (plat === 'antigravity' || plat === 'gemini') {
    for (const n of [...names].filter(n => !n.startsWith('gemini-') && !n.includes('/'))) {
      names.add('gemini-' + n);
    }
  }

  for (const n of names) {
    if (TABLE[n]) return { id: n };
  }
  for (const p of EXTENDED_PREFIXES) {
    for (const n of names) {
      if (TABLE[`${p}/${n}`]) return { id: `${p}/${n}` };
    }
  }
  return null;
}

const match = getPricingForModel('Gemini 3.8 Flash (High)', 'antigravity');
if (!match || match.id !== 'gemini/gemini-3.8-flash') {
  process.exit(1);
}
"""
    res = subprocess.run(["node", "-e", script], capture_output=True, text=True)
    assert res.returncode == 0, f"Node script failed: {res.stderr}"
