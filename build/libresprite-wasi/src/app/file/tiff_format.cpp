// LibreSprite | Copyright (C) 2021-2026  LibreSprite contributors
//
// This program is free software; you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 2 as
// published by the Free Software Foundation.
//
// TIFF 6.0 (.tif, .tiff), written from the specification (Adobe, 1992) and its Technical Notes (Deflate, Predictor).
// Read: the first image of the file; both byte orders; chunky or planar; strips (tiles are not supported); compression none,
// PackBits, LZW, Deflate (8 and 32946), Predictor 2 (8 and 16 bits); bilevel, 2/4/8/16-bit gray, palette, RGB(A), CMYK; extra
// samples as alpha. Float, 32-bit and YCbCr/Lab samples are refused with a message.
// Write: 8-bit gray, palette, or RGB with or without alpha; Deflate with the horizontal predictor; one image.

#ifdef HAVE_CONFIG_H
#include "config.h"
#endif

#include "app/document.h"
#include "app/file/file.h"
#include "app/file/file_format.h"
#include "base/file_handle.h"
#include "doc/doc.h"
#include "doc/pixel_format.h"

#include <zlib.h>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <vector>

namespace app {

using namespace base;

namespace {

using Bytes = std::vector<uint8_t>;

struct Reader {
  const Bytes& f;
  bool le;
  uint16_t u16(size_t o) const { return o + 2 <= f.size() ? (le ? f[o] | (f[o + 1] << 8) : (f[o] << 8) | f[o + 1]) : 0; }
  uint32_t u32(size_t o) const {
    if (o + 4 > f.size()) return 0;
    return le ? (uint32_t)f[o] | (f[o + 1] << 8) | (f[o + 2] << 16) | ((uint32_t)f[o + 3] << 24)
              : ((uint32_t)f[o] << 24) | (f[o + 1] << 16) | (f[o + 2] << 8) | f[o + 3];
  }
};

struct Entry { uint16_t type; uint32_t count; size_t valueAt; };

size_t typeSize(uint16_t t) { switch (t) { case 1: case 2: case 6: case 7: return 1; case 3: case 8: return 2; case 4: case 9: case 11: return 4; case 5: case 10: case 12: return 8; default: return 1; } }

// all the values of a tag as unsigned numbers
std::vector<uint32_t> values(const Reader& r, const Entry& e) {
  std::vector<uint32_t> v;
  const size_t sz = typeSize(e.type);
  if (e.count > 1000000) return v;
  for (uint32_t i = 0; i < e.count; ++i) {
    const size_t o = e.valueAt + i * sz;
    v.push_back(sz == 1 ? (o < r.f.size() ? r.f[o] : 0) : sz == 2 ? r.u16(o) : r.u32(o));
  }
  return v;
}

// PackBits
bool unpackBits(const uint8_t* in, size_t n, Bytes& out, size_t want) {
  size_t i = 0;
  while (i < n && out.size() < want) {
    const int8_t c = (int8_t)in[i++];
    if (c >= 0) { for (int k = 0; k <= c && i < n; ++k) out.push_back(in[i++]); }
    else if (c != -128) { if (i >= n) break; const uint8_t v = in[i++]; for (int k = 0; k < 1 - c; ++k) out.push_back(v); }
  }
  return true;
}

// TIFF LZW: codes are most significant bit first, 9 to 12 bits, ClearCode 256, EOI 257, and the width grows one code early.
bool unLzw(const uint8_t* in, size_t n, Bytes& out, size_t want) {
  struct Ent { int prefix; uint8_t ch; uint8_t first; };
  std::vector<Ent> table(4096);
  for (int i = 0; i < 256; ++i) table[i] = {-1, (uint8_t)i, (uint8_t)i};
  int next = 258, width = 9, prev = -1;
  size_t bitpos = 0;
  Bytes tmp;
  auto emit = [&](int code) {
    tmp.clear();
    for (int c = code; c >= 0; c = table[c].prefix) tmp.push_back(table[c].ch);
    for (size_t i = tmp.size(); i-- > 0;) out.push_back(tmp[i]);
  };
  while (out.size() < want) {
    if (bitpos + width > n * 8) break;
    int code = 0;
    for (int b = 0; b < width; ++b, ++bitpos) code = (code << 1) | ((in[bitpos >> 3] >> (7 - (bitpos & 7))) & 1);
    if (code == 257) break;
    if (code == 256) { next = 258; width = 9; prev = -1; continue; }
    if (prev < 0) { if (code > 255) return false; emit(code); prev = code; continue; }
    if (code < next) {
      emit(code);
      if (next < 4096) { table[next] = {prev, table[code].first, table[prev].first}; ++next; }
    } else if (code == next && next < 4096) {
      table[next] = {prev, table[prev].first, table[prev].first}; ++next;
      emit(code);
    } else return false;
    prev = code;
    if (next + 1 >= (1 << width) && width < 12) ++width;   // "early change"
  }
  return true;
}

}  // namespace

class TiffFormat : public FileFormat {
  const char* onGetName() const override { return "tiff"; }
  const char* onGetExtensions() const override { return "tif,tiff"; }
  int onGetFlags() const override {
    return FILE_SUPPORT_LOAD | FILE_SUPPORT_SAVE | FILE_SUPPORT_RGB | FILE_SUPPORT_RGBA | FILE_SUPPORT_GRAY | FILE_SUPPORT_GRAYA |
           FILE_SUPPORT_INDEXED | FILE_SUPPORT_SEQUENCES;
  }

