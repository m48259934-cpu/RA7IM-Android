RA7IM AI — UI Redesign Update
================================

This package contains the redesigned Android WebView interface.

Included:
- app/src/main/assets/index.html (redesigned chat UI)
- MainActivity.java, FileChooserClient.java, AndroidManifest.xml (unchanged copies from supplied source)

Design changes:
- Unified charcoal/black surface inspired by the ChatGPT conversation layout.
- Larger, readable composer controls.
- Transparent dark textarea forced across Android WebView focus states to prevent a white input field.
- Plus attachment menu integrated into the composer with larger audio/ZIP choices.
- Dedicated microphone button. It uses Web Speech Recognition when the WebView exposes it;
  if not supported, it focuses the keyboard and tells the user to use the keyboard's dictation mic.
- The configured RA7IM model endpoint (OpenAI-compatible Chat Completions), saved chats,
  skill/audio upload routes, approval routes, Markdown rendering, and response action functions are preserved.

Install source on the phone:
1. Copy this ZIP to /storage/emulated/0/Download/.
2. In Termux:
   cd ~/RA7IM_Explainer_Studio
   unzip -o /storage/emulated/0/Download/RA7IM-ChatGPT-Style-Redesign.zip -d .
3. Verify JavaScript:
   python - <<'PY'
   from pathlib import Path
   import re
   h=Path("app/src/main/assets/index.html").read_text()
   Path(".tmp/ra7im-check.js").write_text("\n".join(re.findall(r'<script\\b[^>]*>([\\s\\S]*?)</script\\s*>',h,re.I)))
   PY
   node --check .tmp/ra7im-check.js

4. Build and sign the APK (uses your existing base APK and keystore):
   python tools/build_ui_apk.py
   Enter the keystore password only in Termux when requested.
   The script verifies the signature and copies the APK into Download.

This package is source plus a local build script; it does not contain an APK or keystore.
Do not uninstall the existing app before installing the signed update.
