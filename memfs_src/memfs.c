// An in-memory file system that implements the file part of WASI preview 1 (wasi_snapshot_preview1), built to a small wasm module that
// the page (shared.js) instantiates beside the program it runs. The program's memory is reached through copy_in/copy_out; stdin, stdout and
// stderr go to the host (host_read/host_write). Everything is stored as bytes: file names are whatever bytes the program uses (UTF-8 in
// practice), they are never changed or compared case-insensitively.
//
// What is supported: regular files (sparse writes, append, truncate, pread/pwrite), directories (with stable readdir cookies, rename,
// remove), symbolic links (followed in the middle of paths, with a limit on the depth), hard links, timestamps, rights, preopened "/",
// fd_renumber, sockets (reported as not being sockets). The path rules follow the WASI preview 1 tests (wasi-testsuite): a path may not
// start with "/" or climb above the directory it is resolved from (ENOTCAPABLE), a symbolic link may not point outside either.
#include <inttypes.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <wasi/api.h>

#include "stb_sprintf.h"

#define TRACE 0

#define WASM_EXPORT __attribute__((__visibility__("default")))
#define MAX_FDS 4096
#define MAX_NODES 65536
#define MAX_PATH 8192
#define MAX_NAME 255
#define MAX_SYMLINKS 40
#define INVALID_INODE ((__wasi_inode_t)~0)

extern void memfs_log(const void* buf, size_t buf_size);
extern __wasi_errno_t host_write(__wasi_fd_t fd, const __wasi_ciovec_t *iovs, size_t iovs_len, size_t *nwritten);
extern __wasi_errno_t host_read(__wasi_fd_t fd, const __wasi_iovec_t *iovs, size_t iovs_len, size_t *nread);
extern void copy_out(void* their_dest, const void* my_src, size_t size);
extern void copy_in(void* my_dest, const void* their_src, size_t size);
extern double host_now_ms(void);   // milliseconds since 1970

static void __attribute__((format(printf, 1, 2))) memfs_logf(const char *fmt, ...) {
  char buf[1024];
  va_list args;
  va_start(args, fmt);
  size_t buf_len = stbsp_vsnprintf(buf, sizeof(buf), fmt, args);
  memfs_log(buf, buf_len);
  va_end(args);
}

static void Assert(bool result, const char* cond) {
  if (!result) {
    memfs_logf("Assertion failed: %s", cond);
    abort();
  }
}
#define ASSERT(cond) Assert(cond, #cond)

#if TRACE
#define tracef(...) memfs_logf(__VA_ARGS__)
#else
#define tracef(...) (void)0
#endif

// ---- rights ------------------------------------------------------------------------------------------------------------------------
#define R(x) __WASI_RIGHTS_##x
#define RIGHTS_ALL UINT64_C(0x3FFFFFFF)
#define FILE_RIGHTS (R(FD_DATASYNC) | R(FD_READ) | R(FD_SEEK) | R(FD_FDSTAT_SET_FLAGS) | R(FD_SYNC) | R(FD_TELL) | R(FD_WRITE) | R(FD_ADVISE) | \
                     R(FD_ALLOCATE) | R(FD_FILESTAT_GET) | R(FD_FILESTAT_SET_SIZE) | R(FD_FILESTAT_SET_TIMES) | R(POLL_FD_READWRITE))
#define DIR_RIGHTS (R(FD_FDSTAT_SET_FLAGS) | R(FD_SYNC) | R(FD_ADVISE) | R(PATH_CREATE_DIRECTORY) | R(PATH_CREATE_FILE) | R(PATH_LINK_SOURCE) | \
                    R(PATH_LINK_TARGET) | R(PATH_OPEN) | R(FD_READDIR) | R(PATH_READLINK) | R(PATH_RENAME_SOURCE) | R(PATH_RENAME_TARGET) | \
                    R(PATH_FILESTAT_GET) | R(PATH_FILESTAT_SET_SIZE) | R(PATH_FILESTAT_SET_TIMES) | R(FD_FILESTAT_GET) | R(FD_FILESTAT_SET_TIMES) | \
                    R(PATH_SYMLINK) | R(PATH_REMOVE_DIRECTORY) | R(PATH_UNLINK_FILE) | R(POLL_FD_READWRITE) | R(FD_DATASYNC))

// ---- nodes -------------------------------------------------------------------------------------------------------------------------
typedef struct Node Node;
typedef struct {
  char* name;          // not NUL-terminated by contract, but a NUL is stored after it
  uint32_t name_len;
  __wasi_inode_t ino;
  uint64_t seq;        // the readdir cookie that follows this entry: increases in creation order, "." is 1 and ".." is 2
} DirEnt;

struct Node {
  bool used;
  __wasi_inode_t parent;   // directories: the directory that holds it (the root is its own parent)
  __wasi_filestat_t stat;
  uint32_t fdesc_count;
  union {
    struct { uint8_t* data; uint64_t cap; } file;           // size is stat.size
    struct { DirEnt* ents; uint32_t n, cap; uint64_t next_seq; } dir;
    struct { char* target; } link;                           // length is stat.size
  };
  __wasi_inode_t next_free;
};

typedef struct {
  bool in_use;
  __wasi_fdstat_t stat;     // filetype, flags, rights
  __wasi_inode_t inode;
  __wasi_filesize_t offset;
  bool is_prestat;
} FDesc;

enum { kStdinDevice = 0, kStdoutDevice = 1, kStderrDevice = 2, kMemDevice = 3 };

static Node g_nodes[MAX_NODES];
static FDesc g_fdescs[MAX_FDS];
static __wasi_inode_t g_free_list;
static char g_path_buf[MAX_PATH];
static Node* g_root_node;

static __wasi_timestamp_t Now(void) { return (__wasi_timestamp_t)(host_now_ms() * 1000000.0); }
static Node* GetNode(__wasi_inode_t i) { return &g_nodes[i]; }
static __wasi_inode_t GetInode(Node* n) { return (__wasi_inode_t)(n - g_nodes); }
static bool IsFile(Node* n) { return n->stat.filetype == __WASI_FILETYPE_REGULAR_FILE; }
static bool IsDir(Node* n) { return n->stat.filetype == __WASI_FILETYPE_DIRECTORY; }
static bool IsLink(Node* n) { return n->stat.filetype == __WASI_FILETYPE_SYMBOLIC_LINK; }
static bool IsMem(Node* n) { return n->stat.dev == kMemDevice; }

static void InitInodes(void) {
  for (__wasi_inode_t i = 0; i < MAX_NODES; ++i) g_nodes[i].next_free = i + 1;
  g_nodes[MAX_NODES - 1].next_free = INVALID_INODE;
  g_free_list = 0;
}

static Node* NewNode(__wasi_filetype_t type, __wasi_device_t dev) {
  if (g_free_list == INVALID_INODE) return NULL;
  Node* n = &g_nodes[g_free_list];
  g_free_list = n->next_free;
  memset(n, 0, sizeof(*n));
  n->used = true;
  n->stat.dev = dev;
  n->stat.ino = GetInode(n);
  n->stat.filetype = type;
  n->stat.nlink = 0;
  n->parent = n->stat.ino;
  n->stat.atim = n->stat.mtim = n->stat.ctim = Now();
  return n;
}

