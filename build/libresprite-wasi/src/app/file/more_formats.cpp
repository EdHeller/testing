// LibreSprite | Copyright (C) 2021-2026  LibreSprite contributors
//
// This program is free software; you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 2 as
// published by the Free Software Foundation.
//
// More picture formats, each written from the format's specification:
//   TIFF (.tif .tiff)         read: uncompressed, PackBits, LZW, Deflate (with the horizontal predictor), strips, 1/2/4/8/16 bits,
//                             gray, palette, RGB(A), CMYK, planar or chunky, both byte orders (first page).
//                             write: 8-bit gray, palette or RGB(A), Deflate compressed with the predictor.
//   Netpbm (.pbm .pgm .ppm .pnm .pam)   P1-P7, 8 and 16 bits; the file's extension decides what is written
//   farbfeld (.ff)            16-bit RGBA
//   X bitmap (.xbm) and X pixmap (.xpm)
//   Photoshop (.psd)          the flattened picture: 8/16-bit gray, indexed, RGB(A), CMYK, raw or RLE; written as RGB(A)
//   Raw pixels (.raw .rgb .rgba .gray)   no header: .raw and .rgb are 8-bit RGB, .rgba 8-bit RGBA, .gray 8-bit gray. The size comes
//                             from a "_WIDTHxHEIGHT" in the file's name (photo_640x480.rgb); a file with that many pixels as a square
//                             image needs no size in its name.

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
#include <cctype>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <vector>

