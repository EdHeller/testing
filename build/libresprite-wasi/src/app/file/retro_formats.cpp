// LibreSprite | Copyright (C) 2021-2026  LibreSprite contributors
//
// This program is free software; you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 2 as
// published by the Free Software Foundation.
//
// Retro computer and console graphics. Tile formats (8x8 tiles, left to right and top to bottom; opened as 16 tiles per row):
//   .chr   NES / Famicom pattern tables, 2 bits per pixel, planes stored one after the other (16 bytes per tile)
//   .2bpp  Game Boy and Game Boy Color tiles, 2 bits per pixel, the two bits of a row side by side (16 bytes per tile)
//   .4bpp  Super Nintendo tiles, 4 bits per pixel (32 bytes per tile)
//   .md4   Sega Mega Drive / Genesis tiles, 4 bits per pixel, two pixels per byte (32 bytes per tile)
// Whole pictures:
//   .iff .lbm .ilbm  Amiga IFF ILBM (1-8 bit palette images incl. Extra Half-Brite, and 24-bit; ByteRun1 compression)
//   .scr   ZX Spectrum screen (256x192, two colours per 8x8 cell, 16 colours)
//   .koa .kla  Commodore 64 Koala Painter (160x200 multicolour, 16 colours)
// The tile and picture formats keep an indexed image: saving an RGB or grayscale image picks the nearest colour of the
// format's palette (Amiga saves RGB as a 24-bit picture).

#ifdef HAVE_CONFIG_H
#include "config.h"
#endif

#include "app/document.h"
#include "app/file/file.h"
#include "app/file/file_format.h"
#include "base/file_handle.h"
#include "doc/doc.h"
#include "doc/pixel_format.h"

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <vector>