  bool onLoad(FileOp* fop) override {
    Bytes f;
    {
      FileHandle handle(open_file_with_exception(fop->filename(), "rb"));
      uint8_t buf[65536];
      size_t n;
      while ((n = fread(buf, 1, sizeof(buf), handle.get())) > 0) f.insert(f.end(), buf, buf + n);
    }
    if (f.size() < 8 || !((f[0] == 'I' && f[1] == 'I') || (f[0] == 'M' && f[1] == 'M'))) { fop->setError("This is not a TIFF file.\n"); return false; }
    Reader r{f, f[0] == 'I'};
    if (r.u16(2) != 42) { fop->setError("This is not a classic TIFF file (BigTIFF is not supported).\n"); return false; }
    size_t ifd = r.u32(4);
    if (ifd + 2 > f.size()) { fop->setError("The TIFF file is truncated.\n"); return false; }
    const unsigned n = r.u16(ifd);
    std::map<uint16_t, Entry> tags;
    for (unsigned i = 0; i < n && ifd + 2 + (i + 1) * 12 <= f.size(); ++i) {
      const size_t o = ifd + 2 + i * 12;
      Entry e{r.u16(o + 2), r.u32(o + 4), 0};
      e.valueAt = e.count * typeSize(e.type) <= 4 ? o + 8 : r.u32(o + 8);
      tags[r.u16(o)] = e;
    }
    auto one = [&](uint16_t tag, uint32_t def) { auto it = tags.find(tag); if (it == tags.end()) return def; auto v = values(r, it->second); return v.empty() ? def : v[0]; };
    auto all = [&](uint16_t tag) { auto it = tags.find(tag); return it == tags.end() ? std::vector<uint32_t>() : values(r, it->second); };
    const uint32_t w = one(256, 0), h = one(257, 0);
    const int comp = one(259, 1), photo = one(262, 1), spp = one(277, 1), planar = one(284, 1), predictor = one(317, 1), fill = one(266, 1);
    const int sampleFormat = one(339, 1);
    std::vector<uint32_t> bps = all(258);
    const int bits = bps.empty() ? 1 : bps[0];
    if (!w || !h || w > 65536 || h > 65536) { fop->setError("The TIFF size is not valid.\n"); return false; }
    if (tags.count(322) || tags.count(324)) { fop->setError("Tiled TIFF files are not supported.\n"); return false; }
    if (sampleFormat != 1 && sampleFormat != 4 && !(sampleFormat == 2 && bits == 8)) { fop->setError("Floating point TIFF samples are not supported.\n"); return false; }
    if (bits != 1 && bits != 2 && bits != 4 && bits != 8 && bits != 16) { fop->setError("TIFF with %d bits per sample is not supported.\n", bits); return false; }
    if (comp != 1 && comp != 5 && comp != 8 && comp != 32946 && comp != 32773) { fop->setError("TIFF compression %d is not supported (supported: none, PackBits, LZW, Deflate).\n", comp); return false; }
    if (photo != 0 && photo != 1 && photo != 2 && photo != 3 && photo != 5) { fop->setError("TIFF colour model %d is not supported.\n", photo); return false; }
    if (spp < 1 || spp > 16) { fop->setError("TIFF with %d samples per pixel is not supported.\n", spp); return false; }
    const std::vector<uint32_t> offsets = all(273), counts = all(279);
    if (offsets.empty()) { fop->setError("The TIFF has no image data.\n"); return false; }
    const uint32_t rps = std::min<uint32_t>(one(278, h), h);
    const int planes = planar == 2 ? spp : 1;
    const int chunkSamples = planar == 2 ? 1 : spp;
    const size_t rowBytes = ((size_t)w * chunkSamples * bits + 7) / 8;
    const uint32_t stripsPerPlane = (h + rps - 1) / rps;
    // The decoded data of every plane, rows after rows.
    std::vector<Bytes> planeData(planes);
    for (int p = 0; p < planes; ++p) {
      for (uint32_t s = 0; s < stripsPerPlane; ++s) {
        const size_t idx = (size_t)p * stripsPerPlane + s;
        if (idx >= offsets.size()) { fop->setError("The TIFF is missing image strips.\n"); return false; }
        const size_t off = offsets[idx], len = idx < counts.size() ? counts[idx] : f.size() - off;
        if (off >= f.size()) { fop->setError("A TIFF strip is outside the file.\n"); return false; }
        const size_t avail = std::min(len, f.size() - off);
        const uint32_t rows = std::min(rps, h - s * rps);
        const size_t want = rowBytes * rows;
        Bytes strip;
        if (comp == 1) strip.assign(f.begin() + off, f.begin() + off + std::min(avail, want));
        else if (comp == 32773) unpackBits(&f[off], avail, strip, want);
        else if (comp == 5) { if (!unLzw(&f[off], avail, strip, want)) { fop->setError("The TIFF's LZW data is damaged.\n"); return false; } }
        else {
          strip.resize(want);
          uLongf outLen = (uLongf)want;
          const int rc = uncompress(strip.data(), &outLen, &f[off], (uLong)avail);
          if (rc != Z_OK && rc != Z_BUF_ERROR) { fop->setError("The TIFF's Deflate data is damaged.\n"); return false; }
          strip.resize(outLen);
        }
        strip.resize(want, 0);
        if (predictor == 2 && (bits == 8 || bits == 16)) {   // horizontal differencing, per row and per sample
          const int sb = bits / 8;
          for (uint32_t row = 0; row < rows; ++row) {
            uint8_t* line = &strip[row * rowBytes];
            for (size_t x = chunkSamples; x < (size_t)w * chunkSamples; ++x) {
              if (sb == 1) line[x] = (uint8_t)(line[x] + line[x - chunkSamples]);
              else {
                const bool le2 = r.le;
                auto get = [&](size_t i) { return le2 ? line[i * 2] | (line[i * 2 + 1] << 8) : (line[i * 2] << 8) | line[i * 2 + 1]; };
                const int v = (get(x) + get(x - chunkSamples)) & 0xffff;
                if (le2) { line[x * 2] = v & 255; line[x * 2 + 1] = v >> 8; } else { line[x * 2] = v >> 8; line[x * 2 + 1] = v & 255; }
              }
            }
          }
        }
        planeData[p].insert(planeData[p].end(), strip.begin(), strip.end());
      }
    }
    // sample (x, y, channel) scaled to 0..max
    const int maxv = (1 << bits) - 1;
    auto sample = [&](uint32_t x, uint32_t y, int ch) -> int {
      const Bytes& d = planeData[planar == 2 ? ch : 0];
      const int chn = planar == 2 ? 0 : ch, per = planar == 2 ? 1 : spp;
      const size_t row = (size_t)y * rowBytes;
      if (bits == 8) return d[row + (size_t)x * per + chn];
      if (bits == 16) { const size_t o = row + ((size_t)x * per + chn) * 2; return r.le ? d[o] | (d[o + 1] << 8) : (d[o] << 8) | d[o + 1]; }
      const size_t bit = ((size_t)x * per + chn) * bits;
      return (d[row + bit / 8] >> (8 - bits - (bit % 8))) & maxv;
    };
    auto to8 = [&](int v) { return bits == 8 ? v : bits == 16 ? v >> 8 : v * 255 / maxv; };
    const auto extra = all(338);
    int colorSamples = photo == 2 ? 3 : photo == 5 ? 4 : 1;
    const bool hasAlpha = spp > colorSamples && (extra.empty() || extra[0] == 1 || extra[0] == 2);
    if (photo == 3) {   // palette
      if (bits > 8) { fop->setError("A palette TIFF with %d bits is not valid.\n", bits); return false; }
      const auto cmap = all(320);
      const size_t n = (size_t)1 << bits;
      if (cmap.size() < n * 3) { fop->setError("The TIFF's palette is missing.\n"); return false; }
      Image* image = fop->sequenceImage(IMAGE_INDEXED, w, h);
      if (!image) return false;
      fop->sequenceSetNColors((int)n);
      for (size_t i = 0; i < n; ++i) fop->sequenceSetColor((int)i, cmap[i] >> 8, cmap[n + i] >> 8, cmap[2 * n + i] >> 8);
      for (uint32_t y = 0; y < h; ++y) for (uint32_t x = 0; x < w; ++x) put_pixel(image, x, y, sample(x, y, 0));
      return true;
    }
    const bool gray = photo == 0 || photo == 1;
    Image* image = fop->sequenceImage(gray ? IMAGE_GRAYSCALE : IMAGE_RGB, w, h);
    if (!image) return false;
    for (uint32_t y = 0; y < h; ++y) for (uint32_t x = 0; x < w; ++x) {
      int a = hasAlpha ? to8(sample(x, y, colorSamples)) : 255;
      if (gray) {
        int v = to8(sample(x, y, 0));
        if (photo == 0) v = 255 - v;   // WhiteIsZero
        put_pixel(image, x, y, doc::graya(v, a));
      } else if (photo == 5) {   // CMYK, no profile: simple conversion
        const int c = to8(sample(x, y, 0)), m = to8(sample(x, y, 1)), ye = to8(sample(x, y, 2)), k = to8(sample(x, y, 3));
        put_pixel(image, x, y, doc::rgba((255 - c) * (255 - k) / 255, (255 - m) * (255 - k) / 255, (255 - ye) * (255 - k) / 255, 255));
        a = 255;
      } else {
        put_pixel(image, x, y, doc::rgba(to8(sample(x, y, 0)), to8(sample(x, y, 1)), to8(sample(x, y, 2)), a));
      }
    }
    (void)fill;
    if (hasAlpha) fop->sequenceSetHasAlpha(true);
    return true;
  }

