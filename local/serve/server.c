// A small static web server for WASI, to serve this site without Python or Node:
//   wasmtime run --tcplisten 127.0.0.1:8000 --dir <site folder>::/ server.wasm
// wasmtime opens the listening socket and hands it to the program as a file descriptor; the program finds it, accepts
// connections and sends the files. HTTP/1.0 style: one request per connection, GET and HEAD, no TLS.
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

#ifndef ROOT
#define ROOT ""
#endif
#define MAXCONN 64
typedef struct { int fd; int len; char buf[8192]; } Conn;
static Conn conns[MAXCONN];

static const struct { const char *ext, *type; } TYPES[] = {
  {"html", "text/html; charset=utf-8"}, {"htm", "text/html; charset=utf-8"}, {"js", "text/javascript; charset=utf-8"},
  {"mjs", "text/javascript; charset=utf-8"}, {"css", "text/css; charset=utf-8"}, {"json", "application/json"},
  {"wasm", "application/wasm"}, {"map", "application/json"}, {"txt", "text/plain; charset=utf-8"},
  {"md", "text/markdown; charset=utf-8"}, {"svg", "image/svg+xml"}, {"png", "image/png"}, {"jpg", "image/jpeg"},
  {"jpeg", "image/jpeg"}, {"gif", "image/gif"}, {"ico", "image/x-icon"}, {"webp", "image/webp"}, {"bmp", "image/bmp"},
  {"woff", "font/woff"}, {"woff2", "font/woff2"}, {"ttf", "font/ttf"}, {"xz", "application/x-xz"},
  {"zip", "application/zip"}, {"tar", "application/x-tar"}, {"pdf", "application/pdf"}, {"xml", "application/xml"},
  {"mp3", "audio/mpeg"}, {"ogg", "audio/ogg"}, {"wav", "audio/wav"}, {"webmanifest", "application/manifest+json"},
};
static const char *type_of(const char *path) {
  const char *dot = strrchr(path, '.');
  if (dot && !strchr(dot, '/'))
    for (size_t i = 0; i < sizeof TYPES / sizeof *TYPES; i++) {
      const char *a = dot + 1, *b = TYPES[i].ext;
      while (*a && tolower((unsigned char)*a) == *b) a++, b++;
      if (!*a && !*b) return TYPES[i].type;
    }
  return "application/octet-stream";
}

static int send_all(int fd, const char *p, size_t n) {
  while (n) {
    ssize_t w = send(fd, p, n, 0);
    if (w < 0 && errno == EINTR) continue;
    if (w <= 0) return -1;
    p += w; n -= (size_t)w;
  }
  return 0;
}
static void reply(int fd, int code, const char *text, const char *type, const char *body, long length, int head) {
  char h[512];
  int n = snprintf(h, sizeof h, "HTTP/1.0 %d %s\r\nContent-Type: %s\r\nContent-Length: %ld\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n",
                   code, text, type, length);
  if (send_all(fd, h, n) == 0 && !head && body) send_all(fd, body, (size_t)length);
}
static int unhex(int c) { return isdigit(c) ? c - '0' : (tolower(c) - 'a' + 10); }

