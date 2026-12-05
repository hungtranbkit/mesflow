"""Validate an ESP kiosk OTA package before MESFlow forwards it to the Deploy Agent.

The Deploy Agent (ota_control._save_firmware_package) accepts exactly the
*legacy* OTA zip produced by the ESP repo's scripts/build-ota-release.sh
(dist/release/legacy/esp-kiosk-<ver>-<profile>.legacy-ota.zip): two files,
one ``*.manifest.json`` with ``version`` + ``hardware_model`` and one app
``.bin``. The Agent itself only checks that shape; it never compares the
binary with the manifest. MESFlow refuses a package unless:

* the zip has the Agent's shape (same rules, so a package MESFlow accepts is
  never refused by the Agent for format reasons);
* the manifest's ``size`` and ``sha256`` match the binary exactly;
* the binary carries the firmware identity marker
  ``MESFLOW_FW_IDENTITY:version=<manifest version>;...`` that the firmware
  embeds, so a binary cannot be relabelled with another version;
* the binary starts with the ESP image magic byte (0xE9).

This is integrity + provenance-by-content, NOT a cryptographic signature:
no signing key exists in the ESP release pipeline today (documented in
docs/FIRMWARE_OTA_ADMIN.md as a known gap).

Pure module: no Flask, no database, no network.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath

MAX_PACKAGE_BYTES = 8 * 1024 * 1024
MAX_APP_BYTES = 3342336  # ota_slot_size of the ES3C28P 16 MB A/B partition table
ESP_IMAGE_MAGIC = 0xE9
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
_HW_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_IDENTITY_RE = re.compile(rb"MESFLOW_FW_IDENTITY:version=([0-9.]+);build=([^;]{0,80});profile=([^;]{0,80});hw=([^;]{0,64});end")


class FirmwarePackageError(ValueError):
    """``code`` is a stable machine-readable reason shown to the admin."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(code)
        self.code = code
        self.message = message or code


@dataclass(frozen=True)
class FirmwarePackage:
    filename: str
    package_sha256: str
    package_size: int
    version: str
    hardware_model: str
    app_filename: str
    app_size: int
    app_sha256: str
    build_id: str = ""
    commit: str = ""
    profile_id: str = ""
    identity: dict = field(default_factory=dict)

    def metadata(self) -> dict:
        """JSON-safe summary for audit rows and API responses (no bytes)."""
        return {
            "filename": self.filename, "package_sha256": self.package_sha256,
            "package_size": self.package_size, "version": self.version,
            "hardware_model": self.hardware_model, "app_filename": self.app_filename,
            "app_size": self.app_size, "app_sha256": self.app_sha256,
            "build_id": self.build_id, "commit": self.commit, "profile_id": self.profile_id,
            "identity": dict(self.identity),
        }


def _text(value, limit=120) -> str:
    return str(value or "").strip()[:limit]