  bool onSave(FileOp* fop) override {
    const Image* image = fop->sequenceImage();
    const int w = image->width(), h = image->height();
    const bool indexed = image->pixelFormat() == IMAGE_INDEXED;
    const bool gray = image->pixelFormat() == IMAGE_GRAYSCALE;
    bool alpha = false;
    if (!indexed) for (int y = 0; y < h && !alpha; ++y) for (int x = 0; x < w; ++x) {
      const doc::color_t c = get_pixel(image, x, y);
      if ((gray ? doc::graya_geta(c) : doc::rgba_geta(c)) != 255) { alpha = true; break; }
    }
    const int spp = indexed ? 1 : gray ? (alpha ? 2 : 1) : (alpha ? 4 : 3);
    const size_t rowBytes = (size_t)w * spp;
    Bytes raw(rowBytes * h);
    for (int y = 0; y < h; ++y) for (int x = 0; x < w; ++x) {
      const doc::color_t c = get_pixel(image, x, y);
      uint8_t* p = &raw[y * rowBytes + (size_t)x * spp];
      if (indexed) p[0] = (uint8_t)c;
      else if (gray) { p[0] = doc::graya_getv(c); if (alpha) p[1] = doc::graya_geta(c); }
      else { p[0] = doc::rgba_getr(c); p[1] = doc::rgba_getg(c); p[2] = doc::rgba_getb(c); if (alpha) p[3] = doc::rgba_geta(c); }
    }
    // Predictor 2 (not for palette indices), then Deflate, in strips of about 64 KB.
    const uint32_t rps = std::max<uint32_t>(1, std::min<uint32_t>(h, (uint32_t)(65536 / std::max<size_t>(rowBytes, 1))));
    const uint32_t nstrips = (h + rps - 1) / rps;
    std::vector<Bytes> strips;
    for (uint32_t s = 0; s < nstrips; ++s) {
      const uint32_t rows = std::min<uint32_t>(rps, h - s * rps);
      Bytes data(raw.begin() + (size_t)s * rps * rowBytes, raw.begin() + (size_t)(s * rps + rows) * rowBytes);
      if (!indexed) for (uint32_t row = 0; row < rows; ++row) {
        uint8_t* line = &data[row * rowBytes];
        for (size_t x = rowBytes; x-- > (size_t)spp;) line[x] = (uint8_t)(line[x] - line[x - spp]);
      }
      uLongf n = compressBound((uLong)data.size());
      Bytes z(n);
      if (compress2(z.data(), &n, data.data(), (uLong)data.size(), 9) != Z_OK) { fop->setError("Cannot compress the TIFF data.\n"); return false; }
      z.resize(n);
      strips.push_back(std::move(z));
    }
    Bytes out = {'I', 'I', 42, 0, 0, 0, 0, 0};
    auto put16 = [&](Bytes& b, unsigned v) { b.push_back(v & 255); b.push_back((v >> 8) & 255); };
    auto put32 = [&](Bytes& b, uint32_t v) { for (int i = 0; i < 4; ++i) b.push_back((v >> (8 * i)) & 255); };
    std::vector<uint32_t> offsets, counts;
    for (const Bytes& s : strips) { offsets.push_back((uint32_t)out.size()); counts.push_back((uint32_t)s.size()); out.insert(out.end(), s.begin(), s.end()); if (out.size() & 1) out.push_back(0); }
    // out-of-line values
    auto place = [&](const Bytes& v) { const uint32_t o = (uint32_t)out.size(); out.insert(out.end(), v.begin(), v.end()); if (out.size() & 1) out.push_back(0); return o; };
    Bytes bpsB; for (int i = 0; i < spp; ++i) put16(bpsB, 8);
    const uint32_t bpsAt = spp > 2 ? place(bpsB) : 0;
    Bytes offB, cntB; for (uint32_t v : offsets) put32(offB, v); for (uint32_t v : counts) put32(cntB, v);
    const uint32_t offAt = offsets.size() > 1 ? place(offB) : 0, cntAt = counts.size() > 1 ? place(cntB) : 0;
    Bytes cmap;
    uint32_t cmapAt = 0;
    if (indexed) {
      for (int ch = 0; ch < 3; ++ch) for (int i = 0; i < 256; ++i) { int rgb[3] = {0, 0, 0}; if (i < fop->sequenceGetNColors()) fop->sequenceGetColor(i, &rgb[0], &rgb[1], &rgb[2]); put16(cmap, rgb[ch] * 257); }
      cmapAt = place(cmap);
    }
    struct Tag { uint16_t tag, type; uint32_t count, value; };
    std::vector<Tag> tg;
    tg.push_back({256, 4, 1, (uint32_t)w}); tg.push_back({257, 4, 1, (uint32_t)h});
    tg.push_back({258, 3, (uint32_t)spp, spp > 2 ? bpsAt : 8});
    tg.push_back({259, 3, 1, 8});
    tg.push_back({262, 3, 1, indexed ? 3u : gray ? 1u : 2u});
    tg.push_back({273, 4, (uint32_t)offsets.size(), offsets.size() > 1 ? offAt : offsets[0]});
    tg.push_back({277, 3, 1, (uint32_t)spp});
    tg.push_back({278, 4, 1, rps});
    tg.push_back({279, 4, (uint32_t)counts.size(), counts.size() > 1 ? cntAt : counts[0]});
    tg.push_back({284, 3, 1, 1});
    if (!indexed) tg.push_back({317, 3, 1, 2});
    if (indexed) tg.push_back({320, 3, 768, cmapAt});
    if (alpha) tg.push_back({338, 3, 1, 2});   // unassociated alpha
    std::sort(tg.begin(), tg.end(), [](const Tag& a, const Tag& b) { return a.tag < b.tag; });
    const uint32_t ifd = (uint32_t)out.size();
    put16(out, (unsigned)tg.size());
    for (const Tag& t : tg) {
      put16(out, t.tag); put16(out, t.type); put32(out, t.count);
      const bool inline16 = t.type == 3 && t.count == 1;   // a short value sits in the first two bytes of the field
      if (inline16) { put16(out, t.value); put16(out, 0); } else put32(out, t.value);
    }
    put32(out, 0);
    for (int i = 0; i < 4; ++i) out[4 + i] = (ifd >> (8 * i)) & 255;
    FileHandle handle(open_file_with_exception(fop->filename(), "wb"));
    if (fwrite(out.data(), 1, out.size(), handle.get()) != out.size()) { fop->setError("Cannot write the file.\n"); return false; }
    return true;
  }
};
static FileFormat::Regular<TiffFormat> ffTiff{"tiff"};

}  // namespace app
