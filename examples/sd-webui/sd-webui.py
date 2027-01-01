#!/usr/bin/env python3
"""Example service helper: SD WebUI on top of the cf_access transport.

This file is the worked example of a service layer. It contains SD WebUI
endpoint knowledge and nothing else: no hostname, no credential names, no
secrets. Which SD WebUI it talks to comes entirely from the profile data
(--profile, default "sd-webui").

Run the copy that bin/install.py --example sd-webui puts beside cf_access.py.

Commands print one JSON object. txt2img reads its request JSON from a file
and writes decoded images plus metadata into an output directory, returning
only a compact path manifest so base64 never enters model context.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf_access import CfAccessError, get_profile, request_json  # noqa: E402

LIST_ENDPOINTS = {
    "models": ("/sdapi/v1/sd-models", "title"),
    "modules": ("/sdapi/v1/sd-modules", "model_name"),
    "samplers": ("/sdapi/v1/samplers", "name"),
    "schedulers": ("/sdapi/v1/schedulers", "label"),
    "styles": ("/sdapi/v1/prompt-styles", "name"),
    "upscalers": ("/sdapi/v1/upscalers", "name"),
    "loras": ("/sdapi/v1/loras", "name"),
    "embeddings": ("/sdapi/v1/embeddings", "name"),
}


def cmd_probe(args) -> object:
    profile = get_profile(args.profile)
    result = request_json(
        profile, "GET", "/sdapi/v1/progress?skip_current_image=true", timeout=30
    )
    state = result.get("state", {}) if isinstance(result, dict) else {}
    return {"ok": True, "base_url": profile.base_url, "job": state.get("job", "")}


def cmd_list(args) -> object:
    path, key = LIST_ENDPOINTS[args.kind]
    result = request_json(get_profile(args.profile), "GET", path, timeout=60)
    if args.json:
        return result
    names = []
    if isinstance(result, list):
        for entry in result:
            if isinstance(entry, dict) and entry.get(key) is not None:
                names.append(str(entry[key]))
    return {"kind": args.kind, "count": len(names), "names": names}


def cmd_progress(args) -> object:
    return request_json(
        get_profile(args.profile),
        "GET",
        "/sdapi/v1/progress?skip_current_image=true",
        timeout=30,
    )


def cmd_interrupt(args) -> object:
    path = "/sdapi/v1/skip" if args.skip else "/sdapi/v1/interrupt"
    return request_json(
        get_profile(args.profile), "POST", path, json_body={}, timeout=30
    )


def _set_samples_format(profile, value: str) -> None:
    request_json(
        profile,
        "POST",
        "/sdapi/v1/options",
        json_body={"samples_format": value},
        timeout=30,
    )


def _restore_samples_format(profile, value: str) -> str | None:
    """Put the server's own format back. Return a warning when that fails."""
    try:
        _set_samples_format(profile, value)
    except CfAccessError as exc:
        return (
            "could not restore the server option samples_format to "
            f"{value!r}, it may still be 'png': {exc}"
        )
    return None


def _generate_png(profile, payload: dict, timeout: float) -> tuple[object, str | None]:
    """Run txt2img with PNG output and return (result, warning).

    The server validates samples_format before applying override_settings, so
    a persistent non-PNG format (for example avif) fails txt2img with "Invalid
    image format" unless it is pinned through the options endpoint first. That
    option is server-wide, so it is restored whatever happens in between.
    """
    options = request_json(profile, "GET", "/sdapi/v1/options", timeout=30)
    original = options.get("samples_format") if isinstance(options, dict) else None
    must_pin = bool(original) and original != "png"
    try:
        if must_pin:
            _set_samples_format(profile, "png")
        result = request_json(
            profile, "POST", "/sdapi/v1/txt2img", json_body=payload, timeout=timeout
        )
    except BaseException as exc:
        # Restore even when pinning failed: a timed-out pin may have applied.
        warning = _restore_samples_format(profile, original) if must_pin else None
        if warning and isinstance(exc, CfAccessError):
            raise CfAccessError(f"{exc}; {warning}") from exc
        raise
    return result, _restore_samples_format(profile, original) if must_pin else None


def cmd_txt2img(args) -> object:
    payload = json.loads(Path(args.request_file).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not payload.get("prompt"):
        raise CfAccessError("request JSON must be an object with a prompt field")
    # Keep the generated image on the server as well as returning it.
    # save_images is the switch that actually writes the file; the
    # do_not_save_* flags alone leave the server copy unsaved.
    payload["save_images"] = True
    payload["send_images"] = True
    payload.setdefault("do_not_save_samples", False)
    payload.setdefault("do_not_save_grid", False)

    overrides = payload.get("override_settings") or {}
    if not isinstance(overrides, dict):
        raise CfAccessError("override_settings in the request JSON must be an object")
    payload["override_settings"] = {**overrides, "samples_format": "png"}
    payload["override_settings_restore_afterwards"] = True

    profile = get_profile(args.profile)
    # Fail on an unusable output directory before spending a generation on it.
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    result, warning = _generate_png(profile, payload, args.timeout)
    if not isinstance(result, dict) or not isinstance(result.get("images"), list):
        raise CfAccessError("txt2img response did not contain an images array")

    batch_dir = output_dir / f"generation.{uuid.uuid4().hex[:10]}"
    batch_dir.mkdir(parents=True, exist_ok=False)
    image_paths = []
    for index, encoded in enumerate(result["images"], start=1):
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise CfAccessError(f"image {index} was not valid base64: {exc}") from exc
        if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise CfAccessError(f"image {index} was not PNG data")
        image_path = batch_dir / f"image-{index:04d}.png"
        image_path.write_bytes(raw)
        image_paths.append(str(image_path))
    metadata = {k: v for k, v in result.items() if k != "images"}
    metadata_path = batch_dir / "metadata.json"
    metadata_path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    manifest = {"image_paths": image_paths, "metadata_path": str(metadata_path)}
    if warning:
        manifest["warning"] = warning
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="sd-webui")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("probe").set_defaults(func=cmd_probe)
    list_parser = sub.add_parser("list")
    list_parser.add_argument("kind", choices=sorted(LIST_ENDPOINTS))
    list_parser.add_argument("--json", action="store_true")
    list_parser.set_defaults(func=cmd_list)
    sub.add_parser("progress").set_defaults(func=cmd_progress)
    interrupt_parser = sub.add_parser("interrupt")
    interrupt_parser.add_argument("--skip", action="store_true")
    interrupt_parser.set_defaults(func=cmd_interrupt)
    txt2img_parser = sub.add_parser("txt2img")
    txt2img_parser.add_argument("--request-file", required=True)
    txt2img_parser.add_argument("--output-dir", required=True)
    txt2img_parser.add_argument("--timeout", type=float, default=600.0)
    txt2img_parser.set_defaults(func=cmd_txt2img)
    args = parser.parse_args()
    try:
        print(json.dumps(args.func(args), ensure_ascii=False))
        return 0
    except (CfAccessError, OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