def validate_package(raw: bytes, filename: str) -> FirmwarePackage:
    name = PurePosixPath(str(filename or "").replace("\\", "/")).name
    if not name.lower().endswith(".zip"):
        raise FirmwarePackageError("PACKAGE_NOT_ZIP", "Chỉ nhận gói .legacy-ota.zip từ bản build ESP.")
    if not raw:
        raise FirmwarePackageError("PACKAGE_EMPTY", "Tệp firmware rỗng.")
    if len(raw) > MAX_PACKAGE_BYTES:
        raise FirmwarePackageError("PACKAGE_TOO_LARGE", "Gói firmware vượt quá 8 MiB.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
        files = [x for x in archive.infolist() if not x.is_dir()]
    except zipfile.BadZipFile as exc:
        raise FirmwarePackageError("PACKAGE_INVALID_ZIP", "Tệp không phải zip hợp lệ.") from exc
    bins = [x for x in files if x.filename.lower().endswith(".bin") and "merged" not in PurePosixPath(x.filename).name.lower()]
    manifests = [x for x in files if x.filename.lower().endswith(".manifest.json")]
    if len(bins) != 1 or len(manifests) != 1 or len(files) != 2:
        raise FirmwarePackageError(
            "PACKAGE_CONTENT_INVALID",
            "Gói phải có đúng 1 app .bin và 1 .manifest.json (định dạng legacy-ota của Deploy Agent).")
    for info in files:
        if info.file_size > MAX_PACKAGE_BYTES or ".." in PurePosixPath(info.filename).parts:
            raise FirmwarePackageError("PACKAGE_CONTENT_INVALID", "Tên hoặc kích thước tệp trong gói không hợp lệ.")
    try:
        manifest = json.loads(archive.read(manifests[0]).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FirmwarePackageError("MANIFEST_INVALID", "manifest.json không đọc được.") from exc
    if not isinstance(manifest, dict):
        raise FirmwarePackageError("MANIFEST_INVALID", "manifest.json phải là một object.")

    version = _text(manifest.get("version"), 32)
    hardware = _text(manifest.get("hardware_model"), 64)
    if not _VERSION_RE.match(version):
        raise FirmwarePackageError("MANIFEST_VERSION_INVALID", "Manifest thiếu version dạng X.Y.Z.")
    if not _HW_RE.match(hardware):
        raise FirmwarePackageError("MANIFEST_HARDWARE_INVALID", "Manifest thiếu hardware_model.")
    app_name = PurePosixPath(bins[0].filename).name
    if manifest.get("filename") and PurePosixPath(str(manifest["filename"])).name != app_name:
        raise FirmwarePackageError("MANIFEST_BINARY_MISMATCH", "Tên binary không khớp manifest.")

    app = archive.read(bins[0])
    if not app or len(app) > MAX_APP_BYTES:
        raise FirmwarePackageError("APP_SIZE_INVALID", "Kích thước app vượt phân vùng OTA.")
    if app[0] != ESP_IMAGE_MAGIC:
        raise FirmwarePackageError("APP_NOT_ESP_IMAGE", "Binary không phải ảnh ESP app.")
    expected_sha = _text(manifest.get("sha256"), 64).lower()
    if not _SHA_RE.match(expected_sha):
        raise FirmwarePackageError("MANIFEST_SHA256_REQUIRED", "Manifest thiếu sha256 của app.")
    app_sha = hashlib.sha256(app).hexdigest()
    if app_sha != expected_sha:
        raise FirmwarePackageError("APP_SHA256_MISMATCH", "SHA256 của app không khớp manifest.")
    try:
        expected_size = int(manifest.get("size"))
    except (TypeError, ValueError) as exc:
        raise FirmwarePackageError("MANIFEST_SIZE_REQUIRED", "Manifest thiếu size của app.") from exc
    if expected_size != len(app):
        raise FirmwarePackageError("APP_SIZE_MISMATCH", "Kích thước app không khớp manifest.")

    marker = _IDENTITY_RE.search(app)
    if not marker:
        raise FirmwarePackageError("APP_IDENTITY_MISSING", "Binary không có định danh MESFLOW_FW_IDENTITY.")
    identity = {
        "version": marker.group(1).decode(), "build": marker.group(2).decode(errors="replace"),
        "profile": marker.group(3).decode(errors="replace"), "hw": marker.group(4).decode(errors="replace"),
    }
    if identity["version"] != version:
        raise FirmwarePackageError("APP_IDENTITY_VERSION_MISMATCH", "Version trong binary khác manifest.")
    if identity["hw"] and identity["hw"] != hardware:
        raise FirmwarePackageError("APP_IDENTITY_HARDWARE_MISMATCH", "Phần cứng trong binary khác manifest.")
    build_id = _text(manifest.get("build_id"), 80)
    if build_id and identity["build"] and identity["build"] != build_id:
        raise FirmwarePackageError("APP_IDENTITY_BUILD_MISMATCH", "Build id trong binary khác manifest.")

    return FirmwarePackage(
        filename=name, package_sha256=hashlib.sha256(raw).hexdigest(), package_size=len(raw),
        version=version, hardware_model=hardware, app_filename=app_name, app_size=len(app),
        app_sha256=app_sha, build_id=build_id, commit=_text(manifest.get("commit"), 64),
        profile_id=_text(manifest.get("profile_id"), 80), identity=identity,
    )