namespace app {

using namespace base;

namespace {

using Bytes = std::vector<uint8_t>;
struct Rgb { uint8_t r, g, b; };

bool readAll(FileOp* fop, Bytes& out) {
  FileHandle handle(open_file_with_exception(fop->filename(), "rb"));
  uint8_t buf[65536];
  size_t n;
  while ((n = fread(buf, 1, sizeof(buf), handle.get())) > 0) out.insert(out.end(), buf, buf + n);
  return true;
}

bool writeAll(FileOp* fop, const Bytes& data) {
  FileHandle handle(open_file_with_exception(fop->filename(), "wb"));
  if (fwrite(data.data(), 1, data.size(), handle.get()) != data.size()) {
    fop->setError("Cannot write the file.\n");
    return false;
  }
  return true;
}

int nearest(const Rgb* pal, int n, int r, int g, int b) {
  int best = 0, bestd = 1 << 30;
  for (int i = 0; i < n; ++i) {
    const int dr = r - pal[i].r, dg = g - pal[i].g, db = b - pal[i].b;
    const int d = 2 * dr * dr + 4 * dg * dg + 3 * db * db;   // (a rough weighting of how much the eye notices each)
    if (d < bestd) { bestd = d; best = i; }
  }
  return best;
}

// The pixels of the image being saved as palette indices of a format that has |n| colours. |fixed| formats (Spectrum, C64)
// always pick the nearest colour of |pal|; for the others an index that fits is kept as it is.
struct Source {
  const Image* image;
  FileOp* fop;
  const Rgb* pal;
  int n;
  bool fixed;
  int w() const { return image->width(); }
  int h() const { return image->height(); }
  int at(int x, int y) const {
    const doc::color_t c = (x < w() && y < h()) ? get_pixel(image, x, y) : 0;
    int r = 0, g = 0, b = 0, a = 255;
    switch (image->pixelFormat()) {
      case IMAGE_INDEXED: {
        if (!fixed && (int)c < n) return (int)c;
        fop->sequenceGetColor((int)c, &r, &g, &b);
        fop->sequenceGetAlpha((int)c, &a);
        break;
      }
      case IMAGE_GRAYSCALE: r = g = b = doc::graya_getv(c); a = doc::graya_geta(c); break;
      default: r = doc::rgba_getr(c); g = doc::rgba_getg(c); b = doc::rgba_getb(c); a = doc::rgba_geta(c); break;
    }
    if (a == 0 && !fixed) return 0;
    return nearest(pal, n, r, g, b);
  }
};

Image* newIndexed(FileOp* fop, int w, int h, const Rgb* pal, int n) {
  Image* image = fop->sequenceImage(IMAGE_INDEXED, w, h);
  if (!image) return nullptr;
  fop->sequenceSetNColors(n);
  for (int i = 0; i < n; ++i) fop->sequenceSetColor(i, pal[i].r, pal[i].g, pal[i].b);
  return image;
}

// ---- tile formats -----------------------------------------------------------------------------------------------------------

struct TileSpec {
  const char* name;
  const char* extensions;
  int tileBytes;
  int colors;
  void (*decode)(const uint8_t* t, uint8_t* px);   // 64 pixels
  void (*encode)(const uint8_t* px, uint8_t* t);
  std::array<Rgb, 16> palette;
};

void decodeNes(const uint8_t* t, uint8_t* px) {
  for (int y = 0; y < 8; ++y)
    for (int x = 0; x < 8; ++x) px[y * 8 + x] = ((t[y] >> (7 - x)) & 1) | (((t[8 + y] >> (7 - x)) & 1) << 1);
}
void encodeNes(const uint8_t* px, uint8_t* t) {
  std::memset(t, 0, 16);
  for (int y = 0; y < 8; ++y)
    for (int x = 0; x < 8; ++x) {
      const int v = px[y * 8 + x];
      t[y] |= (v & 1) << (7 - x);
      t[8 + y] |= ((v >> 1) & 1) << (7 - x);
    }
}
void decodeGb(const uint8_t* t, uint8_t* px) {
  for (int y = 0; y < 8; ++y)
    for (int x = 0; x < 8; ++x) px[y * 8 + x] = ((t[2 * y] >> (7 - x)) & 1) | (((t[2 * y + 1] >> (7 - x)) & 1) << 1);
}
void encodeGb(const uint8_t* px, uint8_t* t) {
  std::memset(t, 0, 16);
  for (int y = 0; y < 8; ++y)
    for (int x = 0; x < 8; ++x) {
      const int v = px[y * 8 + x];
      t[2 * y] |= (v & 1) << (7 - x);
      t[2 * y + 1] |= ((v >> 1) & 1) << (7 - x);
    }
}
void decodeSnes(const uint8_t* t, uint8_t* px) {
  for (int y = 0; y < 8; ++y)
    for (int x = 0; x < 8; ++x) {
      const int s = 7 - x;
      px[y * 8 + x] = ((t[2 * y] >> s) & 1) | (((t[2 * y + 1] >> s) & 1) << 1) | (((t[16 + 2 * y] >> s) & 1) << 2) | (((t[17 + 2 * y] >> s) & 1) << 3);
    }
}
void encodeSnes(const uint8_t* px, uint8_t* t) {
  std::memset(t, 0, 32);
  for (int y = 0; y < 8; ++y)
    for (int x = 0; x < 8; ++x) {
      const int v = px[y * 8 + x], s = 7 - x;
      t[2 * y] |= (v & 1) << s;
      t[2 * y + 1] |= ((v >> 1) & 1) << s;
      t[16 + 2 * y] |= ((v >> 2) & 1) << s;
      t[17 + 2 * y] |= ((v >> 3) & 1) << s;
    }
}
void decodeMd(const uint8_t* t, uint8_t* px) {
  for (int y = 0; y < 8; ++y)
    for (int x = 0; x < 8; ++x) px[y * 8 + x] = (x & 1) ? (t[y * 4 + x / 2] & 15) : (t[y * 4 + x / 2] >> 4);
}
void encodeMd(const uint8_t* px, uint8_t* t) {
  for (int y = 0; y < 8; ++y)
    for (int x = 0; x < 8; x += 2) t[y * 4 + x / 2] = (px[y * 8 + x] << 4) | (px[y * 8 + x + 1] & 15);
}

std::array<Rgb, 16> grays(int n) {
  std::array<Rgb, 16> p{};
  for (int i = 0; i < 16; ++i) { const int v = i < n ? i * 255 / (n - 1) : 0; p[i] = {(uint8_t)v, (uint8_t)v, (uint8_t)v}; }
  return p;
}

const TileSpec kNes = {"nes", "chr", 16, 4, decodeNes, encodeNes, [] { auto p = grays(4); p[0] = {0, 0, 0}; p[1] = {0x7c, 0x7c, 0x7c}; p[2] = {0xbc, 0xbc, 0xbc}; p[3] = {0xfc, 0xfc, 0xfc}; return p; }()};
const TileSpec kGb = {"gameboy", "2bpp", 16, 4, decodeGb, encodeGb, [] { auto p = grays(4); p[0] = {0x9b, 0xbc, 0x0f}; p[1] = {0x8b, 0xac, 0x0f}; p[2] = {0x30, 0x62, 0x30}; p[3] = {0x0f, 0x38, 0x0f}; return p; }()};
const TileSpec kSnes = {"snes", "4bpp", 32, 16, decodeSnes, encodeSnes, grays(16)};
const TileSpec kMd = {"megadrive", "md4", 32, 16, decodeMd, encodeMd, grays(16)};

template<const TileSpec& S>
class TileFormat : public FileFormat {
  const char* onGetName() const override { return S.name; }
  const char* onGetExtensions() const override { return S.extensions; }
  int onGetFlags() const override {
    return FILE_SUPPORT_LOAD | FILE_SUPPORT_SAVE | FILE_SUPPORT_RGB | FILE_SUPPORT_RGBA | FILE_SUPPORT_GRAY | FILE_SUPPORT_GRAYA |
           FILE_SUPPORT_INDEXED | FILE_SUPPORT_SEQUENCES;
  }
  bool onLoad(FileOp* fop) override {
    Bytes data;
    readAll(fop, data);
    const int tiles = (int)(data.size() / S.tileBytes);
    if (tiles < 1) {
      fop->setError("The file is smaller than one 8x8 tile (%d bytes).\n", S.tileBytes);
      return false;
    }
    const int perRow = std::min(tiles, 16), rows = (tiles + 15) / 16;
    Image* image = newIndexed(fop, perRow * 8, rows * 8, S.palette.data(), S.colors);
    if (!image) return false;
    uint8_t px[64];
    for (int t = 0; t < tiles; ++t) {
      S.decode(&data[(size_t)t * S.tileBytes], px);
      const int ox = (t % 16) * 8, oy = (t / 16) * 8;
      for (int y = 0; y < 8; ++y)
        for (int x = 0; x < 8; ++x) put_pixel(image, ox + x, oy + y, px[y * 8 + x]);
    }
    return true;
  }
  bool onSave(FileOp* fop) override {
    Source src{fop->sequenceImage(), fop, S.palette.data(), S.colors, false};
    const int tw = (src.w() + 7) / 8, th = (src.h() + 7) / 8;
    Bytes out((size_t)tw * th * S.tileBytes);
    uint8_t px[64];
    for (int ty = 0; ty < th; ++ty)
      for (int tx = 0; tx < tw; ++tx) {
        for (int y = 0; y < 8; ++y)
          for (int x = 0; x < 8; ++x) px[y * 8 + x] = src.at(tx * 8 + x, ty * 8 + y);
        S.encode(px, &out[((size_t)ty * tw + tx) * S.tileBytes]);
      }
    return writeAll(fop, out);
  }
};

static FileFormat::Regular<TileFormat<kNes>> ffNes{"nes"};
static FileFormat::Regular<TileFormat<kGb>> ffGb{"gameboy"};
static FileFormat::Regular<TileFormat<kSnes>> ffSnes{"snes"};
static FileFormat::Regular<TileFormat<kMd>> ffMd{"megadrive"};

// ---- Amiga IFF ILBM ---------------------------------------------------------------------------------------------------------

uint32_t be32(const uint8_t* p) { return ((uint32_t)p[0] << 24) | (p[1] << 16) | (p[2] << 8) | p[3]; }
uint16_t be16(const uint8_t* p) { return (p[0] << 8) | p[1]; }
void put32(Bytes& b, uint32_t v) { for (int i = 3; i >= 0; --i) b.push_back((v >> (8 * i)) & 255); }
void put16(Bytes& b, unsigned v) { b.push_back((v >> 8) & 255); b.push_back(v & 255); }
void putTag(Bytes& b, const char* t) { b.insert(b.end(), t, t + 4); }

class IlbmFormat : public FileFormat {
  const char* onGetName() const override { return "ilbm"; }
  const char* onGetExtensions() const override { return "iff,lbm,ilbm"; }
  int onGetFlags() const override {
    return FILE_SUPPORT_LOAD | FILE_SUPPORT_SAVE | FILE_SUPPORT_RGB | FILE_SUPPORT_GRAY | FILE_SUPPORT_INDEXED | FILE_SUPPORT_SEQUENCES;
  }
  bool onLoad(FileOp* fop) override {
    Bytes f;
    readAll(fop, f);
    if (f.size() < 12 || std::memcmp(&f[0], "FORM", 4) != 0 || (std::memcmp(&f[8], "ILBM", 4) != 0 && std::memcmp(&f[8], "PBM ", 4) != 0)) {
      fop->setError("This is not an IFF ILBM picture.\n");
      return false;
    }
    const bool pbm = std::memcmp(&f[8], "PBM ", 4) == 0;   // the PC variant: one byte per pixel
    int w = 0, h = 0, planes = 0, masking = 0, compression = 0;
    uint32_t camg = 0;
    std::vector<Rgb> cmap;
    const uint8_t* body = nullptr;
    size_t bodySize = 0;
    for (size_t o = 12; o + 8 <= f.size();) {
      const uint32_t size = be32(&f[o + 4]);
      const uint8_t* d = &f[o + 8];
      const size_t avail = std::min<size_t>(size, f.size() - o - 8);
      if (!std::memcmp(&f[o], "BMHD", 4) && avail >= 20) { w = be16(d); h = be16(d + 2); planes = d[8]; masking = d[9]; compression = d[10]; }
      else if (!std::memcmp(&f[o], "CMAP", 4)) for (size_t i = 0; i + 2 < avail; i += 3) cmap.push_back({d[i], d[i + 1], d[i + 2]});
      else if (!std::memcmp(&f[o], "CAMG", 4) && avail >= 4) camg = be32(d);
      else if (!std::memcmp(&f[o], "BODY", 4)) { body = d; bodySize = avail; }
      o += 8 + size + (size & 1);
    }
    if (w <= 0 || h <= 0 || !body) { fop->setError("The IFF file has no image.\n"); return false; }
    if (compression > 1 || (masking > 2)) { fop->setError("This IFF compression is not supported.\n"); return false; }
    if (camg & 0x800) { fop->setError("HAM pictures are not supported.\n"); return false; }
    const bool deep = planes == 24 || planes == 32;
    if (!deep && (planes < 1 || planes > 8)) { fop->setError("An IFF picture with %d bit planes is not supported.\n", planes); return false; }
    // The rows' bytes, unpacked.
    const int rowBytes = pbm ? w + (w & 1) : ((w + 15) / 16) * 2;
    const int planesInRow = pbm ? 1 : planes + (masking == 1 ? 1 : 0);
    Bytes rows((size_t)rowBytes * planesInRow * h);
    size_t in = 0, out = 0;
    if (compression == 0) {
      std::memcpy(rows.data(), body, std::min(rows.size(), bodySize));
    } else {   // ByteRun1
      while (out < rows.size() && in < bodySize) {
        const int8_t c = (int8_t)body[in++];
        if (c >= 0) { for (int i = 0; i <= c && out < rows.size() && in < bodySize; ++i) rows[out++] = body[in++]; }
        else if (c != -128) { const uint8_t v = in < bodySize ? body[in++] : 0; for (int i = 0; i < 1 - c && out < rows.size(); ++i) rows[out++] = v; }
      }
    }
    if (deep) {
      Image* image = fop->sequenceImage(IMAGE_RGB, w, h);
      if (!image) return false;
      for (int y = 0; y < h; ++y)
        for (int x = 0; x < w; ++x) {
          int v[3] = {0, 0, 0};
          for (int p = 0; p < 24; ++p) {
            const uint8_t byte = rows[((size_t)y * planesInRow + p) * rowBytes + x / 8];
            if ((byte >> (7 - (x & 7))) & 1) v[p / 8] |= 1 << (p % 8);
          }
          put_pixel(image, x, y, doc::rgba(v[0], v[1], v[2], 255));
        }
      return true;
    }
    const bool ehb = planes == 6 && (camg & 0x80);
    std::vector<Rgb> pal = cmap;
    // CMAP colours of old Amiga pictures use only the high nibble of each component
    bool nibbles = !pal.empty();
    for (const Rgb& c : pal) if ((c.r & 15) || (c.g & 15) || (c.b & 15)) { nibbles = false; break; }
    if (nibbles) for (Rgb& c : pal) { c.r |= c.r >> 4; c.g |= c.g >> 4; c.b |= c.b >> 4; }
    const int ncolors = 1 << planes;
    if (ehb) { const size_t n = pal.size(); pal.resize(64); for (size_t i = 0; i < 32 && i < n; ++i) pal[32 + i] = {(uint8_t)(pal[i].r / 2), (uint8_t)(pal[i].g / 2), (uint8_t)(pal[i].b / 2)}; }
    if (pal.empty()) for (int i = 0; i < ncolors; ++i) { const int v = i * 255 / std::max(1, ncolors - 1); pal.push_back({(uint8_t)v, (uint8_t)v, (uint8_t)v}); }
    pal.resize(std::max<size_t>(pal.size(), ncolors));
    Image* image = newIndexed(fop, w, h, pal.data(), (int)std::min<size_t>(pal.size(), 256));
    if (!image) return false;
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x) {
        int v = 0;
        if (pbm) v = rows[(size_t)y * rowBytes + x];
        else for (int p = 0; p < planes; ++p) v |= ((rows[((size_t)y * planesInRow + p) * rowBytes + x / 8] >> (7 - (x & 7))) & 1) << p;
        put_pixel(image, x, y, v);
      }
    return true;
  }
  bool onSave(FileOp* fop) override {
    const Image* image = fop->sequenceImage();
    const int w = image->width(), h = image->height();
    const bool rgb = image->pixelFormat() == IMAGE_RGB || image->pixelFormat() == IMAGE_GRAYSCALE;
    int planes = 24, ncolors = 0;
    if (!rgb) {
      int maxIndex = 0;
      for (int y = 0; y < h; ++y) for (int x = 0; x < w; ++x) maxIndex = std::max<int>(maxIndex, get_pixel(image, x, y));
      ncolors = maxIndex + 1;
      planes = 1;
      while ((1 << planes) < ncolors) ++planes;
    }
    const int rowBytes = ((w + 15) / 16) * 2;
    Bytes body;
    for (int y = 0; y < h; ++y) {
      for (int p = 0; p < planes; ++p) {
        Bytes row(rowBytes, 0);
        for (int x = 0; x < w; ++x) {
          const doc::color_t c = get_pixel(image, x, y);
          int bit;
          if (!rgb) bit = (c >> p) & 1;
          else if (image->pixelFormat() == IMAGE_GRAYSCALE) bit = (doc::graya_getv(c) >> (p % 8)) & 1;
          else bit = (((p < 8 ? doc::rgba_getr(c) : p < 16 ? doc::rgba_getg(c) : doc::rgba_getb(c))) >> (p % 8)) & 1;
          if (bit) row[x / 8] |= 0x80 >> (x & 7);
        }
        // ByteRun1: runs of 3 or more equal bytes, literals otherwise
        for (size_t i = 0; i < row.size();) {
          size_t run = 1;
          while (i + run < row.size() && row[i + run] == row[i] && run < 128) ++run;
          if (run >= 3) { body.push_back((uint8_t)(257 - run)); body.push_back(row[i]); i += run; continue; }
          size_t lit = 0;
          while (i + lit < row.size() && lit < 128) {
            size_t r = 1;
            while (i + lit + r < row.size() && row[i + lit + r] == row[i + lit] && r < 3) ++r;
            if (r >= 3) break;
            ++lit;
          }
          if (lit == 0) lit = 1;
          body.push_back((uint8_t)(lit - 1));
          body.insert(body.end(), row.begin() + i, row.begin() + i + lit);
          i += lit;
        }
      }
    }
    Bytes chunks;
    putTag(chunks, "BMHD"); put32(chunks, 20);
    put16(chunks, w); put16(chunks, h); put16(chunks, 0); put16(chunks, 0);
    chunks.push_back(planes); chunks.push_back(0); chunks.push_back(1); chunks.push_back(0);
    put16(chunks, 0); chunks.push_back(1); chunks.push_back(1); put16(chunks, w); put16(chunks, h);
    if (!rgb) {
      const int n = 1 << planes;
      putTag(chunks, "CMAP"); put32(chunks, n * 3);
      for (int i = 0; i < n; ++i) {
        int r = 0, g = 0, b = 0;
        if (i < fop->sequenceGetNColors()) fop->sequenceGetColor(i, &r, &g, &b);
        chunks.push_back(r); chunks.push_back(g); chunks.push_back(b);
      }
      if (n * 3 & 1) chunks.push_back(0);
    }
    putTag(chunks, "BODY"); put32(chunks, (uint32_t)body.size());
    chunks.insert(chunks.end(), body.begin(), body.end());
    if (body.size() & 1) chunks.push_back(0);
    Bytes out;
    putTag(out, "FORM"); put32(out, (uint32_t)(4 + chunks.size())); putTag(out, "ILBM");
    out.insert(out.end(), chunks.begin(), chunks.end());
    return writeAll(fop, out);
  }
};
static FileFormat::Regular<IlbmFormat> ffIlbm{"ilbm"};

// ---- ZX Spectrum .scr ---------------------------------------------------------------------------------------------------------

const Rgb kSpectrum[16] = {{0, 0, 0}, {0, 0, 0xd7}, {0xd7, 0, 0}, {0xd7, 0, 0xd7}, {0, 0xd7, 0}, {0, 0xd7, 0xd7}, {0xd7, 0xd7, 0}, {0xd7, 0xd7, 0xd7},
                           {0, 0, 0}, {0, 0, 0xff}, {0xff, 0, 0}, {0xff, 0, 0xff}, {0, 0xff, 0}, {0, 0xff, 0xff}, {0xff, 0xff, 0}, {0xff, 0xff, 0xff}};

size_t spectrumBitmapOffset(int x, int y) { return ((y & 0xc0) << 5) | ((y & 7) << 8) | (((y >> 3) & 7) << 5) | (x >> 3); }

class ScrFormat : public FileFormat {
  const char* onGetName() const override { return "zxscr"; }
  const char* onGetExtensions() const override { return "scr"; }
  int onGetFlags() const override {
    return FILE_SUPPORT_LOAD | FILE_SUPPORT_SAVE | FILE_SUPPORT_RGB | FILE_SUPPORT_GRAY | FILE_SUPPORT_INDEXED | FILE_SUPPORT_SEQUENCES;
  }
  bool onLoad(FileOp* fop) override {
    Bytes f;
    readAll(fop, f);
    if (f.size() < 6912) { fop->setError("A ZX Spectrum screen file is 6912 bytes (this one has %d).\n", (int)f.size()); return false; }
    Image* image = newIndexed(fop, 256, 192, kSpectrum, 16);
    if (!image) return false;
    for (int y = 0; y < 192; ++y)
      for (int x = 0; x < 256; ++x) {
        const int attr = f[6144 + (y >> 3) * 32 + (x >> 3)];
        const int bright = (attr >> 6) & 1 ? 8 : 0;
        const bool on = (f[spectrumBitmapOffset(x, y)] >> (7 - (x & 7))) & 1;
        put_pixel(image, x, y, (on ? (attr & 7) : ((attr >> 3) & 7)) + bright);
      }
    return true;
  }
  bool onSave(FileOp* fop) override {
    Source src{fop->sequenceImage(), fop, kSpectrum, 16, true};
    if (src.w() != 256 || src.h() != 192) {
      fop->setError("A ZX Spectrum screen is 256x192 pixels (this image is %dx%d).\n", src.w(), src.h());
      return false;
    }
    Bytes out(6912, 0);
    for (int cy = 0; cy < 24; ++cy)
      for (int cx = 0; cx < 32; ++cx) {
        int count[16] = {0};
        int pix[64];
        for (int y = 0; y < 8; ++y) for (int x = 0; x < 8; ++x) { pix[y * 8 + x] = src.at(cx * 8 + x, cy * 8 + y); ++count[pix[y * 8 + x]]; }
        // Two colours per cell, both normal or both bright: the most frequent colour decides the brightness.
        count[0] += count[8];   // black is black, bright or not: it takes the brightness of the other colour
        count[8] = 0;
        int first = 0;
        for (int i = 1; i < 16; ++i) if (count[i] > count[first]) first = i;
        int second = -1;
        for (int i = 0; i < 16; ++i) if (i != first && (second < 0 || count[i] > count[second])) second = i;
        if (count[second] == 0) second = first;
        const int brightSource = (first == 0 && second != first) ? second : first;
        const int bright = brightSource >= 8 ? 8 : 0;
        const int c1 = first & 7, c2 = second & 7;
        const int ink = c1 == c2 ? c1 : c2, paper = c1;
        out[6144 + cy * 32 + cx] = (bright ? 0x40 : 0) | (paper << 3) | ink;
        for (int y = 0; y < 8; ++y) {
          uint8_t bits = 0;
          for (int x = 0; x < 8; ++x) {
            const int idx = pix[y * 8 + x];
            // ink if it is nearer the second colour than the first
            const Rgb& p = kSpectrum[paper + bright];
            const Rgb& i2 = kSpectrum[ink + bright];
            const Rgb& v = kSpectrum[idx];
            const int dp = (v.r - p.r) * (v.r - p.r) + (v.g - p.g) * (v.g - p.g) + (v.b - p.b) * (v.b - p.b);
            const int di = (v.r - i2.r) * (v.r - i2.r) + (v.g - i2.g) * (v.g - i2.g) + (v.b - i2.b) * (v.b - i2.b);
            if (c1 != c2 && di < dp) bits |= 0x80 >> x;
          }
          out[spectrumBitmapOffset(cx * 8, cy * 8 + y)] = bits;
        }
      }
    return writeAll(fop, out);
  }
};
static FileFormat::Regular<ScrFormat> ffScr{"zxscr"};

// ---- Commodore 64 Koala Painter ---------------------------------------------------------------------------------------------

const Rgb kC64[16] = {{0x00, 0x00, 0x00}, {0xff, 0xff, 0xff}, {0x68, 0x37, 0x2b}, {0x70, 0xa4, 0xb2}, {0x6f, 0x3d, 0x86}, {0x58, 0x8d, 0x43}, {0x35, 0x28, 0x79}, {0xb8, 0xc7, 0x6f},
                      {0x6f, 0x4f, 0x25}, {0x43, 0x39, 0x00}, {0x9a, 0x67, 0x59}, {0x44, 0x44, 0x44}, {0x6c, 0x6c, 0x6c}, {0x9a, 0xd2, 0x84}, {0x6c, 0x5e, 0xb5}, {0x95, 0x95, 0x95}};

class KoalaFormat : public FileFormat {
  const char* onGetName() const override { return "koala"; }
  const char* onGetExtensions() const override { return "koa,kla"; }
  int onGetFlags() const override {
    return FILE_SUPPORT_LOAD | FILE_SUPPORT_SAVE | FILE_SUPPORT_RGB | FILE_SUPPORT_GRAY | FILE_SUPPORT_INDEXED | FILE_SUPPORT_SEQUENCES;
  }
  bool onLoad(FileOp* fop) override {
    Bytes f;
    readAll(fop, f);
    if (f.size() < 10003) { fop->setError("A Koala Painter file is 10003 bytes (this one has %d).\n", (int)f.size()); return false; }
    const uint8_t* bitmap = &f[2];
    const uint8_t* screen = &f[8002];
    const uint8_t* color = &f[9002];
    const int bg = f[10002] & 15;
    Image* image = newIndexed(fop, 160, 200, kC64, 16);
    if (!image) return false;
    for (int cy = 0; cy < 25; ++cy)
      for (int cx = 0; cx < 40; ++cx) {
        const int cell = cy * 40 + cx;
        const int colors[4] = {bg, screen[cell] >> 4, screen[cell] & 15, color[cell] & 15};
        for (int r = 0; r < 8; ++r) {
          const uint8_t b = bitmap[cell * 8 + r];
          for (int p = 0; p < 4; ++p) put_pixel(image, cx * 4 + p, cy * 8 + r, colors[(b >> (6 - 2 * p)) & 3]);
        }
      }
    return true;
  }
  bool onSave(FileOp* fop) override {
    Source src{fop->sequenceImage(), fop, kC64, 16, true};
    if (src.w() != 160 || src.h() != 200) {
      fop->setError("A Koala Painter picture is 160x200 pixels (this image is %dx%d).\n", src.w(), src.h());
      return false;
    }
    int total[16] = {0};
    std::vector<int> pix(160 * 200);
    for (int y = 0; y < 200; ++y) for (int x = 0; x < 160; ++x) { pix[y * 160 + x] = src.at(x, y); ++total[pix[y * 160 + x]]; }
    int bg = 0;
    for (int i = 1; i < 16; ++i) if (total[i] > total[bg]) bg = i;
    Bytes out(10003, 0);
    out[0] = 0x00; out[1] = 0x60;   // load address $6000
    out[10002] = bg;
    for (int cy = 0; cy < 25; ++cy)
      for (int cx = 0; cx < 40; ++cx) {
        int count[16] = {0};
        for (int r = 0; r < 8; ++r) for (int p = 0; p < 4; ++p) ++count[pix[(cy * 8 + r) * 160 + cx * 4 + p]];
        int chosen[3] = {bg, bg, bg}, n = 0;
        for (int k = 0; k < 3; ++k) {
          int best = -1;
          for (int i = 0; i < 16; ++i) if (i != bg && count[i] > 0 && (best < 0 || count[i] > count[best])) {
            bool used = false;
            for (int j = 0; j < n; ++j) used |= chosen[j] == i;
            if (!used) best = i;
          }
          if (best >= 0) chosen[n++] = best;
        }
        const int cell = cy * 40 + cx;
        out[2 + 8000 + cell] = (chosen[0] << 4) | chosen[1];
        out[2 + 9000 + cell] = chosen[2];
        const int cols[4] = {bg, chosen[0], chosen[1], chosen[2]};
        for (int r = 0; r < 8; ++r) {
          uint8_t b = 0;
          for (int p = 0; p < 4; ++p) {
            const int v = pix[(cy * 8 + r) * 160 + cx * 4 + p];
            int best = 0;
            for (int k = 0; k < 4; ++k) {
              const Rgb& a = kC64[cols[k]]; const Rgb& c = kC64[v]; const Rgb& bb = kC64[cols[best]];
              const int da = (a.r - c.r) * (a.r - c.r) + (a.g - c.g) * (a.g - c.g) + (a.b - c.b) * (a.b - c.b);
              const int db = (bb.r - c.r) * (bb.r - c.r) + (bb.g - c.g) * (bb.g - c.g) + (bb.b - c.b) * (bb.b - c.b);
              if (cols[k] == v) { best = k; break; }
              if (da < db) best = k;
            }
            b |= best << (6 - 2 * p);
          }
          out[2 + cell * 8 + r] = b;
        }
      }
    return writeAll(fop, out);
  }
};
static FileFormat::Regular<KoalaFormat> ffKoala{"koala"};

}  // namespace
}  // namespace app