static void FreeNode(Node* n) {
  if (IsDir(n)) {
    for (uint32_t i = 0; i < n->dir.n; ++i) free(n->dir.ents[i].name);
    free(n->dir.ents);
  } else if (IsFile(n)) {
    free(n->file.data);
  } else if (IsLink(n)) {
    free(n->link.target);
  }
  __wasi_inode_t inode = GetInode(n);
  memset(n, 0, sizeof(*n));
  n->next_free = g_free_list;
  g_free_list = inode;
}

static void MaybeFree(Node* n) {
  if (n->stat.nlink == 0 && n->fdesc_count == 0 && n->used) FreeNode(n);
}

static void Touch(Node* n, bool data) {
  __wasi_timestamp_t now = Now();
  n->stat.ctim = now;
  if (data) n->stat.mtim = now;
}

// ---- directories -------------------------------------------------------------------------------------------------------------------
static int FindEnt(Node* dir, const char* name, size_t len) {
  for (uint32_t i = 0; i < dir->dir.n; ++i) {
    DirEnt* e = &dir->dir.ents[i];
    if (e->name_len == len && memcmp(e->name, name, len) == 0) return (int)i;
  }
  return -1;
}

static bool AddEnt(Node* dir, const char* name, size_t len, __wasi_inode_t ino) {
  if (dir->dir.n == dir->dir.cap) {
    uint32_t cap = dir->dir.cap ? dir->dir.cap * 2 : 8;
    DirEnt* ents = realloc(dir->dir.ents, cap * sizeof(DirEnt));
    if (!ents) return false;
    dir->dir.ents = ents;
    dir->dir.cap = cap;
  }
  char* copy = malloc(len + 1);
  if (!copy) return false;
  memcpy(copy, name, len);
  copy[len] = 0;
  DirEnt* e = &dir->dir.ents[dir->dir.n++];
  e->name = copy;
  e->name_len = (uint32_t)len;
  e->ino = ino;
  e->seq = ++dir->dir.next_seq;
  Touch(dir, true);
  return true;
}

static void RemoveEnt(Node* dir, int index) {
  free(dir->dir.ents[index].name);
  memmove(&dir->dir.ents[index], &dir->dir.ents[index + 1], (dir->dir.n - index - 1) * sizeof(DirEnt));
  --dir->dir.n;
  Touch(dir, true);
}

static Node* NewDirectory(Node* parent) {
  Node* d = NewNode(__WASI_FILETYPE_DIRECTORY, kMemDevice);
  if (!d) return NULL;
  d->stat.size = 4096;
  d->stat.nlink = 1;
  d->parent = parent ? GetInode(parent) : GetInode(d);
  if (!AddEnt(d, ".", 1, GetInode(d)) || !AddEnt(d, "..", 2, d->parent)) return NULL;
  return d;
}

static bool DirIsEmpty(Node* d) { return d->dir.n <= 2; }

// ---- file contents -----------------------------------------------------------------------------------------------------------------
static __wasi_errno_t SetSize(Node* n, uint64_t new_size) {
  uint64_t old = n->stat.size;
  if (new_size > old) {
    if (new_size > 0x7fffffffu) return __WASI_ERRNO_FBIG;
    if (new_size > n->file.cap) {
      uint64_t cap = n->file.cap ? n->file.cap : 64;
      while (cap < new_size) cap *= 2;
      if (cap > 0x7fffffffu) cap = new_size;
      uint8_t* data = realloc(n->file.data, cap);
      if (!data) return __WASI_ERRNO_NOSPC;
      n->file.data = data;
      n->file.cap = cap;
    }
    memset(n->file.data + old, 0, new_size - old);
  }
  n->stat.size = new_size;
  Touch(n, true);
  return __WASI_ERRNO_SUCCESS;
}

// ---- file descriptors --------------------------------------------------------------------------------------------------------------
static FDesc* GetFDesc(__wasi_fd_t fd) { return fd < MAX_FDS && g_fdescs[fd].in_use ? &g_fdescs[fd] : NULL; }

static FDesc* NewFD(Node* node, __wasi_fdflags_t flags, __wasi_rights_t base, __wasi_rights_t inh, bool prestat, __wasi_fd_t* out) {
  for (__wasi_fd_t i = 0; i < MAX_FDS; ++i) {
    FDesc* f = &g_fdescs[i];
    if (!f->in_use) {
      memset(f, 0, sizeof(*f));
      f->in_use = true;
      f->inode = GetInode(node);
      f->stat.fs_filetype = node->stat.filetype;
      f->stat.fs_flags = flags;
      f->stat.fs_rights_base = base;
      f->stat.fs_rights_inheriting = inh;
      f->is_prestat = prestat;
      node->fdesc_count++;
      *out = i;
      return f;
    }
  }
  return NULL;
}

static void ReleaseFD(FDesc* f) {
  Node* n = GetNode(f->inode);
  f->in_use = false;
  ASSERT(n->fdesc_count > 0);
  --n->fdesc_count;
  MaybeFree(n);
}

// Looks up |fd| and checks that it has all the |rights|.
static __wasi_errno_t CheckFD(__wasi_fd_t fd, __wasi_rights_t rights, FDesc** out) {
  FDesc* f = GetFDesc(fd);
  if (!f) return __WASI_ERRNO_BADF;
  if ((f->stat.fs_rights_base & rights) != rights) return __WASI_ERRNO_NOTCAPABLE;
  *out = f;
  return __WASI_ERRNO_SUCCESS;
}

static __wasi_errno_t CheckDirFD(__wasi_fd_t fd, __wasi_rights_t rights, FDesc** out) {
  FDesc* f = GetFDesc(fd);
  if (!f) return __WASI_ERRNO_BADF;
  if (!IsDir(GetNode(f->inode))) return __WASI_ERRNO_NOTDIR;
  if ((f->stat.fs_rights_base & rights) != rights) return __WASI_ERRNO_NOTCAPABLE;
  *out = f;
  return __WASI_ERRNO_SUCCESS;
}

static void CreateStdFds(void) {
  __wasi_fd_t fd;
  Node* in = NewNode(__WASI_FILETYPE_CHARACTER_DEVICE, kStdinDevice); in->stat.nlink = 1;
  NewFD(in, 0, R(FD_READ) | R(FD_FDSTAT_SET_FLAGS) | R(FD_FILESTAT_GET) | R(POLL_FD_READWRITE) | R(FD_ADVISE) | R(FD_SYNC) | R(FD_DATASYNC), 0, false, &fd);
  ASSERT(fd == 0);
  Node* out = NewNode(__WASI_FILETYPE_CHARACTER_DEVICE, kStdoutDevice); out->stat.nlink = 1;
  NewFD(out, __WASI_FDFLAGS_APPEND, R(FD_WRITE) | R(FD_FDSTAT_SET_FLAGS) | R(FD_FILESTAT_GET) | R(POLL_FD_READWRITE) | R(FD_ADVISE) | R(FD_SYNC) | R(FD_DATASYNC), 0, false, &fd);
  ASSERT(fd == 1);
  Node* err = NewNode(__WASI_FILETYPE_CHARACTER_DEVICE, kStderrDevice); err->stat.nlink = 1;
  NewFD(err, __WASI_FDFLAGS_APPEND, R(FD_WRITE) | R(FD_FDSTAT_SET_FLAGS) | R(FD_FILESTAT_GET) | R(POLL_FD_READWRITE) | R(FD_ADVISE) | R(FD_SYNC) | R(FD_DATASYNC), 0, false, &fd);
  ASSERT(fd == 2);
  Node* root = NewDirectory(NULL);
  g_root_node = root;
  NewFD(root, 0, DIR_RIGHTS, DIR_RIGHTS | FILE_RIGHTS, true, &fd);
  ASSERT(fd == 3);
}

