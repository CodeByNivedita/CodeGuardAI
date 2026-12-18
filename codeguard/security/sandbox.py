"""Separate, default-off policy for one fixed, non-executing compiler check."""
import os
import re


def approved_image():
    image = os.environ.get("CODEGUARD_SANDBOX_IMAGE", "")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("Trusted local image ID required")
    return image


def authorize(source):
    image = approved_image()
    if (type(source) is not str or not source.strip() or len(source) > 1800
            or "\0" in source or len(source.encode()) > 4096):
        raise ValueError("Invalid snippet")
    return image
