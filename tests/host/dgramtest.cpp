// SPDX-License-Identifier: GPL-3.0-or-later

// Link with the Linux ikernel objects except main.cpp. Exercise the real BSD
// dispatcher without starting a guest. --baseline checks the pre-fix wait.
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>

#include <cassert>
#include <cerrno>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <initializer_list>

#include "../../kernel/darwin.h"
#include "../../kernel/gen/trap_names.inc"
#include "../../kernel/trap.h"

#ifdef NDEBUG
#error "dgramtest requires assertions"
#endif

namespace idroid { char g_exe_path[1024] = "dgramtest"; }
using namespace idroid;
using namespace idroid::gen;
using Clock = std::chrono::steady_clock;

static char data[] = "12345678";

static trap::Sys call(int n, int fd) {
  ucontext_t uc{};
  trap::Ctx ctx{&uc, nullptr};
  iovec vec[] = {{data, 3}, {data + 3, 5}};
  bool vector = n == B_writev || n == B_writev_nocancel;
  uint64_t args[9] = {static_cast<uint64_t>(fd), vector ? reinterpret_cast<uint64_t>(vec)
                                                        : reinterpret_cast<uint64_t>(data),
                      vector ? 2u : 8u};
  return trap::bsd(ctx, n, args);
}

// Demonstrate the original wait and release it by making actual queue space.
// Keep the reader independent of the writer and of the socket's timeout.
static void check_wait(int n, int fd, int rx, int queued) {
  int ready[2];
  assert(pipe(ready) == 0);
  pid_t child = fork();
  assert(child >= 0);
  if (!child) {
    close(ready[0]);
    assert(write(ready[1], "!", 1) == 1);
    auto r = call(n, fd);
    printf("child %s errno=%d bytes=%llu\n", kBsd[n].name, r.err, static_cast<unsigned long long>(r.v0));
    _exit(!r.err && r.v0 == 8 ? 0 : 1);
  }
  close(ready[1]);
  char buf[16];
  assert(read(ready[0], buf, 1) == 1);
  close(ready[0]);
  usleep(200000);
  int status = 0;
  int waited = waitpid(child, &status, WNOHANG);
  printf("before read: waitpid=%d status=%d\n", waited, status);
  assert(waited == 0);
  char path[64], wchan[128] = "unavailable";
  snprintf(path, sizeof path, "/proc/%d/wchan", child);
  if (FILE* f = fopen(path, "r")) {
    if (!fgets(wchan, sizeof wchan, f)) strcpy(wchan, "unavailable");
    fclose(f);
  }
  printf("%s pending before read, wchan=%s\n", kBsd[n].name, wchan);
  assert(recv(rx, buf, sizeof buf, MSG_DONTWAIT) == 1);
  waited = waitpid(child, &status, 0);
  printf("after read: waitpid=%d status=%d signal=%d\n", waited, status,
         WIFSIGNALED(status) ? WTERMSIG(status) : 0);
  assert(waited == child && WIFEXITED(status) && WEXITSTATUS(status) == 0);
  for (int i = 1; i < queued; ++i) assert(recv(rx, buf, sizeof buf, MSG_DONTWAIT) == 1);
  assert(recv(rx, buf, sizeof buf, MSG_DONTWAIT) == 8 && !memcmp(buf, data, 8));
  printf("%s released, delivered 8 bytes\n", kBsd[n].name);
}

int main(int argc, char** argv) {
  bool baseline = argc == 2 && !strcmp(argv[1], "--baseline");
  assert(argc == 1 || baseline);
  setbuf(stdout, nullptr);
  alarm(10);
  // One-way connection. A symmetric socketpair would not test the peer queue.
  int rx = socket(AF_UNIX, SOCK_DGRAM, 0), tx = socket(AF_UNIX, SOCK_DGRAM, 0);
  sockaddr_un addr{};
  addr.sun_family = AF_UNIX;
  auto* sa = reinterpret_cast<sockaddr*>(&addr);
  socklen_t len = sizeof addr;
  assert(bind(rx, sa, offsetof(sockaddr_un, sun_path)) == 0);
  assert(getsockname(rx, sa, &len) == 0 && connect(tx, sa, len) == 0);
  // Fill the receiver independently of the sender under test.
  int filler = socket(AF_UNIX, SOCK_DGRAM, 0);
  assert(filler >= 0 && connect(filler, sa, len) == 0);
  int fd = dup(tx), flags = fcntl(tx, F_GETFL);
  assert(fd >= 0 && flags >= 0 && !(flags & O_NONBLOCK));
  int size = 1 << 20;
  assert(setsockopt(filler, SOL_SOCKET, SO_SNDBUF, &size, sizeof size) == 0);
  char buf[16];
  for (int n : {B_sendto, B_write, B_write_nocancel, B_writev, B_writev_nocancel}) {
    int queued = 0;
    while (send(filler, "x", 1, MSG_DONTWAIT) == 1) ++queued;
    assert(queued && errno == EAGAIN);
    printf("%s queued=%d\n", kBsd[n].name, queued);
    if (baseline && n != B_sendto) {
      check_wait(n, fd, rx, queued);
      continue;
    }
    auto start = Clock::now();
    auto r = call(n, fd);
    auto us = std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - start).count();
    printf("%s full errno=%d us=%lld\n", kBsd[n].name, r.err, static_cast<long long>(us));
    assert(r.err == 55 /* Darwin ENOBUFS */);
    assert(fcntl(tx, F_GETFL) == flags);
    for (int i = 0; i < queued; ++i) assert(recv(rx, buf, sizeof buf, MSG_DONTWAIT) == 1);
    assert(recv(rx, buf, sizeof buf, MSG_DONTWAIT) < 0 && errno == EAGAIN);
  }
  for (int n : {B_write, B_write_nocancel, B_writev, B_writev_nocancel}) {
    auto r = call(n, fd);
    assert(!r.err && r.v0 == 8);
    assert(recv(rx, buf, sizeof buf, MSG_DONTWAIT) == 8 && !memcmp(buf, data, 8));
  }
  close(fd);
  close(filler);
  close(tx);
  close(rx);
  int file = memfd_create("dgramtest", MFD_CLOEXEC);
  assert(file >= 0 && call(B_writev, file).v0 == 8);
  assert(pread(file, buf, sizeof buf, 0) == 8 && !memcmp(buf, data, 8));
  close(file);
  int p[2];
  assert(pipe(p) == 0 && call(B_write, p[1]).v0 == 8);
  assert(read(p[0], buf, sizeof buf) == 8 && !memcmp(buf, data, 8));
  close(p[0]);
  close(p[1]);
  assert(socketpair(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK, 0, p) == 0);
  while (write(p[0], data, 8) > 0) {}
  assert(errno == EAGAIN && call(B_write, p[0]).err == darwin::EAGAIN_);
  close(p[0]);
  assert(call(B_write, p[0]).err == darwin::EBADF_);
  close(p[1]);
  puts("queue drained, delivery, flags, file, pipe, stream and EBADF ok");
}
