"""
browser/stealth.py — Anti-Bot JS Injection

ONE JOB:
    Inject JavaScript into every page BEFORE it loads so bot detectors
    (Cloudflare, DataDome, PerimeterX) never see Playwright's real fingerprint.

HOW IT WORKS:
    context.add_init_script() registers our JS to run automatically
    on every single page load, before any website code executes.
    Like putting on a human costume BEFORE walking through the door.

WHAT WE PATCH:
    - navigator.webdriver        → delete (undefined = human)
    - navigator.plugins          → fake 3 real Chrome plugins
    - window.chrome              → add realistic chrome object
    - navigator.languages        → ['en-US', 'en']
    - navigator.platform         → 'Win32'
    - navigator.hardwareConcurrency → 8 cores (realistic)
    - navigator.deviceMemory     → 8 GB (realistic)
    - WebGL vendor/renderer      → fake Intel GPU strings
"""

import logging
from playwright.async_api import BrowserContext

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# THE STEALTH JS BUNDLE
# Written as a raw string — easy to read and modify
# Wrapped in an IIFE (immediately invoked function) so our
# variables don't leak into the page's global scope
# ─────────────────────────────────────────────

STEALTH_JS = """
(function() {
  'use strict';

  // ── PATCH 1: navigator.webdriver ──────────────────────────────────────
  // Playwright sets this to true — the single biggest bot signal.
  // Real Chrome: this property doesn't exist at all (undefined).
  // We delete it completely, not set to false — false is still suspicious.
  Object.defineProperty(navigator, 'webdriver', {
    get: () => undefined,
    configurable: true,
  });

  // ── PATCH 2: navigator.plugins ────────────────────────────────────────
  // Real Chrome has 3 built-in plugins.
  // Playwright shows an empty list — instant bot signal.
  // We fake the exact same 3 plugins real Chrome reports.
  const fakePlugins = [
    {
      name: 'Chrome PDF Plugin',
      filename: 'internal-pdf-viewer',
      description: 'Portable Document Format'
    },
    {
      name: 'Chrome PDF Viewer',
      filename: 'mhjfbmdgcfjbbpaeojofohoefgiehjai',
      description: ''
    },
    {
      name: 'Native Client',
      filename: 'internal-nacl-plugin',
      description: ''
    },
  ];

  // PluginArray is read-only normally, so we override the entire getter
  Object.defineProperty(navigator, 'plugins', {
    get: () => {
      // Build a fake PluginArray that looks exactly like the real thing
      const arr = Object.create(PluginArray.prototype);
      fakePlugins.forEach((p, i) => {
        const plugin = Object.create(Plugin.prototype);
        Object.defineProperties(plugin, {
          name:        { value: p.name,        enumerable: true },
          filename:    { value: p.filename,    enumerable: true },
          description: { value: p.description, enumerable: true },
          length:      { value: 0,             enumerable: true },
        });
        arr[i] = plugin;
        arr[p.name] = plugin;
      });
      Object.defineProperty(arr, 'length', { value: fakePlugins.length });
      return arr;
    },
    configurable: true,
  });

  // ── PATCH 3: window.chrome ────────────────────────────────────────────
  // Real Chrome exposes window.chrome with specific subkeys.
  // Headless Playwright has none of this — detectors check for it immediately.
  // We add a minimal but realistic chrome object.
  if (!window.chrome) {
    window.chrome = {
      // chrome.app is checked by many detector scripts
      app: {
        isInstalled: false,
        InstallState: {
          DISABLED:      'disabled',
          INSTALLED:     'installed',
          NOT_INSTALLED: 'not_installed'
        },
        RunningState: {
          CANNOT_RUN:   'cannot_run',
          READY_TO_RUN: 'ready_to_run',
          RUNNING:      'running'
        },
      },
      // chrome.runtime is checked to verify extension support
      runtime: {
        id:          undefined,
        connect:     () => {},
        sendMessage: () => {},
        getManifest: () => ({}),
      },
      // chrome.loadTimes() is a real Chrome-only function
      loadTimes: () => ({
        commitLoadTime:         performance.now() / 1000,
        connectionInfo:         'http/1.1',
        finishDocumentLoadTime: 0,
        finishLoadTime:         0,
        firstPaintAfterLoadTime: 0,
        navigationType:         'Other',
        npnNegotiatedProtocol:  'unknown',
        requestTime:            0,
        startLoadTime:          performance.now() / 1000,
        wasAlternateProtocolAvailable: false,
        wasFetchedViaSpdy:      false,
        wasNpnNegotiated:       false,
      }),
      csi: () => ({
        pageT:      performance.now(),
        startE:     Date.now(),
        onloadT:    performance.now(),
        tran:       15,
      }),
    };
  }

  // ── PATCH 4: navigator.languages ─────────────────────────────────────
  // Empty or wrong language arrays are a common bot signal.
  // Must match the locale we set in engine.py (en-US).
  Object.defineProperty(navigator, 'languages', {
    get: () => ['en-US', 'en'],
    configurable: true,
  });

  // ── PATCH 5: navigator.platform ──────────────────────────────────────
  // Must match the OS implied by our User-Agent string.
  // We use Windows UA in engine.py so platform must be Win32.
  Object.defineProperty(navigator, 'platform', {
    get: () => 'Win32',
    configurable: true,
  });

  // ── PATCH 6: navigator.hardwareConcurrency ───────────────────────────
  // 0 or 1 CPU cores = obvious bot/VM signal.
  // Real developer machines show 8 or 16.
  Object.defineProperty(navigator, 'hardwareConcurrency', {
    get: () => 8,
    configurable: true,
  });

  // ── PATCH 7: navigator.deviceMemory ──────────────────────────────────
  // Bots and VMs often report 0 or 1 GB.
  // Real machines show 4, 8, or 16 GB.
  Object.defineProperty(navigator, 'deviceMemory', {
    get: () => 8,
    configurable: true,
  });

  // ── PATCH 8: WebGL vendor and renderer ───────────────────────────────
  // WebGL exposes your graphics card info.
  // Headless Chrome reports ANGLE or SwiftShader — obvious virtual GPU signals.
  // We override getParameter() to return realistic Intel GPU strings.
  const originalGetParameter = WebGLRenderingContext.prototype.getParameter;
  WebGLRenderingContext.prototype.getParameter = function(parameter) {

    // UNMASKED_VENDOR_WEBGL
    if (parameter === 37445) {
      return 'Intel Inc.';
    }
    // UNMASKED_RENDERER_WEBGL
    if (parameter === 37446) {
      return 'Intel Iris OpenGL Engine';
    }

    // Everything else — pass through to real implementation
    return originalGetParameter.call(this, parameter);
  };

})();
"""


# ─────────────────────────────────────────────
# THE ONE PUBLIC FUNCTION
# Called by engine.py when creating a new context
# ─────────────────────────────────────────────

async def inject_stealth_scripts(context: BrowserContext) -> None:
    """
    Register stealth JS on a BrowserContext.

    This runs ONCE per context — but Playwright automatically
    re-injects it on every page load within that context.
    So we never have to think about it again after this call.

    Called from engine.py → _create_context_and_page()
    """
    await context.add_init_script(STEALTH_JS)
    logger.debug("Stealth scripts registered on context — will run on every page load")