import json
import sys

from ApplicationServices import AXIsProcessTrusted
from Quartz import CGPreflightScreenCaptureAccess

from dexter_client.permissions import Permission


def main() -> None:
    granted = {
        Permission.SCREEN_RECORDING.value: bool(CGPreflightScreenCaptureAccess()),
        Permission.ACCESSIBILITY.value: bool(AXIsProcessTrusted()),
    }
    sys.stdout.write(json.dumps(granted) + "\n")


if __name__ == "__main__":
    main()