WASM_EXPORT void init(void) {
  InitInodes();
  CreateStdFds();
}

// ---- path resolution ---------------------------------------------------------------------------------------------------------------
typedef struct {
  __wasi_errno_t err;
  Node* parent;        // the directory that holds the last component (or would hold it); NULL for a path like "." at the top
  Node* node;          // what the path names, NULL if nothing (then the parent is where it would be created)
  int ent;             // index of the entry in parent, -1 if none
  const char* name;    // the last component, inside |storage|
  size_t name_len;
  bool trailing_slash; // the path ended with "/"
  bool dot;            // the last component was "." or ".." (or the path is empty after normalising): no name to create or remove
  char* storage;       // owns |name|; ResFree() it
} Res;

static void ResFree(Res* r) { free(r->storage); r->storage = NULL; }

// Resolves |path| from the directory |start|. Intermediate symbolic links are always followed; the last one only with |follow|
// (or when the path ends with a slash). Never leaves |start| (".." there is ENOTCAPABLE), and paths do not start with "/".
static Res Resolve(Node* start, const char* path, size_t len, bool follow) {
  Res res = {0};
  res.ent = -1;
  if (len == 0) { res.err = __WASI_ERRNO_NOENT; return res; }
  if (len > MAX_PATH) { res.err = __WASI_ERRNO_NAMETOOLONG; return res; }
  if (path[0] == '/') { res.err = __WASI_ERRNO_NOTCAPABLE; return res; }
  char* work = malloc(len + 1);
  if (!work) { res.err = __WASI_ERRNO_NOMEM; return res; }
  memcpy(work, path, len);
  work[len] = 0;
  res.storage = work;
  const char* p = work;
  const char* end = work + len;
  Node* cur = start;
  int depth = 0, links = 0;
  for (;;) {
    while (p < end && *p == '/') ++p;
    if (p >= end) {   // only slashes left (or nothing, after a ".." or "." ): the path names |cur|
      res.node = cur; res.parent = depth > 0 || cur != start ? GetNode(cur->parent) : NULL; res.dot = true; res.trailing_slash = len > 0 && path[len - 1] == '/';
      res.name = "."; res.name_len = 1;
      return res;
    }
    const char* comp = p;
    while (p < end && *p != '/') ++p;
    size_t clen = p - comp;
    const char* q = p;
    while (q < end && *q == '/') ++q;
    bool last = q >= end;
    bool trailing = last && p < end;
    if (clen > MAX_NAME) { res.err = __WASI_ERRNO_NAMETOOLONG; return res; }
    if (clen == 1 && comp[0] == '.') {
      if (last) { res.node = cur; res.parent = depth > 0 ? GetNode(cur->parent) : NULL; res.dot = true; res.trailing_slash = trailing; res.name = comp; res.name_len = 1; return res; }
      continue;
    }
    if (clen == 2 && comp[0] == '.' && comp[1] == '.') {
      if (depth == 0) { res.err = __WASI_ERRNO_NOTCAPABLE; return res; }
      cur = GetNode(cur->parent);
      --depth;
      if (last) { res.node = cur; res.parent = depth > 0 ? GetNode(cur->parent) : NULL; res.dot = true; res.trailing_slash = trailing; res.name = comp; res.name_len = 2; return res; }
      continue;
    }
    int ent = FindEnt(cur, comp, clen);
    if (ent < 0) {
      if (last) { res.parent = cur; res.name = comp; res.name_len = clen; res.trailing_slash = trailing; return res; }
      res.err = __WASI_ERRNO_NOENT;
      return res;
    }
    Node* child = GetNode(cur->dir.ents[ent].ino);
    if (IsLink(child) && (!last || follow || trailing)) {
      if (++links > MAX_SYMLINKS) { res.err = __WASI_ERRNO_LOOP; return res; }
      const char* target = child->link.target;
      size_t tlen = child->stat.size;
      if (tlen == 0) { res.err = __WASI_ERRNO_NOENT; return res; }
      if (target[0] == '/') { res.err = __WASI_ERRNO_NOTCAPABLE; return res; }
      size_t rest = end - p;
      char* nw = malloc(tlen + rest + 1);
      if (!nw) { res.err = __WASI_ERRNO_NOMEM; return res; }
      memcpy(nw, target, tlen);
      memcpy(nw + tlen, p, rest);
      nw[tlen + rest] = 0;
      free(work);
      work = nw; res.storage = work; p = work; end = work + tlen + rest;
      continue;
    }
    if (last) {
      res.parent = cur; res.node = child; res.ent = ent; res.name = comp; res.name_len = clen; res.trailing_slash = trailing;
      return res;
    }
    if (!IsDir(child)) { res.err = __WASI_ERRNO_NOTDIR; return res; }
    cur = child;
    ++depth;
  }
}

static __wasi_errno_t CopyPath(const char* path, size_t path_len, char** out) {
  if (path_len > MAX_PATH) return __WASI_ERRNO_NAMETOOLONG;
  char* p = malloc(path_len + 1);
  if (!p) return __WASI_ERRNO_NOMEM;
  if (path_len) copy_in(p, path, path_len);
  p[path_len] = 0;
  *out = p;
  return __WASI_ERRNO_SUCCESS;
}

// ---- reading and writing -----------------------------------------------------------------------------------------------------------
static __wasi_errno_t GetIovecs(const void* guest, size_t n, __wasi_iovec_t** out) {
  if (n > 1024 * 1024) return __WASI_ERRNO_INVAL;
  __wasi_iovec_t* v = malloc((n ? n : 1) * sizeof(*v));
  if (!v) return __WASI_ERRNO_NOMEM;
  if (n) copy_in(v, guest, n * sizeof(*v));
  *out = v;
  return __WASI_ERRNO_SUCCESS;
}

static size_t ReadAt(Node* node, __wasi_iovec_t* iovs, size_t n, uint64_t offset) {
  size_t total = 0;
  for (size_t i = 0; i < n; ++i) {
    uint64_t pos = offset + total;
    uint64_t avail = pos < node->stat.size ? node->stat.size - pos : 0;
    size_t len = iovs[i].buf_len;
    if (len > avail) len = (size_t)avail;
    if (len) copy_out(iovs[i].buf, node->file.data + pos, len);
    total += len;
    if (len < iovs[i].buf_len) break;
  }
  return total;
}