static void serve(int fd, char *req) {
  char method[8], target[2048];
  if (sscanf(req, "%7s %2047s", method, target) != 2) return reply(fd, 400, "Bad Request", "text/plain", "bad request\n", 12, 0);
  int head = !strcmp(method, "HEAD");
  if (!head && strcmp(method, "GET")) return reply(fd, 405, "Method Not Allowed", "text/plain", "only GET and HEAD\n", 17, 0);
  char path[2048]; size_t o = 0;
  for (char *s = target; *s && *s != '?' && *s != '#' && o < sizeof path - 12; s++) {
    if (*s == '%' && isxdigit((unsigned char)s[1]) && isxdigit((unsigned char)s[2])) { path[o++] = (char)(unhex(s[1]) * 16 + unhex(s[2])); s += 2; }
    else path[o++] = *s;
  }
  path[o] = 0;
  if (strstr(path, "..") || strchr(path, '\\')) return reply(fd, 403, "Forbidden", "text/plain", "forbidden\n", 10, 0);
  // absolute paths: the folder given with --dir is mapped to "/" (ROOT is only for testing the server on other systems)
  char file[2200]; struct stat st;
  snprintf(file, sizeof file, ROOT "%s", path[0] == '/' ? path : "/");
  size_t l = strlen(file);
  if (file[l - 1] != '/' && stat(file, &st) == 0 && S_ISDIR(st.st_mode)) {   // a folder without the final slash: redirect, so relative links work
    char h[2400]; int n = snprintf(h, sizeof h, "HTTP/1.0 301 Moved Permanently\r\nLocation: %s/\r\nContent-Length: 0\r\nConnection: close\r\n\r\n", path);
    send_all(fd, h, n); return;
  }
  if (file[l - 1] == '/') snprintf(file + l, sizeof file - l, "index.html");
  int f = open(file, O_RDONLY);
  if (f < 0 || fstat(f, &st) != 0 || S_ISDIR(st.st_mode)) {
    if (f >= 0) close(f);
    printf("404 %s\n", path); fflush(stdout);
    return reply(fd, 404, "Not Found", "text/plain", "not found\n", 10, head);
  }
  reply(fd, 200, "OK", type_of(file), 0, (long)st.st_size, 1);
  if (!head) {
    static char chunk[65536];
    for (;;) {
      ssize_t r = read(f, chunk, sizeof chunk);
      if (r <= 0 || send_all(fd, chunk, (size_t)r)) break;
    }
  }
  close(f);
}

int main(void) {
  int listener = -1;
  for (int fd = 3; fd < 64 && listener < 0; fd++) {   // wasmtime's --tcplisten socket comes after the folder preopens
    struct stat st;
    if (fstat(fd, &st) == 0 && S_ISSOCK(st.st_mode)) listener = fd;
  }
  if (listener < 0) {
    fprintf(stderr, "no listening socket: start it with  wasmtime run --tcplisten 127.0.0.1:8000 --dir <site folder>::/ server.wasm\n");
    return 1;
  }
  printf("serving on the --tcplisten address; press Ctrl+C to stop\n"); fflush(stdout);
  for (;;) {
    struct pollfd p[MAXCONN + 1]; int ix[MAXCONN + 1], n = 0;
    p[n].fd = listener; p[n].events = POLLIN; ix[n++] = -1;
    for (int i = 0; i < MAXCONN; i++) if (conns[i].fd) { p[n].fd = conns[i].fd; p[n].events = POLLIN; ix[n++] = i; }
    if (poll(p, (nfds_t)n, -1) < 0) { if (errno == EINTR) continue; perror("poll"); return 1; }
    for (int k = 0; k < n; k++) {
      if (!p[k].revents) continue;
      if (ix[k] < 0) {
        int c = accept(listener, 0, 0);
        if (c < 0) continue;
        int slot = -1;
        for (int i = 0; i < MAXCONN; i++) if (!conns[i].fd) { slot = i; break; }
        if (slot < 0) { close(c); continue; }
        conns[slot].fd = c; conns[slot].len = 0;
        continue;
      }
      Conn *c = &conns[ix[k]];
      ssize_t r = recv(c->fd, c->buf + c->len, sizeof c->buf - 1 - (size_t)c->len, 0);
      if (r <= 0) { close(c->fd); c->fd = 0; continue; }       // the browser opened it and closed it, or an error
      c->len += (int)r; c->buf[c->len] = 0;
      if (strstr(c->buf, "\r\n\r\n") || c->len >= (int)sizeof c->buf - 1) {
        serve(c->fd, c->buf);
        shutdown(c->fd, SHUT_RDWR); close(c->fd); c->fd = 0;
      }
    }
  }
}
