# Galaxy S23 hardware audit status

The target supplied for the project is Snapdragon 8 Gen 2 with Adreno 740. The repository records Android-side Turnip support and a Home Screen freeze on Adreno 740 in KNOWN-ISSUES.md and docs/gpu/adreno-740-turnip.md. Those findings do not establish standalone KMS, input or DSP support.

No handset measurements were taken. Model suffix, bootloader revision, kernel build, unlock status, display driver, audio routing and sensor interfaces remain unverified. A choice between vendor kernel and mainline requires that inventory. The first checkpoint runs entirely on a native ARM64 Linux host.
