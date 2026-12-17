import importlib.util
import re
import importlib.metadata
import platform
import shutil
import subprocess
import sys
import os


DEPENDENCY_PROBES = {
    "ffmpeg": {"type": "executable", "names": ["ffmpeg"], "version_args": ["-version"]},
    "ffprobe": {"type": "executable", "names": ["ffprobe"], "version_args": ["-version"]},
    "cairosvg": {"type": "module", "module": "cairosvg"},
    "pillow": {"type": "module", "module": "PIL"},
    "python": {"type": "runtime"},
    "pip": {"type": "python_module_command", "module": "pip"},
    "numpy": {"type": "numpy_runtime", "module": "numpy"},
    "playwright": {"type": "playwright_import"},
    "chromium": {"type": "playwright_chromium"},
    "faster-whisper": {
        "type": "faster_whisper_import",
        "module": "faster_whisper",
    },
    "fonts-noto-core": {"type": "arabic_font"},
    "node.js": {"type": "executable", "names": ["node"]},
    "npm": {"type": "executable", "names": ["npm"]},
    "git": {"type": "executable", "names": ["git"]},
    "docker": {"type": "executable", "names": ["docker"]},
    "blender": {"type": "executable", "names": ["blender"]},
    "java": {"type": "executable", "names": ["java"]},
    "rust": {"type": "executable", "names": ["rustc", "cargo"]},
}

ALIASES = {
    "node": "node.js",
    "nodejs": "node.js",
    "faster_whisper": "faster-whisper",
    "chrome": "chromium",
    "rustc": "rust",
}


def _module_probe(module_name):
    try:
        spec = importlib.util.find_spec(module_name)

        if spec is None:
            return {
                "status": "missing",
                "discovery_status": "missing",
                "verification_status": "not_found",
                "operational": None,
                "probe": "importlib.util.find_spec",
                "version": None,
            }

        package_name = module_name.replace("_", "-")

        try:
            version = importlib.metadata.version(package_name)
        except importlib.metadata.PackageNotFoundError:
            version = None
        except Exception:
            version = None

        return {
            "status": "available",
            "discovery_status": "discovered",
            "verification_status": "discovered_only",
            "operational": None,
            "probe": "importlib.util.find_spec",
            "version": version,
            "details": "Found without importing or executing the package.",
        }

    except (ImportError, ValueError, ModuleNotFoundError):
        return {
            "status": "unknown",
            "discovery_status": "unknown",
            "verification_status": "unknown",
            "operational": None,
            "probe": "importlib.util.find_spec",
            "version": None,
        }


def _executable_probe(name, executable_names, version_args=None):
    for executable in executable_names:
        path = shutil.which(executable)

        if not path:
            continue

        result = {
            "name": name,
            "status": "available",
            "discovery_status": "discovered",
            "verification_status": "not_tested",
            "operational": None,
            "probe": "shutil.which",
            "version": None,
            "details": path,
        }

        # Only known executable names are tested.
        # No shell is used, and execution has a strict timeout.
        try:
            completed = subprocess.run(
                [path] + (version_args or ["--version"]),
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
                shell=False,
            )

            output = (
                (completed.stdout or "") + "\n" +
                (completed.stderr or "")
            ).strip()

            result["verification_status"] = (
                "operational" if completed.returncode == 0
                else "not_verified"
            )
            result["operational"] = completed.returncode == 0

            if output:
                result["version"] = output[:300]

            result["probe"] = "shutil.which+version_check"

        except subprocess.TimeoutExpired:
            result["verification_status"] = "timeout"
            result["details"] = path + " (version check timed out)"

        except (OSError, ValueError) as exc:
            result["verification_status"] = "failed"
            result["details"] = path + " (" + type(exc).__name__ + ")"

        return result

    return {
        "name": name,
        "status": "missing",
        "discovery_status": "missing",
        "verification_status": "not_found",
        "operational": False,
        "probe": "shutil.which",
        "version": None,
        "details": "Executable not found in PATH.",
    }


