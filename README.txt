RA7IM patch: pre-assessment skill reading and agent continuation limits

Replace these project files:
  assistant/server.py
  tool/agent.py
  tool/registry.py

No skill code is executed by the new read_skill_source_file tool. It reads bounded UTF-8 text only, restricts paths to the selected installed/pending skill root, blocks sensitive filenames, and supports chunked reads.

After replacement, run:
  python -m py_compile assistant/server.py tool/agent.py tool/registry.py

Then run the project's existing test suite. Do not start the server/app until tests pass.