static __wasi_errno_t WriteAt(Node* node, __wasi_iovec_t* iovs, size_t n, uint64_t offset, size_t* written) {
  uint64_t total = 0;
  for (size_t i = 0; i < n; ++i) total += iovs[i].buf_len;
  if (total == 0) { *written = 0; return __WASI_ERRNO_SUCCESS; }
  if (offset + total < offset) return __WASI_ERRNO_FBIG;
  if (offset + total > node->stat.size) {
    uint64_t old = node->stat.size;
    __wasi_errno_t e = SetSize(node, offset + total);
    if (e) return e;
    // (SetSize cleared everything from the old end on, which is what a gap between the old end and |offset| must be)
    (void)old;
  }
  uint64_t pos = offset;
  for (size_t i = 0; i < n; ++i) {
    if (iovs[i].buf_len) copy_in(node->file.data + pos, iovs[i].buf, iovs[i].buf_len);
    pos += iovs[i].buf_len;
  }
  Touch(node, true);
  *written = (size_t)total;
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_read(__wasi_fd_t fd, const __wasi_iovec_t *iovs, size_t iovs_len, size_t *nread) {
  FDesc* f;
  __wasi_errno_t e = CheckFD(fd, R(FD_READ), &f);
  if (e) return e;
  Node* node = GetNode(f->inode);
  if (IsDir(node)) return __WASI_ERRNO_ISDIR;
  if (node->stat.dev == kStdinDevice) return host_read(0, iovs, iovs_len, nread);
  if (!IsMem(node)) return __WASI_ERRNO_BADF;
  __wasi_iovec_t* v;
  if ((e = GetIovecs(iovs, iovs_len, &v))) return e;
  size_t total = ReadAt(node, v, iovs_len, f->offset);
  free(v);
  f->offset += total;
  node->stat.atim = Now();
  copy_out(nread, &total, sizeof(*nread));
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_pread(__wasi_fd_t fd, const __wasi_iovec_t *iovs, size_t iovs_len, __wasi_filesize_t offset, size_t *nread) {
  FDesc* f;
  __wasi_errno_t e = CheckFD(fd, R(FD_READ) | R(FD_SEEK), &f);
  if (e) return e;
  Node* node = GetNode(f->inode);
  if (IsDir(node)) return __WASI_ERRNO_ISDIR;
  if (!IsMem(node) || !IsFile(node)) return __WASI_ERRNO_SPIPE;
  __wasi_iovec_t* v;
  if ((e = GetIovecs(iovs, iovs_len, &v))) return e;
  size_t total = ReadAt(node, v, iovs_len, offset);
  free(v);
  copy_out(nread, &total, sizeof(*nread));
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_write(__wasi_fd_t fd, const __wasi_ciovec_t *iovs, size_t iovs_len, size_t *nwritten) {
  FDesc* f;
  __wasi_errno_t e = CheckFD(fd, R(FD_WRITE), &f);
  if (e) return e;
  Node* node = GetNode(f->inode);
  if (IsDir(node)) return __WASI_ERRNO_ISDIR;
  if (node->stat.dev == kStdoutDevice || node->stat.dev == kStderrDevice) return host_write(node->stat.dev, iovs, iovs_len, nwritten);
  if (!IsMem(node) || !IsFile(node)) return __WASI_ERRNO_BADF;
  __wasi_iovec_t* v;
  if ((e = GetIovecs(iovs, iovs_len, &v))) return e;
  if (f->stat.fs_flags & __WASI_FDFLAGS_APPEND) f->offset = node->stat.size;
  size_t written = 0;
  e = WriteAt(node, v, iovs_len, f->offset, &written);
  free(v);
  if (e) return e;
  f->offset += written;
  copy_out(nwritten, &written, sizeof(*nwritten));
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_pwrite(__wasi_fd_t fd, const __wasi_ciovec_t *iovs, size_t iovs_len, __wasi_filesize_t offset, size_t *nwritten) {
  FDesc* f;
  __wasi_errno_t e = CheckFD(fd, R(FD_WRITE) | R(FD_SEEK), &f);
  if (e) return e;
  Node* node = GetNode(f->inode);
  if (IsDir(node)) return __WASI_ERRNO_ISDIR;
  if (!IsMem(node) || !IsFile(node)) return __WASI_ERRNO_SPIPE;
  __wasi_iovec_t* v;
  if ((e = GetIovecs(iovs, iovs_len, &v))) return e;
  // (like Linux, an O_APPEND file gets the data at its end whatever the offset)
  if (f->stat.fs_flags & __WASI_FDFLAGS_APPEND) offset = node->stat.size;
  size_t written = 0;
  e = WriteAt(node, v, iovs_len, offset, &written);
  free(v);
  if (e) return e;
  copy_out(nwritten, &written, sizeof(*nwritten));
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_seek(__wasi_fd_t fd, __wasi_filedelta_t offset, __wasi_whence_t whence, __wasi_filesize_t *newoffset) {
  FDesc* f = GetFDesc(fd);
  if (!f) return __WASI_ERRNO_BADF;
  __wasi_rights_t need = whence == __WASI_WHENCE_CUR && offset == 0 ? R(FD_TELL) : R(FD_SEEK);   // (a plain "where am I" needs only FD_TELL)
  if ((f->stat.fs_rights_base & need) != need) return __WASI_ERRNO_NOTCAPABLE;
  Node* node = GetNode(f->inode);
  if (!IsMem(node) || IsLink(node)) return __WASI_ERRNO_SPIPE;
  int64_t base;
  switch (whence) {
    case __WASI_WHENCE_CUR: base = (int64_t)f->offset; break;
    case __WASI_WHENCE_END: base = IsDir(node) ? 0 : (int64_t)node->stat.size; break;
    case __WASI_WHENCE_SET: base = 0; break;
    default: return __WASI_ERRNO_INVAL;
  }
  int64_t pos = base + offset;
  if (pos < 0 || (offset > 0 && pos < base)) return __WASI_ERRNO_INVAL;
  f->offset = (uint64_t)pos;
  copy_out(newoffset, &f->offset, sizeof(*newoffset));
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_tell(__wasi_fd_t fd, __wasi_filesize_t *offset) {
  FDesc* f;
  __wasi_errno_t e = CheckFD(fd, R(FD_TELL), &f);
  if (e) return e;
  if (!IsMem(GetNode(f->inode))) return __WASI_ERRNO_SPIPE;
  copy_out(offset, &f->offset, sizeof(*offset));
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_close(__wasi_fd_t fd) {
  FDesc* f = GetFDesc(fd);
  if (!f) return __WASI_ERRNO_BADF;
  ReleaseFD(f);
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_renumber(__wasi_fd_t from, __wasi_fd_t to) {
  FDesc* a = GetFDesc(from);
  FDesc* b = GetFDesc(to);
  if (!a || !b) return __WASI_ERRNO_BADF;
  if (from == to) return __WASI_ERRNO_SUCCESS;
  FDesc moved = *a;
  a->in_use = false;
  Node* an = GetNode(moved.inode);
  an->fdesc_count++;      // (keep the node alive while |to| is released)
  ReleaseFD(b);
  *b = moved;
  b->in_use = true;
  an->fdesc_count--;      // the count already included |from|, which no longer exists
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_sync(__wasi_fd_t fd) { FDesc* f; return CheckFD(fd, R(FD_SYNC), &f); }
WASM_EXPORT __wasi_errno_t fd_datasync(__wasi_fd_t fd) { FDesc* f; return CheckFD(fd, R(FD_DATASYNC), &f); }

WASM_EXPORT __wasi_errno_t fd_advise(__wasi_fd_t fd, __wasi_filesize_t offset, __wasi_filesize_t len, __wasi_advice_t advice) {
  FDesc* f;
  __wasi_errno_t e = CheckFD(fd, R(FD_ADVISE), &f);
  if (e) return e;
  if (advice > __WASI_ADVICE_NOREUSE) return __WASI_ERRNO_INVAL;
  if (IsDir(GetNode(f->inode))) return __WASI_ERRNO_BADF;
  if (!IsMem(GetNode(f->inode))) return __WASI_ERRNO_SPIPE;
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_allocate(__wasi_fd_t fd, __wasi_filesize_t offset, __wasi_filesize_t len) {
  FDesc* f;
  __wasi_errno_t e = CheckFD(fd, R(FD_ALLOCATE), &f);
  if (e) return e;
  Node* node = GetNode(f->inode);
  if (IsDir(node)) return __WASI_ERRNO_BADF;
  if (!IsMem(node) || !IsFile(node)) return __WASI_ERRNO_SPIPE;
  if (len == 0) return __WASI_ERRNO_INVAL;
  if (offset + len < offset) return __WASI_ERRNO_FBIG;
  if (offset + len > node->stat.size) return SetSize(node, offset + len);
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_fdstat_get(__wasi_fd_t fd, __wasi_fdstat_t *buf) {
  FDesc* f = GetFDesc(fd);
  if (!f) return __WASI_ERRNO_BADF;
  __wasi_fdstat_t s;
  memset(&s, 0, sizeof(s));
  s.fs_filetype = GetNode(f->inode)->stat.filetype;
  s.fs_flags = f->stat.fs_flags;
  s.fs_rights_base = f->stat.fs_rights_base;
  s.fs_rights_inheriting = f->stat.fs_rights_inheriting;
  copy_out(buf, &s, sizeof(s));
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_fdstat_set_flags(__wasi_fd_t fd, __wasi_fdflags_t flags) {
  FDesc* f;
  __wasi_errno_t e = CheckFD(fd, R(FD_FDSTAT_SET_FLAGS), &f);
  if (e) return e;
  if (flags & ~(__WASI_FDFLAGS_APPEND | __WASI_FDFLAGS_DSYNC | __WASI_FDFLAGS_NONBLOCK | __WASI_FDFLAGS_RSYNC | __WASI_FDFLAGS_SYNC)) return __WASI_ERRNO_INVAL;
  f->stat.fs_flags = flags;
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_fdstat_set_rights(__wasi_fd_t fd, __wasi_rights_t base, __wasi_rights_t inheriting) {
  FDesc* f = GetFDesc(fd);
  if (!f) return __WASI_ERRNO_BADF;
  // rights can only be dropped
  if ((base & ~f->stat.fs_rights_base) || (inheriting & ~f->stat.fs_rights_inheriting)) return __WASI_ERRNO_NOTCAPABLE;
  f->stat.fs_rights_base = base;
  f->stat.fs_rights_inheriting = inheriting;
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_filestat_get(__wasi_fd_t fd, __wasi_filestat_t *buf) {
  FDesc* f;
  __wasi_errno_t e = CheckFD(fd, R(FD_FILESTAT_GET), &f);
  if (e) return e;
  copy_out(buf, &GetNode(f->inode)->stat, sizeof(*buf));
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_filestat_set_size(__wasi_fd_t fd, __wasi_filesize_t size) {
  FDesc* f;
  __wasi_errno_t e = CheckFD(fd, R(FD_FILESTAT_SET_SIZE), &f);
  if (e) return e;
  Node* node = GetNode(f->inode);
  if (IsDir(node)) return __WASI_ERRNO_ISDIR;
  if (!IsFile(node) || !IsMem(node)) return __WASI_ERRNO_INVAL;
  return SetSize(node, size);
}

static __wasi_errno_t SetTimes(Node* n, __wasi_timestamp_t atim, __wasi_timestamp_t mtim, __wasi_fstflags_t fl) {
  const __wasi_fstflags_t a = __WASI_FSTFLAGS_ATIM, an = __WASI_FSTFLAGS_ATIM_NOW, m = __WASI_FSTFLAGS_MTIM, mn = __WASI_FSTFLAGS_MTIM_NOW;
  if ((fl & ~(a | an | m | mn)) || ((fl & a) && (fl & an)) || ((fl & m) && (fl & mn))) return __WASI_ERRNO_INVAL;
  __wasi_timestamp_t now = Now();
  if (fl & a) n->stat.atim = atim; else if (fl & an) n->stat.atim = now;
  if (fl & m) n->stat.mtim = mtim; else if (fl & mn) n->stat.mtim = now;
  n->stat.ctim = now;
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_filestat_set_times(__wasi_fd_t fd, __wasi_timestamp_t atim, __wasi_timestamp_t mtim, __wasi_fstflags_t fl) {
  FDesc* f;
  __wasi_errno_t e = CheckFD(fd, R(FD_FILESTAT_SET_TIMES), &f);
  if (e) return e;
  return SetTimes(GetNode(f->inode), atim, mtim, fl);
}

// ---- prestat -----------------------------------------------------------------------------------------------------------------------
static const char kPrestatName[] = "/";
#define PRESTAT_NAME_LEN (sizeof(kPrestatName) - 1)

WASM_EXPORT __wasi_errno_t fd_prestat_get(__wasi_fd_t fd, __wasi_prestat_t *buf) {
  FDesc* f = GetFDesc(fd);
  if (!f || !f->is_prestat) return __WASI_ERRNO_BADF;
  __wasi_prestat_t prestat;
  memset(&prestat, 0, sizeof(prestat));
  prestat.tag = __WASI_PREOPENTYPE_DIR;
  prestat.u.dir.pr_name_len = PRESTAT_NAME_LEN;
  copy_out(buf, &prestat, sizeof(*buf));
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t fd_prestat_dir_name(__wasi_fd_t fd, char *path, size_t path_len) {
  FDesc* f = GetFDesc(fd);
  if (!f || !f->is_prestat) return __WASI_ERRNO_BADF;
  if (path_len < PRESTAT_NAME_LEN) return __WASI_ERRNO_NAMETOOLONG;
  copy_out(path, kPrestatName, PRESTAT_NAME_LEN);
  return __WASI_ERRNO_SUCCESS;
}

// ---- directories -------------------------------------------------------------------------------------------------------------------
WASM_EXPORT __wasi_errno_t fd_readdir(__wasi_fd_t fd, void *buf, size_t buf_len, __wasi_dircookie_t cookie, size_t *bufused) {
  FDesc* f;
  __wasi_errno_t e = CheckFD(fd, R(FD_READDIR), &f);
  if (e) return e;
  Node* dir = GetNode(f->inode);
  if (!IsDir(dir)) return __WASI_ERRNO_NOTDIR;
  // Entries are written packed (a 24 byte header, then the name without a NUL). The last one is cut off at the end of the buffer,
  // so a full buffer (bufused == buf_len) tells the caller that there may be more.
  size_t used = 0;
  for (uint32_t i = 0; i < dir->dir.n && used < buf_len; ++i) {
    DirEnt* ent = &dir->dir.ents[i];
    if (ent->seq <= cookie) continue;
    __wasi_dirent_t h;
    memset(&h, 0, sizeof(h));
    h.d_next = ent->seq;
    h.d_ino = ent->ino;
    h.d_namlen = ent->name_len;
    h.d_type = GetNode(ent->ino)->stat.filetype;
    size_t n = sizeof(h);
    if (n > buf_len - used) n = buf_len - used;
    copy_out((char*)buf + used, &h, n);
    used += n;
    n = ent->name_len;
    if (n > buf_len - used) n = buf_len - used;
    if (n) copy_out((char*)buf + used, ent->name, n);
    used += n;
  }
  copy_out(bufused, &used, sizeof(*bufused));
  return __WASI_ERRNO_SUCCESS;
}

// ---- paths -------------------------------------------------------------------------------------------------------------------------
static Node* StartDir(FDesc* f) { return GetNode(f->inode); }

static __wasi_errno_t LinkIn(Node* parent, const char* name, size_t len, Node* n) {
  if (!AddEnt(parent, name, len, GetInode(n))) return __WASI_ERRNO_NOSPC;
  n->stat.nlink++;
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t path_create_directory(__wasi_fd_t fd, const char *path, size_t path_len) {
  FDesc* f;
  __wasi_errno_t e = CheckDirFD(fd, R(PATH_CREATE_DIRECTORY), &f);
  if (e) return e;
  char* p;
  if ((e = CopyPath(path, path_len, &p))) return e;
  Res r = Resolve(StartDir(f), p, path_len, false);
  free(p);
  if (r.err) { ResFree(&r); return r.err; }
  if (r.node) { ResFree(&r); return __WASI_ERRNO_EXIST; }
  Node* d = NewDirectory(r.parent);
  if (!d) { ResFree(&r); return __WASI_ERRNO_NOSPC; }
  e = LinkIn(r.parent, r.name, r.name_len, d);
  if (e) { d->stat.nlink = 0; MaybeFree(d); }
  ResFree(&r);
  return e;
}

static void FillStat(Node* n, __wasi_filestat_t* out) {
  copy_out(out, &n->stat, sizeof(*out));
}

WASM_EXPORT __wasi_errno_t path_filestat_get(__wasi_fd_t fd, __wasi_lookupflags_t flags, const char *path, size_t path_len, __wasi_filestat_t *buf) {
  FDesc* f;
  __wasi_errno_t e = CheckDirFD(fd, R(PATH_FILESTAT_GET), &f);
  if (e) return e;
  char* p;
  if ((e = CopyPath(path, path_len, &p))) return e;
  Res r = Resolve(StartDir(f), p, path_len, flags & __WASI_LOOKUPFLAGS_SYMLINK_FOLLOW);
  free(p);
  if (r.err) { ResFree(&r); return r.err; }
  if (!r.node) { ResFree(&r); return __WASI_ERRNO_NOENT; }
  if (r.trailing_slash && !IsDir(r.node)) { ResFree(&r); return __WASI_ERRNO_NOTDIR; }
  FillStat(r.node, buf);
  ResFree(&r);
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t path_filestat_set_times(__wasi_fd_t fd, __wasi_lookupflags_t flags, const char *path, size_t path_len,
                                                   __wasi_timestamp_t atim, __wasi_timestamp_t mtim, __wasi_fstflags_t fl) {
  FDesc* f;
  __wasi_errno_t e = CheckDirFD(fd, R(PATH_FILESTAT_SET_TIMES), &f);
  if (e) return e;
  char* p;
  if ((e = CopyPath(path, path_len, &p))) return e;
  Res r = Resolve(StartDir(f), p, path_len, flags & __WASI_LOOKUPFLAGS_SYMLINK_FOLLOW);
  free(p);
  if (r.err) { ResFree(&r); return r.err; }
  if (!r.node) { ResFree(&r); return __WASI_ERRNO_NOENT; }
  e = SetTimes(r.node, atim, mtim, fl);
  ResFree(&r);
  return e;
}

WASM_EXPORT __wasi_errno_t path_open(__wasi_fd_t dirfd, __wasi_lookupflags_t dirflags, const char *path, size_t path_len, __wasi_oflags_t oflags,
                                     __wasi_rights_t base, __wasi_rights_t inheriting, __wasi_fdflags_t fdflags, __wasi_fd_t *fd_out) {
  FDesc* d;
  __wasi_rights_t need = R(PATH_OPEN);
  if (oflags & __WASI_OFLAGS_CREAT) need |= R(PATH_CREATE_FILE);
  if (oflags & __WASI_OFLAGS_TRUNC) need |= R(PATH_FILESTAT_SET_SIZE);
  __wasi_errno_t e = CheckDirFD(dirfd, R(PATH_OPEN), &d);
  if (e) return e;
  if ((d->stat.fs_rights_base & need) != need) return __WASI_ERRNO_NOTCAPABLE;
  if (oflags & ~(__WASI_OFLAGS_CREAT | __WASI_OFLAGS_DIRECTORY | __WASI_OFLAGS_EXCL | __WASI_OFLAGS_TRUNC)) return __WASI_ERRNO_INVAL;
  if (fdflags & ~(__WASI_FDFLAGS_APPEND | __WASI_FDFLAGS_DSYNC | __WASI_FDFLAGS_NONBLOCK | __WASI_FDFLAGS_RSYNC | __WASI_FDFLAGS_SYNC)) return __WASI_ERRNO_INVAL;
  char* p;
  if ((e = CopyPath(path, path_len, &p))) return e;
  bool follow = dirflags & __WASI_LOOKUPFLAGS_SYMLINK_FOLLOW;
  Res r = Resolve(StartDir(d), p, path_len, follow);
  free(p);
  if (r.err) { ResFree(&r); return r.err; }
  Node* node = r.node;
  if (node) {
    if (IsLink(node)) {   // only reached without SYMLINK_FOLLOW: opening a link itself is not possible
      ResFree(&r);
      return (oflags & __WASI_OFLAGS_CREAT) && (oflags & __WASI_OFLAGS_EXCL) ? __WASI_ERRNO_EXIST : __WASI_ERRNO_LOOP;
    }
    if ((oflags & __WASI_OFLAGS_CREAT) && (oflags & __WASI_OFLAGS_EXCL)) { ResFree(&r); return __WASI_ERRNO_EXIST; }
    if (r.trailing_slash && !IsDir(node)) { ResFree(&r); return __WASI_ERRNO_NOTDIR; }
    if ((oflags & __WASI_OFLAGS_DIRECTORY) && !IsDir(node)) { ResFree(&r); return __WASI_ERRNO_NOTDIR; }
    if (IsDir(node) && ((oflags & __WASI_OFLAGS_TRUNC) || (base & (R(FD_WRITE) | R(FD_ALLOCATE) | R(FD_FILESTAT_SET_SIZE))) || (fdflags & __WASI_FDFLAGS_APPEND))) {
      ResFree(&r);
      return __WASI_ERRNO_ISDIR;
    }
  } else {
    if (!(oflags & __WASI_OFLAGS_CREAT)) { ResFree(&r); return __WASI_ERRNO_NOENT; }
    if (r.trailing_slash || (oflags & __WASI_OFLAGS_DIRECTORY)) { ResFree(&r); return (oflags & __WASI_OFLAGS_DIRECTORY) ? __WASI_ERRNO_NOTDIR : __WASI_ERRNO_ISDIR; }
    if (r.dot) { ResFree(&r); return __WASI_ERRNO_ISDIR; }
    Node* n = NewNode(__WASI_FILETYPE_REGULAR_FILE, kMemDevice);
    if (!n) { ResFree(&r); return __WASI_ERRNO_NOSPC; }
    e = LinkIn(r.parent, r.name, r.name_len, n);
    if (e) { MaybeFree(n); ResFree(&r); return e; }
    node = n;
  }
  if ((oflags & __WASI_OFLAGS_TRUNC) && IsFile(node)) SetSize(node, 0);
  ResFree(&r);
  __wasi_fd_t fd;
  __wasi_rights_t inh = d->stat.fs_rights_inheriting;
  // (a directory has no use for the file rights and the other way round: they are not granted)
  __wasi_rights_t kind = IsDir(node) ? DIR_RIGHTS : (IsFile(node) ? FILE_RIGHTS : RIGHTS_ALL);
  FDesc* nf = NewFD(node, fdflags, base & inh & kind, inheriting & inh, false, &fd);
  if (!nf) { MaybeFree(node); return __WASI_ERRNO_MFILE; }
  copy_out(fd_out, &fd, sizeof(*fd_out));
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t path_readlink(__wasi_fd_t fd, const char *path, size_t path_len, char *buf, size_t buf_len, size_t *bufused) {
  FDesc* f;
  __wasi_errno_t e = CheckDirFD(fd, R(PATH_READLINK), &f);
  if (e) return e;
  char* p;
  if ((e = CopyPath(path, path_len, &p))) return e;
  Res r = Resolve(StartDir(f), p, path_len, false);
  free(p);
  if (r.err) { ResFree(&r); return r.err; }
  if (!r.node) { ResFree(&r); return __WASI_ERRNO_NOENT; }
  if (!IsLink(r.node) || r.trailing_slash) { ResFree(&r); return __WASI_ERRNO_INVAL; }
  size_t n = r.node->stat.size < buf_len ? (size_t)r.node->stat.size : buf_len;
  if (n) copy_out(buf, r.node->link.target, n);
  copy_out(bufused, &n, sizeof(*bufused));
  ResFree(&r);
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t path_remove_directory(__wasi_fd_t fd, const char *path, size_t path_len) {
  FDesc* f;
  __wasi_errno_t e = CheckDirFD(fd, R(PATH_REMOVE_DIRECTORY), &f);
  if (e) return e;
  char* p;
  if ((e = CopyPath(path, path_len, &p))) return e;
  Res r = Resolve(StartDir(f), p, path_len, false);
  free(p);
  if (r.err) { ResFree(&r); return r.err; }
  if (!r.node) { ResFree(&r); return __WASI_ERRNO_NOENT; }
  if (r.dot) { ResFree(&r); return __WASI_ERRNO_INVAL; }
  if (!IsDir(r.node)) { ResFree(&r); return __WASI_ERRNO_NOTDIR; }
  if (!DirIsEmpty(r.node)) { ResFree(&r); return __WASI_ERRNO_NOTEMPTY; }
  Node* dir = r.node;
  RemoveEnt(r.parent, r.ent);
  dir->stat.nlink = 0;
  MaybeFree(dir);
  ResFree(&r);
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t path_unlink_file(__wasi_fd_t fd, const char *path, size_t path_len) {
  FDesc* f;
  __wasi_errno_t e = CheckDirFD(fd, R(PATH_UNLINK_FILE), &f);
  if (e) return e;
  char* p;
  if ((e = CopyPath(path, path_len, &p))) return e;
  Res r = Resolve(StartDir(f), p, path_len, false);
  free(p);
  if (r.err) { ResFree(&r); return r.err; }
  if (!r.node) { ResFree(&r); return __WASI_ERRNO_NOENT; }
  if (r.dot || IsDir(r.node)) { ResFree(&r); return __WASI_ERRNO_ISDIR; }
  if (r.trailing_slash) { ResFree(&r); return __WASI_ERRNO_NOTDIR; }
  Node* n = r.node;
  RemoveEnt(r.parent, r.ent);
  --n->stat.nlink;
  Touch(n, false);
  MaybeFree(n);
  ResFree(&r);
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT __wasi_errno_t path_symlink(const char *old_path, size_t old_path_len, __wasi_fd_t fd, const char *new_path, size_t new_path_len) {
  FDesc* f;
  __wasi_errno_t e = CheckDirFD(fd, R(PATH_SYMLINK), &f);
  if (e) return e;
  if (old_path_len == 0) return __WASI_ERRNO_NOENT;
  char *target, *np;
  if ((e = CopyPath(old_path, old_path_len, &target))) return e;
  if (target[0] == '/') { free(target); return __WASI_ERRNO_NOTCAPABLE; }   // (a link may not point outside the directory tree, so not at "/" either)
  if ((e = CopyPath(new_path, new_path_len, &np))) { free(target); return e; }
  Res r = Resolve(StartDir(f), np, new_path_len, false);
  free(np);
  if (r.err) { free(target); ResFree(&r); return r.err; }
  if (r.node) { free(target); ResFree(&r); return __WASI_ERRNO_EXIST; }
  if (r.trailing_slash || r.dot) { free(target); ResFree(&r); return __WASI_ERRNO_NOENT; }
  Node* n = NewNode(__WASI_FILETYPE_SYMBOLIC_LINK, kMemDevice);
  if (!n) { free(target); ResFree(&r); return __WASI_ERRNO_NOSPC; }
  n->link.target = target;
  n->stat.size = old_path_len;
  e = LinkIn(r.parent, r.name, r.name_len, n);
  if (e) MaybeFree(n);
  ResFree(&r);
  return e;
}

WASM_EXPORT __wasi_errno_t path_link(__wasi_fd_t old_fd, __wasi_lookupflags_t old_flags, const char *old_path, size_t old_path_len,
                                     __wasi_fd_t new_fd, const char *new_path, size_t new_path_len) {
  FDesc *of, *nf;
  __wasi_errno_t e = CheckDirFD(old_fd, R(PATH_LINK_SOURCE), &of);
  if (e) return e;
  if ((e = CheckDirFD(new_fd, R(PATH_LINK_TARGET), &nf))) return e;
  char *op, *np;
  if ((e = CopyPath(old_path, old_path_len, &op))) return e;
  if ((e = CopyPath(new_path, new_path_len, &np))) { free(op); return e; }
  Res o = Resolve(StartDir(of), op, old_path_len, old_flags & __WASI_LOOKUPFLAGS_SYMLINK_FOLLOW);
  free(op);
  if (o.err) { free(np); ResFree(&o); return o.err; }
  if (!o.node) { free(np); ResFree(&o); return __WASI_ERRNO_NOENT; }
  Res n = Resolve(StartDir(nf), np, new_path_len, false);
  free(np);
  if (n.err) { ResFree(&o); ResFree(&n); return n.err; }
  if (IsDir(o.node)) e = __WASI_ERRNO_PERM;
  else if (o.trailing_slash) e = __WASI_ERRNO_NOTDIR;
  else if (n.node) e = __WASI_ERRNO_EXIST;
  else if (n.trailing_slash || n.dot) e = __WASI_ERRNO_NOENT;
  else e = LinkIn(n.parent, n.name, n.name_len, o.node);
  ResFree(&o);
  ResFree(&n);
  return e;
}

static bool IsAncestor(Node* maybe_ancestor, Node* node) {
  for (;;) {
    if (node == maybe_ancestor) return true;
    Node* up = GetNode(node->parent);
    if (up == node) return false;
    node = up;
  }
}

WASM_EXPORT __wasi_errno_t path_rename(__wasi_fd_t old_fd, const char *old_path, size_t old_path_len, __wasi_fd_t new_fd, const char *new_path, size_t new_path_len) {
  FDesc *of, *nf;
  __wasi_errno_t e = CheckDirFD(old_fd, R(PATH_RENAME_SOURCE), &of);
  if (e) return e;
  if ((e = CheckDirFD(new_fd, R(PATH_RENAME_TARGET), &nf))) return e;
  char *op, *np;
  if ((e = CopyPath(old_path, old_path_len, &op))) return e;
  if ((e = CopyPath(new_path, new_path_len, &np))) { free(op); return e; }
  Res o = Resolve(StartDir(of), op, old_path_len, false);
  free(op);
  if (o.err) { free(np); ResFree(&o); return o.err; }
  if (!o.node) { free(np); ResFree(&o); return __WASI_ERRNO_NOENT; }
  Res n = Resolve(StartDir(nf), np, new_path_len, false);
  free(np);
  e = __WASI_ERRNO_SUCCESS;
  if (n.err) e = n.err;
  else if (o.dot || n.dot) e = (o.dot && n.node == o.node) ? __WASI_ERRNO_INVAL : (n.dot && n.node ? __WASI_ERRNO_BUSY : __WASI_ERRNO_INVAL);
  else if (!IsDir(o.node) && (o.trailing_slash || n.trailing_slash)) e = __WASI_ERRNO_NOTDIR;
  else if (n.node == o.node) e = __WASI_ERRNO_SUCCESS;   // (a no-op, also between two hard links)
  else if (n.node && IsDir(n.node) && !IsDir(o.node)) e = __WASI_ERRNO_ISDIR;
  else if (n.node && !IsDir(n.node) && IsDir(o.node)) e = __WASI_ERRNO_NOTDIR;
  else if (n.node && IsDir(n.node) && !DirIsEmpty(n.node)) e = __WASI_ERRNO_NOTEMPTY;
  else if (IsDir(o.node) && IsAncestor(o.node, n.parent)) e = __WASI_ERRNO_INVAL;
  if (e || n.node == o.node) { ResFree(&o); ResFree(&n); return e; }
  Node* moved = o.node;
  Node* old_parent = o.parent;
  Node* replaced = n.node;
  // Add the new name first (it may fail), then drop the old entry and the replaced node.
  if (replaced) {
    RemoveEnt(n.parent, n.ent);
  }
  if (!AddEnt(n.parent, n.name, n.name_len, GetInode(moved))) { ResFree(&o); ResFree(&n); return __WASI_ERRNO_NOSPC; }
  RemoveEnt(old_parent, FindEnt(old_parent, o.name, o.name_len));
  if (IsDir(moved)) {
    moved->parent = GetInode(n.parent);
    int up = FindEnt(moved, "..", 2);
    moved->dir.ents[up].ino = moved->parent;
  }
  if (replaced) { --replaced->stat.nlink; if (IsDir(replaced)) replaced->stat.nlink = 0; MaybeFree(replaced); }
  Touch(moved, false);
  ResFree(&o);
  ResFree(&n);
  return __WASI_ERRNO_SUCCESS;
}

WASM_EXPORT int FdIsValid(uint32_t fd) { return GetFDesc(fd) != NULL; }

// ---- sockets: there are none, but the calls must say why ------------------------------------------------------------------------------
static __wasi_errno_t NotASocket(__wasi_fd_t fd) { return GetFDesc(fd) ? __WASI_ERRNO_NOTSOCK : __WASI_ERRNO_BADF; }
WASM_EXPORT __wasi_errno_t sock_accept(__wasi_fd_t fd, __wasi_fdflags_t flags, __wasi_fd_t* new_fd) { return NotASocket(fd); }
WASM_EXPORT __wasi_errno_t sock_recv(__wasi_fd_t fd, const __wasi_iovec_t* iovs, size_t n, __wasi_riflags_t flags, size_t* nread, __wasi_roflags_t* roflags) { return NotASocket(fd); }
WASM_EXPORT __wasi_errno_t sock_send(__wasi_fd_t fd, const __wasi_ciovec_t* iovs, size_t n, __wasi_siflags_t flags, size_t* nwritten) { return NotASocket(fd); }
WASM_EXPORT __wasi_errno_t sock_shutdown(__wasi_fd_t fd, __wasi_sdflags_t how) { return NotASocket(fd); }

// ---- helpers for the host: put files into the file system and take them out (paths are UTF-8 bytes in g_path_buf) ------------------------
typedef uint32_t wasi_inode32_t;
typedef uint32_t wasi_filesize32_t;

WASM_EXPORT void* GetPathBuf(void) { return g_path_buf; }
WASM_EXPORT size_t GetPathBufLen(void) { return sizeof(g_path_buf); }

// The host's paths are relative to the root, may use "." and "..", and never start with "/"; a leading "/" is ignored.
static Res HostResolve(size_t path_len) {
  const char* p = g_path_buf;
  while (path_len && *p == '/') { ++p; --path_len; }
  if (path_len == 0) { Res r = {0}; r.ent = -1; r.node = g_root_node; r.dot = true; r.name = "."; r.name_len = 1; return r; }
  return Resolve(g_root_node, p, path_len, true);
}

WASM_EXPORT wasi_inode32_t FindNode(size_t path_len) {
  Res r = HostResolve(path_len);
  ASSERT(!r.err && r.node);
  __wasi_inode_t inode = GetInode(r.node);
  ResFree(&r);
  return (wasi_inode32_t)inode;
}

WASM_EXPORT wasi_inode32_t AddDirectoryNode(size_t path_len) {
  Res r = HostResolve(path_len);
  ASSERT(!r.err);
  if (r.node && IsDir(r.node)) {   // already there (e.g. two tarballs that both hold the directory)
    __wasi_inode_t inode = GetInode(r.node);
    ResFree(&r);
    return (wasi_inode32_t)inode;
  }
  ASSERT(r.parent && !r.node);
  Node* d = NewDirectory(r.parent);
  ASSERT(d);
  ASSERT(LinkIn(r.parent, r.name, r.name_len, d) == 0);
  ResFree(&r);
  return (wasi_inode32_t)GetInode(d);
}

// Removes a regular file. Returns 0 on success, -1 if there is no such file.
WASM_EXPORT int RemoveFile(size_t path_len) {
  Res r = HostResolve(path_len);
  if (r.err || !r.node || !IsFile(r.node) || r.ent < 0) { ResFree(&r); return -1; }
  Node* n = r.node;
  RemoveEnt(r.parent, r.ent);
  --n->stat.nlink;
  MaybeFree(n);
  ResFree(&r);
  return 0;
}

WASM_EXPORT wasi_inode32_t AddFileNode(size_t path_len, wasi_filesize32_t file_size) {
  Res r = HostResolve(path_len);
  ASSERT(!r.err && r.parent);
  Node* n = r.node;
  if (!n) {
    n = NewNode(__WASI_FILETYPE_REGULAR_FILE, kMemDevice);
    ASSERT(n);
    ASSERT(LinkIn(r.parent, r.name, r.name_len, n) == 0);
  }
  ASSERT(IsFile(n));
  ASSERT(SetSize(n, file_size) == 0);
  ResFree(&r);
  return (wasi_inode32_t)GetInode(n);
}

WASM_EXPORT void* GetFileNodeAddress(wasi_inode32_t inode) {
  Node* node = GetNode(inode);
  ASSERT(IsFile(node));
  return node->file.data;
}

WASM_EXPORT wasi_filesize32_t GetFileNodeSize(wasi_inode32_t inode) {
  return (wasi_filesize32_t)GetNode(inode)->stat.size;
}
