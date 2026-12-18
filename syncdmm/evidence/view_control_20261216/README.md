# Platform Fragment control

[BlueActivity](BlueActivity.java) uses a literal tag and compares Java references in a platform Fragment. The [protocol](protocol.md) describes the six observations. The single [recording](observation.json) is from API 30 with target SDK 29.

Run `python -B syncdmm/evidence/view_control_20261216/replay.py` from the repository root. This validates the manifest, the Java source, the protocol, the APK digest in the recording and the six outcomes. The frozen record retains the digest of the local emulator launcher for provenance. The launcher and APK are outside this distribution.