def _python_module_command_probe(name, module_name):
    result = {
        "name": name,
        "status": "available",
        "discovery_status": "discovered",
        "verification_status": "not_tested",
        "operational": None,
        "probe": "python -m module --version",
        "version": None,
        "details": sys.executable,
    }

    try:
        completed = subprocess.run(
            [sys.executable, "-m", module_name, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            shell=False,
        )

        output = (
            (completed.stdout or "") + "\\n" +
            (completed.stderr or "")
        ).strip()

        result["verification_status"] = (
            "operational" if completed.returncode == 0
            else "not_verified"
        )
        result["operational"] = completed.returncode == 0

        if output:
            result["version"] = output[:300]

        if completed.returncode != 0:
            result["details"] = (
                "Version command returned code "
                + str(completed.returncode)
            )

    except subprocess.TimeoutExpired:
        result["verification_status"] = "timeout"
        result["details"] = "Module version check timed out"

    except (OSError, ValueError) as exc:
        result["verification_status"] = "failed"
        result["operational"] = False
        result["details"] = type(exc).__name__

    return result


def _numpy_runtime_probe(name):
    result = {
        "name": name,
        "status": "available",
        "discovery_status": "discovered",
        "verification_status": "not_tested",
        "operational": None,
        "probe": "numpy_array_arithmetic",
        "version": None,
        "details": "NumPy basic array operations",
    }

    try:
        import numpy as np

        values = np.array([1, 2, 3, 4], dtype=np.int64)
        doubled = values * 2
        expected = np.array([2, 4, 6, 8], dtype=np.int64)

        if (
            np.array_equal(doubled, expected)
            and int(np.sum(values)) == 10
            and float(np.mean(values)) == 2.5
        ):
            result["verification_status"] = "operational"
            result["operational"] = True
            result["version"] = np.__version__
        else:
            result["verification_status"] = "failed"
            result["operational"] = False
            result["details"] = "NumPy arithmetic verification failed"

    except Exception as exc:
        result["verification_status"] = "failed"
        result["operational"] = False
        result["details"] = type(exc).__name__ + ": " + str(exc)[:200]

    return result


def _faster_whisper_import_probe(name, module_name):
    result = _module_probe(module_name)

    if result.get("status") != "available":
        return {"name": name, **result}

    try:
        from faster_whisper import WhisperModel

        if not callable(WhisperModel):
            raise TypeError("WhisperModel is not callable")

        result["verification_status"] = "importable_only"
        result["operational"] = None
        result["probe"] = "faster_whisper_api_import"
        result["details"] = (
            "WhisperModel import succeeded; model loading and "
            "transcription were not tested."
        )

    except Exception as exc:
        result["verification_status"] = "failed"
        result["operational"] = False
        result["probe"] = "faster_whisper_api_import"
        result["details"] = (
            type(exc).__name__ + ": " + str(exc)[:300]
        )

    return {"name": name, **result}




def _playwright_import_probe(name):
    """Verify the Playwright Python API without launching a browser."""
    try:
        from playwright.sync_api import sync_playwright
        if not callable(sync_playwright):
            raise TypeError("sync_playwright is not callable")
        with sync_playwright() as playwright:
            if not hasattr(playwright, "chromium"):
                raise RuntimeError("Playwright Chromium API is unavailable")
        return {
            "name": name,
            "status": "available",
            "discovery_status": "discovered",
            "verification_status": "operational",
            "operational": True,
            "probe": "playwright_api_import",
            "version": None,
            "details": "Playwright sync API initialized successfully.",
        }
    except ImportError:
        return {
            "name": name,
            "status": "missing",
            "discovery_status": "missing",
            "verification_status": "not_found",
            "operational": False,
            "probe": "playwright_api_import",
            "version": None,
            "details": "Playwright Python package is not installed.",
        }
    except Exception as exc:
        return {
            "name": name,
            "status": "available",
            "discovery_status": "discovered",
            "verification_status": "failed",
            "operational": False,
            "probe": "playwright_api_import",
            "version": None,
            "details": type(exc).__name__ + ": " + str(exc)[:300],
        }


def _arabic_font_probe(name):
    """Check whether fontconfig can resolve a font with Arabic coverage."""
    executable = shutil.which("fc-match")
    if not executable:
        return {
            "name": name,
            "status": "unknown",
            "discovery_status": "unknown",
            "verification_status": "unsupported_probe",
            "operational": None,
            "probe": "fc_match_arabic_font",
            "version": None,
            "details": "fc-match is unavailable; Arabic font coverage was not verified.",
        }

    try:
        completed = subprocess.run(
            [executable, "-f", "%{family}", ":lang=ar"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
            shell=False,
        )
        family = (completed.stdout or "").strip()
        if completed.returncode == 0 and family:
            return {
                "name": name,
                "status": "available",
                "discovery_status": "discovered",
                "verification_status": "operational",
                "operational": True,
                "probe": "fc_match_arabic_font",
                "version": family[:200],
                "details": "Resolved Arabic-capable font family: " + family[:200],
            }
        return {
            "name": name,
            "status": "missing",
            "discovery_status": "missing",
            "verification_status": "not_found",
            "operational": False,
            "probe": "fc_match_arabic_font",
            "version": None,
            "details": "fontconfig did not resolve an Arabic-capable font.",
        }
    except subprocess.TimeoutExpired:
        return {
            "name": name,
            "status": "unknown",
            "discovery_status": "discovered",
            "verification_status": "timeout",
            "operational": None,
            "probe": "fc_match_arabic_font",
            "version": None,
            "details": "Arabic font lookup timed out.",
        }
    except (OSError, ValueError) as exc:
        return {
            "name": name,
            "status": "unknown",
            "discovery_status": "discovered",
            "verification_status": "failed",
            "operational": None,
            "probe": "fc_match_arabic_font",
            "version": None,
            "details": type(exc).__name__ + ": " + str(exc)[:200],
        }


def _probe(name):
    key = ALIASES.get(name.lower(), name.lower())
    config = DEPENDENCY_PROBES.get(key)

    if config is None:
        # Skills may declare tools or packages that are not in the built-in
        # probe catalog. Perform discovery only; never execute an unknown
        # command or import its code merely to claim it is operational.
        candidate = str(name).strip()
        if re.fullmatch(r"[A-Za-z0-9_.+-]{1,160}", candidate):
            executable = shutil.which(candidate)
            if executable:
                return {
                    "name": name,
                    "status": "available",
                    "discovery_status": "discovered",
                    "verification_status": "discovered_not_operationally_verified",
                    "operational": None,
                    "probe": "generic_executable_discovery",
                    "version": None,
                    "details": executable,
                }
            module_name = candidate.replace("-", "_").replace(".", "_")
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", module_name):
                try:
                    module_spec = importlib.util.find_spec(module_name)
                except (ImportError, ValueError, ModuleNotFoundError):
                    module_spec = None
                if module_spec is not None:
                    return {
                        "name": name,
                        "status": "available",
                        "discovery_status": "discovered",
                        "verification_status": "discovered_not_operationally_verified",
                        "operational": None,
                        "probe": "generic_python_module_discovery",
                        "version": None,
                        "details": module_spec.origin or "module discovered",
                    }
        return {
            "name": name,
            "status": "unknown",
            "discovery_status": "unknown",
            "verification_status": "unsupported_probe",
            "operational": None,
            "probe": "no_supported_probe",
            "version": None,
            "details": "No safe detection method is defined; availability remains unknown.",
        }

    kind = config["type"]

    if kind == "runtime":
        return {
            "name": name,
            "status": "available",
            "discovery_status": "discovered",
            "verification_status": "operational",
            "operational": True,
            "probe": "current_python_runtime",
            "version": platform.python_version(),
            "details": sys.executable,
        }

    if kind == "module":
        return {"name": name, **_module_probe(config["module"])}

    if kind == "faster_whisper_import":
        return _faster_whisper_import_probe(name, config["module"])

    if kind == "arabic_font":
        return _arabic_font_probe(name)

    if kind == "playwright_import":
        return _playwright_import_probe(name)

    if kind == "executable":
        return _executable_probe(name, config["names"], config.get("version_args"))

    if kind == "numpy_runtime":
        return _numpy_runtime_probe(name)

    if kind == "playwright_chromium":
        return _playwright_chromium_probe(name)

    if kind == "python_module_command":
        return _python_module_command_probe(
            name, config["module"]
        )

    if kind == "module_or_executable":
        module = _module_probe(config["module"])

        if module["status"] == "available":
            return {"name": name, **module}

        executable = _executable_probe(name, config["names"])

        if executable["status"] == "available":
            return executable

        if module["status"] == "unknown":
            return {"name": name, **module}

        return executable

    return {
        "name": name,
        "status": "unknown",
        "discovery_status": "unknown",
        "verification_status": "unsupported_probe",
        "operational": None,
        "probe": "unsupported_probe_type",
        "version": None,
    }


def _playwright_chromium_probe(name):
    """Launch an existing Playwright or system Chromium; never install anything."""
    result = {
        "name": name,
        "status": "available",
        "discovery_status": "discovered",
        "verification_status": "not_tested",
        "operational": None,
        "probe": "playwright_chromium_launch",
        "version": None,
        "details": "Checks existing Playwright-managed or PATH Chromium.",
    }
    try:
        from playwright.sync_api import sync_playwright

        candidates = []
        for variable in ("RA7IM_CHROMIUM_EXECUTABLE", "CHROMIUM_EXECUTABLE_PATH"):
            configured = os.environ.get(variable)
            if configured and os.path.isfile(configured) and os.access(configured, os.X_OK):
                candidates.append(configured)
        for executable in ("chromium", "chromium-browser", "chrome", "google-chrome"):
            located = shutil.which(executable)
            if located and located not in candidates:
                candidates.append(located)

        launch_options = {
            "headless": True,
            "args": ["--no-sandbox", "--disable-dev-shm-usage"],
        }
        attempts = [
            {**launch_options, "executable_path": candidate}
            for candidate in candidates
        ]
        attempts.append(launch_options)
        failures = []

        with sync_playwright() as playwright:
            for options in attempts:
                browser = None
                try:
                    browser = playwright.chromium.launch(**options)
                    page = browser.new_page()
                    value = page.evaluate("1 + 1")
                    if value != 2:
                        raise RuntimeError(
                            "Chromium evaluation returned an unexpected value"
                        )
                    result["version"] = browser.version
                    result["details"] = (
                        "Operational system Chromium: "
                        + options["executable_path"]
                        if options.get("executable_path")
                        else "Operational Playwright-managed Chromium."
                    )
                    result["verification_status"] = "operational"
                    result["operational"] = True
                    return result
                except Exception as exc:
                    failures.append(type(exc).__name__ + ": " + str(exc)[:180])
                finally:
                    if browser is not None:
                        browser.close()

        result.update({
            "verification_status": "failed",
            "operational": False,
            "details": " | ".join(failures[-3:])[:500]
                or "No usable Chromium executable was found.",
        })
    except ImportError:
        result.update({
            "status": "missing", "discovery_status": "missing",
            "verification_status": "not_found", "operational": False,
            "details": "Playwright Python package is not installed.",
        })
    except Exception as exc:
        result.update({
            "verification_status": "failed", "operational": False,
            "details": type(exc).__name__ + ": " + str(exc)[:300],
        })
    return result


def check_environment(dependencies):
    results = []

    for item in dependencies or []:
        name = item if isinstance(item, str) else item.get("name", "")

        if not name:
            continue

        result = _probe(name)
        if isinstance(item, dict):
            result["requirement"] = item.get("requirement", "unspecified")
            result["confidence"] = item.get("confidence", "mentioned")
            result["evidence"] = item.get("evidence", [])
            result["sources"] = item.get("sources", [])
        else:
            result["requirement"] = "unspecified"
            result["confidence"] = "mentioned"
            result["evidence"] = []
            result["sources"] = []

        results.append(result)

    android = (
        "ANDROID_ROOT" in os.environ
        or "com.termux" in sys.executable
    )

    return {
        "ok": True,
        "environment": {
            "python_version": platform.python_version(),
            "python_executable": sys.executable,
            "platform": platform.platform(),
            "system": platform.system(),
            "machine": platform.machine(),
            "android_termux": android,
        },
        "dependencies": results,
        "summary": {
            "available": sum(x["status"] == "available" for x in results),
            "missing": sum(x["status"] == "missing" for x in results),
            "unknown": sum(x["status"] == "unknown" for x in results),
            "discovered": sum(
                x.get("discovery_status") == "discovered"
                for x in results
            ),
            "operational": sum(
                x.get("operational") is True for x in results
            ),
            "not_verified": sum(
                x.get("operational") is None for x in results
            ),
            "failed": sum(
                x.get("operational") is False
                and x.get("status") == "available"
                for x in results
            ),
            "total": len(results),
        },
        "read_only": True,
        "installed_anything": False,
        "executed_skill_code": False,
    }


def check_skill_environment(analysis):
    assessment = analysis.get("dependency_assessment", {})
    dependencies = []

    for group in ("explicit", "optional", "unverified"):
        items = assessment.get(group, [])

        if isinstance(items, list):
            dependencies.extend(
                item for item in items
                if isinstance(item, (str, dict))
            )

    return check_environment(dependencies)