namespace app {

using namespace base;

namespace {

using Bytes = std::vector<uint8_t>;

bool readAll(FileOp* fop, Bytes& out) {
  FileHandle handle(open_file_with_exception(fop->filename(), "rb"));
  uint8_t buf[65536];
  size_t n;
  while ((n = fread(buf, 1, sizeof(buf), handle.get())) > 0) out.insert(out.end(), buf, buf + n);
  return true;
}
bool writeAll(FileOp* fop, const Bytes& data) {
  FileHandle handle(open_file_with_exception(fop->filename(), "wb"));
  if (fwrite(data.data(), 1, data.size(), handle.get()) != data.size()) { fop->setError("Cannot write the file.\n"); return false; }
  return true;
}
std::string extensionOf(const std::string& path) {
  const size_t dot = path.rfind('.');
  std::string e = dot == std::string::npos ? "" : path.substr(dot + 1);
  for (char& c : e) c = (char)std::tolower((unsigned char)c);
  return e;
}
std::string baseName(const std::string& path) {
  const size_t slash = path.find_last_of("/\\");
  std::string b = slash == std::string::npos ? path : path.substr(slash + 1);
  const size_t dot = b.rfind('.');
  return dot == std::string::npos ? b : b.substr(0, dot);
}

// One pixel of the image being saved, as 8-bit RGBA.
struct Pixel { int r, g, b, a; };
struct Src {
  const Image* image;
  FileOp* fop;
  int w() const { return image->width(); }
  int h() const { return image->height(); }
  Pixel at(int x, int y) const {
    const doc::color_t c = get_pixel(image, x, y);
    Pixel p{0, 0, 0, 255};
    switch (image->pixelFormat()) {
      case IMAGE_INDEXED: fop->sequenceGetColor((int)c, &p.r, &p.g, &p.b); fop->sequenceGetAlpha((int)c, &p.a); break;
      case IMAGE_GRAYSCALE: p.r = p.g = p.b = doc::graya_getv(c); p.a = doc::graya_geta(c); break;
      default: p.r = doc::rgba_getr(c); p.g = doc::rgba_getg(c); p.b = doc::rgba_getb(c); p.a = doc::rgba_geta(c); break;
    }
    return p;
  }
  bool hasAlpha() const {
    for (int y = 0; y < h(); ++y) for (int x = 0; x < w(); ++x) if (at(x, y).a != 255) return true;
    return false;
  }
  bool isGray() const {
    if (image->pixelFormat() == IMAGE_GRAYSCALE) return true;
    for (int y = 0; y < h(); ++y) for (int x = 0; x < w(); ++x) { const Pixel p = at(x, y); if (p.r != p.g || p.g != p.b) return false; }
    return true;
  }
};
int luma(const Pixel& p) { return (p.r * 299 + p.g * 587 + p.b * 114 + 500) / 1000; }

// Makes the image to fill; |alpha| says whether it has transparency. Gray is stored as a grayscale image only when |gray|.
struct Out {
  FileOp* fop;
  Image* image = nullptr;
  bool gray = false;
  bool create(int w, int h, bool grayscale) {
    gray = grayscale;
    image = fop->sequenceImage(grayscale ? IMAGE_GRAYSCALE : IMAGE_RGB, w, h);
    return image != nullptr;
  }
  void put(int x, int y, int r, int g, int b, int a) {
    if (gray) put_pixel(image, x, y, doc::graya(luma({r, g, b, a}), a));
    else put_pixel(image, x, y, doc::rgba(r, g, b, a));
  }
};

}  // namespace

// ---- Netpbm -------------------------------------------------------------------------------------------------------------------

class PnmFormat : public FileFormat {
  const char* onGetName() const override { return "pnm"; }
  const char* onGetExtensions() const override { return "ppm,pgm,pbm,pnm,pam"; }
  int onGetFlags() const override {
    return FILE_SUPPORT_LOAD | FILE_SUPPORT_SAVE | FILE_SUPPORT_RGB | FILE_SUPPORT_RGBA | FILE_SUPPORT_GRAY | FILE_SUPPORT_GRAYA |
           FILE_SUPPORT_INDEXED | FILE_SUPPORT_SEQUENCES;
  }
  bool onLoad(FileOp* fop) override {
    Bytes f;
    readAll(fop, f);
    size_t pos = 0;
    auto skipSpace = [&] {
      while (pos < f.size()) {
        if (f[pos] == '#') { while (pos < f.size() && f[pos] != '\n') ++pos; }
        else if (std::isspace(f[pos])) ++pos;
        else break;
      }
    };
    auto number = [&]() -> long { skipSpace(); long v = 0; bool any = false; while (pos < f.size() && std::isdigit(f[pos])) { v = v * 10 + (f[pos++] - '0'); any = true; } return any ? v : -1; };
    if (f.size() < 3 || f[0] != 'P' || f[1] < '1' || f[1] > '7') { fop->setError("This is not a Netpbm file.\n"); return false; }
    const int kind = f[1] - '0';
    pos = 2;
    long w = 0, h = 0, maxv = 1, depth = 0;
    std::string tuple;
    if (kind == 7) {   // PAM: "KEY value" header lines up to ENDHDR
      for (;;) {
        skipSpace();
        std::string key;
        while (pos < f.size() && !std::isspace(f[pos])) key += (char)f[pos++];
        if (key == "ENDHDR" || key.empty()) { if (pos < f.size()) ++pos; break; }
        while (pos < f.size() && f[pos] == ' ') ++pos;
        std::string val;
        while (pos < f.size() && f[pos] != '\n') val += (char)f[pos++];
        if (key == "WIDTH") w = atol(val.c_str()); else if (key == "HEIGHT") h = atol(val.c_str());
        else if (key == "DEPTH") depth = atol(val.c_str()); else if (key == "MAXVAL") maxv = atol(val.c_str());
        else if (key == "TUPLTYPE") tuple = val;
      }
    } else {
      w = number(); h = number();
      if (kind != 1 && kind != 4) maxv = number();
      depth = (kind == 3 || kind == 6) ? 3 : 1;
    }
    if (w < 1 || h < 1 || maxv < 1 || maxv > 65535 || depth < 1 || depth > 4 || w > 65536 || h > 65536) { fop->setError("The Netpbm header is not valid.\n"); return false; }
    const bool ascii = kind >= 1 && kind <= 3;
    const bool bilevel = kind == 1 || kind == 4 || (kind == 7 && maxv == 1 && tuple == "BLACKANDWHITE");
    if (!ascii) { if (kind != 7) ++pos; /* one whitespace byte after the header */ }
    const bool wide = maxv > 255;
    // read a sample
    auto sample = [&](size_t& bitIndex) -> long {
      if (ascii) { long v = number(); return v < 0 ? 0 : v; }
      if (wide) { if (pos + 2 > f.size()) return 0; const long v = (f[pos] << 8) | f[pos + 1]; pos += 2; return v; }
      return pos < f.size() ? f[pos++] : 0;
    };
    const int channels = (int)depth;
    const bool gray = channels <= 2;
    const bool alpha = channels == 2 || channels == 4;
    if (bilevel) {
      Image* image = fop->sequenceImage(IMAGE_INDEXED, (int)w, (int)h);
      if (!image) return false;
      fop->sequenceSetNColors(2); fop->sequenceSetColor(0, 255, 255, 255); fop->sequenceSetColor(1, 0, 0, 0);
      const size_t rowBytes = (w + 7) / 8;
      for (long y = 0; y < h; ++y) for (long x = 0; x < w; ++x) {
        int bit;
        if (ascii) { while (pos < f.size() && f[pos] != '0' && f[pos] != '1') ++pos; bit = pos < f.size() ? f[pos++] - '0' : 0; }
        else { const size_t i = pos + y * rowBytes + x / 8; bit = i < f.size() ? (f[i] >> (7 - (x & 7))) & 1 : 0; }
        // (PBM and a BLACKANDWHITE PAM disagree on which value is black)
        put_pixel(image, (int)x, (int)y, kind == 7 ? (bit ? 0 : 1) : bit);
      }
      return true;
    }
    Out out{fop};
    if (!out.create((int)w, (int)h, gray)) return false;
    size_t dummy = 0;
    for (long y = 0; y < h; ++y) for (long x = 0; x < w; ++x) {
      long v[4] = {0, 0, 0, maxv};
      for (int c = 0; c < channels; ++c) v[c] = sample(dummy);
      auto s8 = [&](long a) { return (int)std::min<long>(255, (a * 255 + maxv / 2) / maxv); };
      int r, g, b, a = 255;
      if (gray) { r = g = b = s8(v[0]); if (alpha) a = s8(v[1]); }
      else { r = s8(v[0]); g = s8(v[1]); b = s8(v[2]); if (alpha) a = s8(v[3]); }
      out.put((int)x, (int)y, r, g, b, a);
    }
    if (alpha) fop->sequenceSetHasAlpha(true);
    return true;
  }
  bool onSave(FileOp* fop) override {
    Src src{fop->sequenceImage(), fop};
    const std::string ext = extensionOf(fop->filename());
    const int w = src.w(), h = src.h();
    Bytes out;
    auto header = [&](const std::string& s) { out.insert(out.end(), s.begin(), s.end()); };
    if (ext == "pbm") {
      header("P4\n" + std::to_string(w) + " " + std::to_string(h) + "\n");
      const int rowBytes = (w + 7) / 8;
      for (int y = 0; y < h; ++y) {
        Bytes row(rowBytes, 0);
        for (int x = 0; x < w; ++x) if (luma(src.at(x, y)) < 128) row[x / 8] |= 0x80 >> (x & 7);
        out.insert(out.end(), row.begin(), row.end());
      }
    } else if (ext == "pgm" || (ext == "pnm" && src.isGray() && !src.hasAlpha())) {
      header("P5\n" + std::to_string(w) + " " + std::to_string(h) + "\n255\n");
      for (int y = 0; y < h; ++y) for (int x = 0; x < w; ++x) out.push_back((uint8_t)luma(src.at(x, y)));
    } else if (ext == "pam") {
      const bool a = src.hasAlpha(), g = src.isGray();
      const int depth = (g ? 1 : 3) + (a ? 1 : 0);
      header("P7\nWIDTH " + std::to_string(w) + "\nHEIGHT " + std::to_string(h) + "\nDEPTH " + std::to_string(depth) + "\nMAXVAL 255\nTUPLTYPE " +
             std::string(g ? (a ? "GRAYSCALE_ALPHA" : "GRAYSCALE") : (a ? "RGB_ALPHA" : "RGB")) + "\nENDHDR\n");
      for (int y = 0; y < h; ++y) for (int x = 0; x < w; ++x) {
        const Pixel p = src.at(x, y);
        if (g) out.push_back((uint8_t)luma(p)); else { out.push_back(p.r); out.push_back(p.g); out.push_back(p.b); }
        if (a) out.push_back(p.a);
      }
    } else {
      header("P6\n" + std::to_string(w) + " " + std::to_string(h) + "\n255\n");
      for (int y = 0; y < h; ++y) for (int x = 0; x < w; ++x) { const Pixel p = src.at(x, y); out.push_back(p.r); out.push_back(p.g); out.push_back(p.b); }
    }
    return writeAll(fop, out);
  }
};
static FileFormat::Regular<PnmFormat> ffPnm{"pnm"};

// ---- farbfeld -----------------------------------------------------------------------------------------------------------------

class FarbfeldFormat : public FileFormat {
  const char* onGetName() const override { return "farbfeld"; }
  const char* onGetExtensions() const override { return "ff"; }
  int onGetFlags() const override {
    return FILE_SUPPORT_LOAD | FILE_SUPPORT_SAVE | FILE_SUPPORT_RGB | FILE_SUPPORT_RGBA | FILE_SUPPORT_GRAY | FILE_SUPPORT_GRAYA | FILE_SUPPORT_INDEXED | FILE_SUPPORT_SEQUENCES;
  }
  bool onLoad(FileOp* fop) override {
    Bytes f;
    readAll(fop, f);
    if (f.size() < 16 || std::memcmp(f.data(), "farbfeld", 8) != 0) { fop->setError("This is not a farbfeld file.\n"); return false; }
    const uint32_t w = (f[8] << 24) | (f[9] << 16) | (f[10] << 8) | f[11], h = (f[12] << 24) | (f[13] << 16) | (f[14] << 8) | f[15];
    if (!w || !h || w > 65536 || h > 65536 || f.size() < 16 + (size_t)w * h * 8) { fop->setError("The farbfeld file is truncated.\n"); return false; }
    Out out{fop};
    if (!out.create(w, h, false)) return false;
    bool alpha = false;
    for (uint32_t y = 0; y < h; ++y) for (uint32_t x = 0; x < w; ++x) {
      const uint8_t* p = &f[16 + ((size_t)y * w + x) * 8];
      const int a = p[6];   // the high byte of each 16-bit sample
      if (a != 255) alpha = true;
      out.put(x, y, p[0], p[2], p[4], a);
    }
    if (alpha) fop->sequenceSetHasAlpha(true);
    return true;
  }
  bool onSave(FileOp* fop) override {
    Src src{fop->sequenceImage(), fop};
    Bytes out;
    const char* magic = "farbfeld";
    out.insert(out.end(), magic, magic + 8);
    for (int v : {src.w(), src.h()}) for (int s = 24; s >= 0; s -= 8) out.push_back((v >> s) & 255);
    for (int y = 0; y < src.h(); ++y) for (int x = 0; x < src.w(); ++x) {
      const Pixel p = src.at(x, y);
      for (int c : {p.r, p.g, p.b, p.a}) { out.push_back((uint8_t)c); out.push_back((uint8_t)c); }   // 8 -> 16 bits: v * 257
    }
    return writeAll(fop, out);
  }
};
static FileFormat::Regular<FarbfeldFormat> ffFarbfeld{"farbfeld"};

// ---- X bitmap -----------------------------------------------------------------------------------------------------------------

class XbmFormat : public FileFormat {
  const char* onGetName() const override { return "xbm"; }
  const char* onGetExtensions() const override { return "xbm"; }
  int onGetFlags() const override {
    return FILE_SUPPORT_LOAD | FILE_SUPPORT_SAVE | FILE_SUPPORT_RGB | FILE_SUPPORT_GRAY | FILE_SUPPORT_INDEXED | FILE_SUPPORT_SEQUENCES;
  }
  bool onLoad(FileOp* fop) override {
    Bytes f;
    readAll(fop, f);
    const std::string text(f.begin(), f.end());
    auto findNumber = [&](const char* suffix) -> long {
      size_t p = 0;
      while ((p = text.find(suffix, p)) != std::string::npos) {
        const size_t line = text.rfind('\n', p);
        if (text.compare(line == std::string::npos ? 0 : line + 1, 7, "#define") == 0) return atol(text.c_str() + p + std::strlen(suffix));
        p += 1;
      }
      return -1;
    };
    const long w = findNumber("_width"), h = findNumber("_height");
    const size_t brace = text.find('{');
    if (w < 1 || h < 1 || w > 65536 || h > 65536 || brace == std::string::npos) { fop->setError("This is not an X bitmap.\n"); return false; }
    std::vector<int> bytes;
    for (size_t p = brace; p < text.size(); ++p) if (text[p] == '0' && p + 1 < text.size() && (text[p + 1] == 'x' || text[p + 1] == 'X')) { bytes.push_back((int)strtol(text.c_str() + p, nullptr, 16)); p += 2; }
    const long rowBytes = (w + 7) / 8;
    if ((long)bytes.size() < rowBytes * h) { fop->setError("The X bitmap has too little data.\n"); return false; }
    Image* image = fop->sequenceImage(IMAGE_INDEXED, (int)w, (int)h);
    if (!image) return false;
    fop->sequenceSetNColors(2); fop->sequenceSetColor(0, 255, 255, 255); fop->sequenceSetColor(1, 0, 0, 0);
    for (long y = 0; y < h; ++y) for (long x = 0; x < w; ++x) put_pixel(image, (int)x, (int)y, (bytes[y * rowBytes + x / 8] >> (x & 7)) & 1);   // least significant bit first
    return true;
  }
  bool onSave(FileOp* fop) override {
    Src src{fop->sequenceImage(), fop};
    std::string name = baseName(fop->filename());
    for (char& c : name) if (!std::isalnum((unsigned char)c)) c = '_';
    if (name.empty() || std::isdigit((unsigned char)name[0])) name = "_" + name;
    std::string s = "#define " + name + "_width " + std::to_string(src.w()) + "\n#define " + name + "_height " + std::to_string(src.h()) + "\nstatic unsigned char " + name + "_bits[] = {";
    const int rowBytes = (src.w() + 7) / 8;
    char buf[8];
    for (int y = 0; y < src.h(); ++y) for (int bx = 0; bx < rowBytes; ++bx) {
      int v = 0;
      for (int b = 0; b < 8; ++b) { const int x = bx * 8 + b; if (x < src.w() && luma(src.at(x, y)) < 128) v |= 1 << b; }
      std::snprintf(buf, sizeof(buf), "0x%02x", v);
      const int n = y * rowBytes + bx;
      s += (n % 12 == 0 ? "\n   " : " ") + std::string(buf) + (n + 1 < rowBytes * src.h() ? "," : "");
    }
    s += " };\n";
    return writeAll(fop, Bytes(s.begin(), s.end()));
  }
};
static FileFormat::Regular<XbmFormat> ffXbm{"xbm"};

// ---- X pixmap (XPM version 3) ---------------------------------------------------------------------------------------------------

class XpmFormat : public FileFormat {
  const char* onGetName() const override { return "xpm"; }
  const char* onGetExtensions() const override { return "xpm"; }
  int onGetFlags() const override {
    return FILE_SUPPORT_LOAD | FILE_SUPPORT_SAVE | FILE_SUPPORT_RGB | FILE_SUPPORT_RGBA | FILE_SUPPORT_GRAY | FILE_SUPPORT_INDEXED | FILE_SUPPORT_SEQUENCES;
  }
  static bool colorName(const std::string& n, int* r, int* g, int* b) {
    static const std::map<std::string, int> names = {{"black", 0x000000}, {"white", 0xffffff}, {"red", 0xff0000}, {"green", 0x00ff00}, {"blue", 0x0000ff},
        {"yellow", 0xffff00}, {"cyan", 0x00ffff}, {"magenta", 0xff00ff}, {"gray", 0xbebebe}, {"grey", 0xbebebe}, {"orange", 0xffa500},
        {"purple", 0xa020f0}, {"brown", 0xa52a2a}, {"pink", 0xffc0cb}};
    std::string l = n;
    for (char& c : l) c = (char)std::tolower((unsigned char)c);
    if (!l.empty() && l[0] == '#') {
      std::string hex = l.substr(1);
      if (hex.size() == 6) { const long v = strtol(hex.c_str(), nullptr, 16); *r = (v >> 16) & 255; *g = (v >> 8) & 255; *b = v & 255; return true; }
      if (hex.size() == 12) { *r = (int)strtol(hex.substr(0, 2).c_str(), nullptr, 16); *g = (int)strtol(hex.substr(4, 2).c_str(), nullptr, 16); *b = (int)strtol(hex.substr(8, 2).c_str(), nullptr, 16); return true; }
      if (hex.size() == 3) { const long v = strtol(hex.c_str(), nullptr, 16); *r = ((v >> 8) & 15) * 17; *g = ((v >> 4) & 15) * 17; *b = (v & 15) * 17; return true; }
      return false;
    }
    auto it = names.find(l);
    if (it == names.end()) return false;
    *r = (it->second >> 16) & 255; *g = (it->second >> 8) & 255; *b = it->second & 255;
    return true;
  }
  bool onLoad(FileOp* fop) override {
    Bytes f;
    readAll(fop, f);
    // the quoted strings of the C source
    std::vector<std::string> lines;
    for (size_t p = 0; p < f.size(); ++p) {
      if (f[p] == '/' && p + 1 < f.size() && f[p + 1] == '*') { while (p + 1 < f.size() && !(f[p] == '*' && f[p + 1] == '/')) ++p; ++p; continue; }
      if (f[p] != '"') continue;
      std::string s;
      for (++p; p < f.size() && f[p] != '"'; ++p) { if (f[p] == '\\' && p + 1 < f.size()) ++p; s += (char)f[p]; }
      lines.push_back(s);
    }
    if (lines.empty()) { fop->setError("This is not an XPM file.\n"); return false; }
    long w, h, ncolors, cpp;
    if (sscanf(lines[0].c_str(), "%ld %ld %ld %ld", &w, &h, &ncolors, &cpp) != 4 || w < 1 || h < 1 || ncolors < 1 || cpp < 1 || cpp > 4 ||
        w > 65536 || h > 65536 || (long)lines.size() < 1 + ncolors + h) { fop->setError("The XPM header is not valid.\n"); return false; }
    std::map<std::string, Pixel> colors;
    for (long i = 0; i < ncolors; ++i) {
      const std::string& l = lines[1 + i];
      const std::string key = l.substr(0, cpp);
      // "key c #rrggbb" (or m/g/g4/s keys; the colour visual 'c' wins)
      std::vector<std::string> words;
      { std::string cur; for (char c : l.substr(cpp)) { if (std::isspace((unsigned char)c)) { if (!cur.empty()) words.push_back(cur); cur.clear(); } else cur += c; } if (!cur.empty()) words.push_back(cur); }
      Pixel p{0, 0, 0, 255};
      bool have = false;
      for (const char* want : {"c", "g", "g4", "m"}) {
        for (size_t k = 0; k + 1 < words.size() && !have; ++k) if (words[k] == want) {
          if (words[k + 1] == "None" || words[k + 1] == "none") { p.a = 0; have = true; }
          else if (colorName(words[k + 1], &p.r, &p.g, &p.b)) have = true;
        }
        if (have) break;
      }
      colors[key] = p;
    }
    Out out{fop};
    if (!out.create((int)w, (int)h, false)) return false;
    bool alpha = false;
    for (long y = 0; y < h; ++y) {
      const std::string& row = lines[1 + ncolors + y];
      for (long x = 0; x < w; ++x) {
        auto it = (size_t)((x + 1) * cpp) <= row.size() ? colors.find(row.substr(x * cpp, cpp)) : colors.end();
        const Pixel p = it == colors.end() ? Pixel{0, 0, 0, 0} : it->second;
        if (p.a != 255) alpha = true;
        out.put((int)x, (int)y, p.r, p.g, p.b, p.a);
      }
    }
    if (alpha) fop->sequenceSetHasAlpha(true);
    return true;
  }
  bool onSave(FileOp* fop) override {
    Src src{fop->sequenceImage(), fop};
    std::map<uint32_t, int> index;
    std::vector<Pixel> palette;
    std::vector<int> pix((size_t)src.w() * src.h());
    for (int y = 0; y < src.h(); ++y) for (int x = 0; x < src.w(); ++x) {
      Pixel p = src.at(x, y);
      if (p.a < 128) p = Pixel{0, 0, 0, 0};
      const uint32_t key = p.a == 0 ? 0xff000000u : (p.r << 16) | (p.g << 8) | p.b;
      auto it = index.find(key);
      if (it == index.end()) { it = index.emplace(key, (int)palette.size()).first; palette.push_back(p); }
      pix[(size_t)y * src.w() + x] = it->second;
    }
    static const char chars[] = " .XoO+@#$%&*=-;:>,<1234567890qwertyuipasdfghjklzxcvbnmMNBVCZASDFGHJKLPIUYTREWQ!~^/()_`'][{}|";
    const int nchars = (int)sizeof(chars) - 1;
    const int cpp = (int)palette.size() <= nchars ? 1 : 2;
    if ((int)palette.size() > nchars * nchars) { fop->setError("An XPM file can have at most %d colours (this picture has more).\n", nchars * nchars); return false; }
    auto key = [&](int i) { std::string s; if (cpp == 1) s += chars[i]; else { s += chars[i / nchars]; s += chars[i % nchars]; } return s; };
    std::string name = baseName(fop->filename());
    for (char& c : name) if (!std::isalnum((unsigned char)c)) c = '_';
    std::string s = "/* XPM */\nstatic char *" + name + "[] = {\n\"" + std::to_string(src.w()) + " " + std::to_string(src.h()) + " " + std::to_string(palette.size()) + " " + std::to_string(cpp) + "\",\n";
    char buf[16];
    for (size_t i = 0; i < palette.size(); ++i) {
      std::snprintf(buf, sizeof(buf), "#%02X%02X%02X", palette[i].r, palette[i].g, palette[i].b);
      std::string k = key((int)i);
      for (char& c : k) if (c == '\\' || c == '"') c = '.';
      s += "\"" + k + " c " + (palette[i].a == 0 ? "None" : buf) + "\",\n";
    }
    for (int y = 0; y < src.h(); ++y) {
      s += "\"";
      for (int x = 0; x < src.w(); ++x) { std::string k = key(pix[(size_t)y * src.w() + x]); for (char& c : k) if (c == '\\' || c == '"') c = '.'; s += k; }
      s += y + 1 < src.h() ? "\",\n" : "\"\n";
    }
    s += "};\n";
    return writeAll(fop, Bytes(s.begin(), s.end()));
  }
};
static FileFormat::Regular<XpmFormat> ffXpm{"xpm"};

// ---- Raw pixels -----------------------------------------------------------------------------------------------------------------

class RawFormat : public FileFormat {
  const char* onGetName() const override { return "raw"; }
  const char* onGetExtensions() const override { return "raw,rgb,rgba,gray"; }
  int onGetFlags() const override {
    return FILE_SUPPORT_LOAD | FILE_SUPPORT_SAVE | FILE_SUPPORT_RGB | FILE_SUPPORT_RGBA | FILE_SUPPORT_GRAY | FILE_SUPPORT_GRAYA | FILE_SUPPORT_INDEXED | FILE_SUPPORT_SEQUENCES;
  }
  static int bytesPerPixel(const std::string& ext) { return ext == "rgba" ? 4 : ext == "gray" ? 1 : 3; }
  bool onLoad(FileOp* fop) override {
    Bytes f;
    readAll(fop, f);
    const std::string ext = extensionOf(fop->filename());
    const int bpp = bytesPerPixel(ext);
    long w = 0, h = 0;
    const std::string name = baseName(fop->filename());
    // the last "<number>x<number>" of the name
    for (size_t i = 0; i < name.size(); ++i) {
      if (!std::isdigit((unsigned char)name[i]) || (i > 0 && std::isdigit((unsigned char)name[i - 1]))) continue;
      char* end;
      const long a = strtol(name.c_str() + i, &end, 10);
      if ((*end == 'x' || *end == 'X') && std::isdigit((unsigned char)end[1])) { const long b = strtol(end + 1, &end, 10); if (a > 0 && b > 0) { w = a; h = b; } }
    }
    const size_t pixels = f.size() / bpp;
    if (!w) {
      long side = 0;
      while ((size_t)(side + 1) * (side + 1) <= pixels) ++side;
      if (side > 0 && (size_t)side * side == pixels) w = h = side;
    }
    if (w < 1 || h < 1 || (size_t)w * h * bpp > f.size()) {
      fop->setError("A raw file has no header, so its size is taken from its name: put _WIDTHxHEIGHT before the extension (for example photo_640x480.%s).\n", ext.c_str());
      return false;
    }
    Out out{fop};
    if (!out.create((int)w, (int)h, bpp == 1)) return false;
    for (long y = 0; y < h; ++y) for (long x = 0; x < w; ++x) {
      const uint8_t* p = &f[((size_t)y * w + x) * bpp];
      if (bpp == 1) out.put((int)x, (int)y, p[0], p[0], p[0], 255);
      else out.put((int)x, (int)y, p[0], p[1], p[2], bpp == 4 ? p[3] : 255);
    }
    if (bpp == 4) fop->sequenceSetHasAlpha(true);
    return true;
  }
  bool onSave(FileOp* fop) override {
    Src src{fop->sequenceImage(), fop};
    const int bpp = bytesPerPixel(extensionOf(fop->filename()));
    Bytes out;
    out.reserve((size_t)src.w() * src.h() * bpp);
    for (int y = 0; y < src.h(); ++y) for (int x = 0; x < src.w(); ++x) {
      const Pixel p = src.at(x, y);
      if (bpp == 1) out.push_back((uint8_t)luma(p));
      else { out.push_back(p.r); out.push_back(p.g); out.push_back(p.b); if (bpp == 4) out.push_back(p.a); }
    }
    return writeAll(fop, out);
  }
};
static FileFormat::Regular<RawFormat> ffRaw{"raw"};

// ---- Photoshop (.psd): the flattened picture ------------------------------------------------------------------------------------

class PsdFormat : public FileFormat {
  const char* onGetName() const override { return "psd"; }
  const char* onGetExtensions() const override { return "psd"; }
  int onGetFlags() const override {
    return FILE_SUPPORT_LOAD | FILE_SUPPORT_SAVE | FILE_SUPPORT_RGB | FILE_SUPPORT_RGBA | FILE_SUPPORT_GRAY | FILE_SUPPORT_GRAYA | FILE_SUPPORT_INDEXED | FILE_SUPPORT_SEQUENCES;
  }
  static uint32_t be32(const uint8_t* p) { return ((uint32_t)p[0] << 24) | (p[1] << 16) | (p[2] << 8) | p[3]; }
  static uint16_t be16(const uint8_t* p) { return (p[0] << 8) | p[1]; }
  bool onLoad(FileOp* fop) override {
    Bytes f;
    readAll(fop, f);
    if (f.size() < 30 || std::memcmp(f.data(), "8BPS", 4) != 0 || be16(&f[4]) != 1) { fop->setError("This is not a Photoshop (.psd) file.\n"); return false; }
    const int channels = be16(&f[12]);
    const uint32_t h = be32(&f[14]), w = be32(&f[18]);
    const int depth = be16(&f[22]), mode = be16(&f[24]);
    if (!w || !h || w > 30000 || h > 30000 || (depth != 8 && depth != 16 && depth != 1) || channels < 1 || channels > 56) { fop->setError("This Photoshop file is not supported (depth %d).\n", depth); return false; }
    if (mode != 0 && mode != 1 && mode != 2 && mode != 3 && mode != 4) { fop->setError("This Photoshop colour mode (%d) is not supported.\n", mode); return false; }
    size_t pos = 26;
    const uint32_t colorLen = be32(&f[pos]);
    Bytes palette(f.begin() + pos + 4, f.begin() + std::min<size_t>(f.size(), pos + 4 + colorLen));
    pos += 4 + colorLen;
    for (int i = 0; i < 2 && pos + 4 <= f.size(); ++i) pos += 4 + be32(&f[pos]);   // image resources, layers and masks
    if (pos + 2 > f.size()) { fop->setError("The Photoshop file is truncated.\n"); return false; }
    const int compression = be16(&f[pos]); pos += 2;
    const size_t rowBytes = depth == 1 ? (w + 7) / 8 : (size_t)w * (depth / 8);
    Bytes data((size_t)channels * h * rowBytes);
    if (compression == 0) {
      std::memcpy(data.data(), &f[pos], std::min(data.size(), f.size() - pos));
    } else if (compression == 1) {   // PackBits per row, preceded by the table of row lengths
      size_t table = pos, in = pos + (size_t)channels * h * 2, out = 0;
      for (size_t r = 0; r < (size_t)channels * h; ++r) {
        const size_t len = be16(&f[table + r * 2]), end = std::min(f.size(), in + len);
        size_t rowOut = 0;
        while (in < end && rowOut < rowBytes) {
          const int8_t c = (int8_t)f[in++];
          if (c >= 0) { for (int k = 0; k <= c && in < end && rowOut < rowBytes; ++k) { data[out + rowOut++] = f[in++]; } }
          else if (c != -128) { const uint8_t v = in < end ? f[in++] : 0; for (int k = 0; k < 1 - c && rowOut < rowBytes; ++k) data[out + rowOut++] = v; }
        }
        in = end;
        out += rowBytes;
      }
    } else { fop->setError("This Photoshop file's compression (%d) is not supported.\n", compression); return false; }
    auto sample = [&](int ch, uint32_t x, uint32_t y) -> int {   // 8-bit value
      const uint8_t* row = &data[((size_t)ch * h + y) * rowBytes];
      if (depth == 16) return row[x * 2];
      if (depth == 1) return (row[x / 8] >> (7 - (x & 7))) & 1 ? 0 : 255;   // 1 is black
      return row[x];
    };
    if (mode == 2 && depth == 8 && palette.size() >= 768) {   // indexed
      Image* image = fop->sequenceImage(IMAGE_INDEXED, w, h);
      if (!image) return false;
      fop->sequenceSetNColors(256);
      for (int i = 0; i < 256; ++i) fop->sequenceSetColor(i, palette[i], palette[256 + i], palette[512 + i]);
      for (uint32_t y = 0; y < h; ++y) for (uint32_t x = 0; x < w; ++x) put_pixel(image, x, y, sample(0, x, y));
      return true;
    }
    const bool gray = mode == 1 || mode == 0;
    const int colorChannels = mode == 4 ? 4 : gray ? 1 : 3;
    const bool alpha = channels > colorChannels;
    Out out{fop};
    if (!out.create(w, h, gray)) return false;
    for (uint32_t y = 0; y < h; ++y) for (uint32_t x = 0; x < w; ++x) {
      int r, g, b, a = alpha ? sample(colorChannels, x, y) : 255;
      if (mode == 4) {   // CMYK is stored inverted (255 = no ink)
        const int c = sample(0, x, y), m = sample(1, x, y), ye = sample(2, x, y), k = sample(3, x, y);
        r = c * k / 255; g = m * k / 255; b = ye * k / 255;
        a = channels > 4 ? sample(4, x, y) : 255;
      } else if (gray) r = g = b = sample(0, x, y);
      else { r = sample(0, x, y); g = sample(1, x, y); b = sample(2, x, y); }
      out.put(x, y, r, g, b, a);
    }
    if (alpha) fop->sequenceSetHasAlpha(true);
    return true;
  }
  bool onSave(FileOp* fop) override {
    Src src{fop->sequenceImage(), fop};
    const bool alpha = src.hasAlpha();
    const int channels = alpha ? 4 : 3;
    Bytes out;
    auto put32 = [&](uint32_t v) { for (int s = 24; s >= 0; s -= 8) out.push_back((v >> s) & 255); };
    auto put16 = [&](unsigned v) { out.push_back((v >> 8) & 255); out.push_back(v & 255); };
    out.insert(out.end(), {'8', 'B', 'P', 'S'}); put16(1); out.insert(out.end(), 6, 0);
    put16(channels); put32(src.h()); put32(src.w()); put16(8); put16(3);
    put32(0); put32(0); put32(0);   // no colour data, resources, or layers
    put16(0);                       // raw image data
    for (int c = 0; c < channels; ++c) for (int y = 0; y < src.h(); ++y) for (int x = 0; x < src.w(); ++x) {
      const Pixel p = src.at(x, y);
      out.push_back((uint8_t)(c == 0 ? p.r : c == 1 ? p.g : c == 2 ? p.b : p.a));
    }
    return writeAll(fop, out);
  }
};
static FileFormat::Regular<PsdFormat> ffPsd{"psd"};

}  // namespace app
