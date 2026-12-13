# Standalone Linux checkpoint

Source baseline: MiiR0X/iDroidOS at `bb5e85d`. The Dockerfile builds the CMake ikernel target from kernel/ and builds tools/fwprep separately. Its Debian runtime invokes tini and docker/entrypoint.sh. The entrypoint prepares a private root, optionally installs guest plugins and execs ikernel with /sbin/launchd. This is the minimal host for checkpoint one. A second init implementation would duplicate the existing launch and signal path.

On native aarch64 Linux with Docker, allow at least 40 GB free disk and 8 GB RAM. Run from the checkout:

```sh
docker build -t idroid-checkpoint .
bash scripts/check-linux-boot.sh
```

The check uses a fresh anonymous volume, the existing firmware downloader and fwprep. It publishes no ports and removes the test container and its volume on exit. The output records the kernel architecture, image ID and the successful guest spawn line from kernel/proc.cpp with detailed logging restricted to launchd. This establishes execution of guest userspace through the first child creation. SpringBoard readiness, display output, graceful shutdown and persistent data require separate tests.
