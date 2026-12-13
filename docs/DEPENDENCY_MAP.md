# Checkpoint dependencies

| Component | Linux boot path | Android integration |
|---|---|---|
| Firmware | tools/fwprep installs System, shared cache and Data under /data/root | The app drives preparation through its native library |
| Execution | kernel/main.cpp selects guest PID 1 for /sbin/launchd; loader, signal traps, Mach IPC and process tables run in ikernel | The app launches the packaged executable |
| Display and input | kernel/hostlink.cpp and docker/web-panel.py provide the optional panel | Java panel and touch relay |
| GPU | Headless checkpoint requires no GPU host | gpu/host and vendor Vulkan or Turnip |
| Audio, DNS and installer | Optional guest plugins staged by docker/entrypoint.sh | APK packages the corresponding guest components |

Existing local guest CI exercises individual programs and compares ABI records. The standalone workflow adds a full firmware boot entry point and checks for a successful guest-initiated spawn.
