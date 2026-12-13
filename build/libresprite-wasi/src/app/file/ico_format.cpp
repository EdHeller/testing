// Aseprite    | Copyright (C) 2001-2015  David Capello
// LibreSprite | Copyright (C) 2021-2026  LibreSprite contributors
//
// This program is free software; you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 2 as
// published by the Free Software Foundation.
//
// ico.c - Based on the code of Elias Pschernig.
//
// Windows icons (.ico). Reading understands every icon the format has: 1, 2, 4, 8, 16, 24 and 32 bits per pixel BMP
// images (with the AND mask and, for 32 bits, the alpha channel) and PNG compressed images (the usual kind for 256x256),
// in files with any number of sizes; the largest image is loaded. Writing makes one image per frame: 8 bits per pixel
// for indexed sprites, otherwise 32 bits per pixel with alpha, or PNG compressed when the size is 256x256 or more.

#ifdef HAVE_CONFIG_H
#include "config.h"
#endif

#include "app/document.h"
#include "app/file/file.h"
#include "app/file/file_format.h"
#include "app/file/format_options.h"
#include "base/file_handle.h"
#include "doc/doc.h"
#include "doc/pixel_format.h"
#include "render/render.h"

#include <png.h>

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <memory>
#include <stdexcept>
#include <vector>

namespace app {

using namespace base;

class IcoFormat : public FileFormat {
  const char* onGetName() const override { return "ico"; }
  const char* onGetExtensions() const override { return "ico"; }
  int onGetFlags() const override {
    return
      FILE_SUPPORT_LOAD |
      FILE_SUPPORT_SAVE |
      FILE_SUPPORT_RGB |
      FILE_SUPPORT_RGBA |
      FILE_SUPPORT_GRAY |
      FILE_SUPPORT_GRAYA |
      FILE_SUPPORT_SEQUENCES |
      FILE_SUPPORT_INDEXED;
  }

  bool onLoad(FileOp* fop) override;
  bool onSave(FileOp* fop) override;
};

static FileFormat::Regular<IcoFormat> ff{"ico"};

namespace {

using Bytes = std::vector<uint8_t>;

uint16_t rd16(const uint8_t* p) { return p[0] | (p[1] << 8); }
uint32_t rd32(const uint8_t* p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }
void wr16(Bytes& b, unsigned v) { b.push_back(v & 255); b.push_back((v >> 8) & 255); }
void wr32(Bytes& b, uint32_t v) { for (int i = 0; i < 4; ++i) b.push_back((v >> (8 * i)) & 255); }

struct Entry {
  int width, height, bpp;
  uint32_t size, offset;
};

// A decoded icon image: RGBA pixels, plus the palette and indices when it had at most 8 bits per pixel.
struct Decoded {
  int width = 0, height = 0;
  std::vector<uint32_t> rgba;     // doc::rgba values, row 0 at the top
  bool indexed = false;
  std::vector<uint8_t> index;
  std::vector<uint32_t> palette;  // doc::rgba
  bool masked = false;            // some pixel is transparent through the AND mask
};

struct MemSource { const uint8_t* data; size_t size, pos; };

void pngRead(png_structp png, png_bytep out, png_size_t n) {
  auto* s = (MemSource*)png_get_io_ptr(png);
  if (s->pos + n > s->size) png_error(png, "truncated PNG in icon");
  std::memcpy(out, s->data + s->pos, n);
  s->pos += n;
}

bool decodePng(const uint8_t* data, size_t size, Decoded& d) {
  png_structp png = png_create_read_struct(PNG_LIBPNG_VER_STRING, nullptr, nullptr, nullptr);
  png_infop info = png ? png_create_info_struct(png) : nullptr;
  if (!png || !info) { if (png) png_destroy_read_struct(&png, nullptr, nullptr); return false; }
  std::vector<uint8_t> pixels;
  std::vector<png_bytep> rows;
  if (setjmp(png_jmpbuf(png))) { png_destroy_read_struct(&png, &info, nullptr); return false; }
  MemSource src{data, size, 0};
  png_set_read_fn(png, &src, pngRead);
  png_read_info(png, info);
  png_set_expand(png); png_set_strip_16(png); png_set_gray_to_rgb(png); png_set_packing(png);
  png_set_filler(png, 0xff, PNG_FILLER_AFTER);
  png_read_update_info(png, info);
  d.width = png_get_image_width(png, info);
  d.height = png_get_image_height(png, info);
  if (d.width <= 0 || d.height <= 0 || d.width > 16384 || d.height > 16384) { png_destroy_read_struct(&png, &info, nullptr); return false; }
  pixels.resize((size_t)d.width * d.height * 4);
  rows.resize(d.height);
  for (int y = 0; y < d.height; ++y) rows[y] = pixels.data() + (size_t)y * d.width * 4;
  png_read_image(png, rows.data());
  png_destroy_read_struct(&png, &info, nullptr);
  d.rgba.resize((size_t)d.width * d.height);
  for (size_t i = 0; i < d.rgba.size(); ++i)
    d.rgba[i] = doc::rgba(pixels[i * 4], pixels[i * 4 + 1], pixels[i * 4 + 2], pixels[i * 4 + 3]);
  return true;
}

bool decodeBmp(const uint8_t* p, size_t size, int dirWidth, int dirHeight, Decoded& d) {
  if (size < 40) return false;
  const uint32_t hsize = rd32(p);
  if (hsize < 40 || hsize > size) return false;
  const int w = (int32_t)rd32(p + 4);
  int h = (int32_t)rd32(p + 8);
  const int bpp = rd16(p + 14);
  const uint32_t compression = rd32(p + 16);
  uint32_t clrUsed = rd32(p + 32);
  if (compression != 0 && compression != 3) return false;   // BI_RGB (BI_BITFIELDS is read as plain 32 bpp)
  // The height is that of the XOR bitmap plus the AND mask. Some files already give just the image height.
  if (h == 2 * dirHeight || h == 2 * w || (dirHeight == 0 && h == 2 * w)) h /= 2;
  else if (h > w * 2) h /= 2;
  if (w <= 0 || h <= 0 || w > 16384 || h > 16384) return false;
  (void)dirWidth;
  if (bpp != 1 && bpp != 2 && bpp != 4 && bpp != 8 && bpp != 16 && bpp != 24 && bpp != 32) return false;

  size_t pos = hsize;
  size_t colors = 0;
  if (bpp <= 8) {
    colors = clrUsed ? clrUsed : (size_t)1 << bpp;
    if (colors > ((size_t)1 << bpp)) colors = (size_t)1 << bpp;
    if (pos + colors * 4 > size) return false;
    d.palette.resize(colors);
    for (size_t i = 0; i < colors; ++i) {
      const uint8_t* e = p + pos + i * 4;
      d.palette[i] = doc::rgba(e[2], e[1], e[0], 255);
    }
    pos += colors * 4;
  }
  const size_t stride = (((size_t)w * bpp + 31) / 32) * 4;
  if (pos + stride * h > size) return false;
  const size_t andStride = (((size_t)w + 31) / 32) * 4;
  const bool hasMask = pos + stride * h + andStride * h <= size;

  d.width = w; d.height = h;
  d.rgba.assign((size_t)w * h, 0);
  d.indexed = bpp <= 8;
  if (d.indexed) d.index.assign((size_t)w * h, 0);
  bool anyAlpha = false;
  for (int y = 0; y < h; ++y) {
    const uint8_t* row = p + pos + stride * (h - 1 - y);   // bottom-up
    for (int x = 0; x < w; ++x) {
      uint32_t c = 0;
      switch (bpp) {
        case 1: case 2: case 4: case 8: {
          const int per = 8 / bpp, shift = 8 - bpp - (x % per) * bpp;
          const unsigned idx = (row[x / per] >> shift) & ((1u << bpp) - 1);
          d.index[(size_t)y * w + x] = idx < colors ? idx : 0;
          c = idx < colors ? d.palette[idx] : doc::rgba(0, 0, 0, 255);
          break;
        }
        case 16: {   // 5-5-5
          const unsigned v = rd16(row + x * 2);
          auto e = [](unsigned n) { return (n << 3) | (n >> 2); };
          c = doc::rgba(e((v >> 10) & 31), e((v >> 5) & 31), e(v & 31), 255);
          break;
        }
        case 24: c = doc::rgba(row[x * 3 + 2], row[x * 3 + 1], row[x * 3], 255); break;
        case 32:
          c = doc::rgba(row[x * 4 + 2], row[x * 4 + 1], row[x * 4], row[x * 4 + 3]);
          if (row[x * 4 + 3]) anyAlpha = true;
          break;
      }
      d.rgba[(size_t)y * w + x] = c;
    }
  }
  // The AND mask: 1 means transparent. For 32 bpp it only matters when the alpha channel is unused (all zero).
  if (hasMask) {
    for (int y = 0; y < h; ++y) {
      const uint8_t* row = p + pos + stride * h + andStride * (h - 1 - y);
      for (int x = 0; x < w; ++x) {
        const bool transparent = (row[x / 8] >> (7 - x % 8)) & 1;
        uint32_t& c = d.rgba[(size_t)y * w + x];
        if (bpp == 32) {
          if (!anyAlpha) c = transparent ? 0 : doc::rgba(doc::rgba_getr(c), doc::rgba_getg(c), doc::rgba_getb(c), 255);
        } else if (transparent) {
          c = 0;
          d.masked = true;
        }
      }
    }
  } else if (bpp == 32 && !anyAlpha) {
    for (auto& c : d.rgba) c |= 0xff000000u;   // doc::rgba keeps alpha in the top byte
  }
  return true;
}

void pngWrite(png_structp png, png_bytep data, png_size_t n) {
  auto* out = (Bytes*)png_get_io_ptr(png);
  out->insert(out->end(), data, data + n);
}
void pngFlush(png_structp) {}

bool encodePng(const Bytes& rgba, int w, int h, Bytes& out) {
  png_structp png = png_create_write_struct(PNG_LIBPNG_VER_STRING, nullptr, nullptr, nullptr);
  png_infop info = png ? png_create_info_struct(png) : nullptr;
  if (!png || !info) { if (png) png_destroy_write_struct(&png, nullptr); return false; }
  if (setjmp(png_jmpbuf(png))) { png_destroy_write_struct(&png, &info); return false; }
  png_set_write_fn(png, &out, pngWrite, pngFlush);
  png_set_IHDR(png, info, w, h, 8, PNG_COLOR_TYPE_RGBA, PNG_INTERLACE_NONE, PNG_COMPRESSION_TYPE_DEFAULT, PNG_FILTER_TYPE_DEFAULT);
  png_write_info(png, info);
  for (int y = 0; y < h; ++y) png_write_row(png, (png_bytep)rgba.data() + (size_t)y * w * 4);
  png_write_end(png, info);
  png_destroy_write_struct(&png, &info);
  return true;
}

}  // namespace

bool IcoFormat::onLoad(FileOp* fop)
{
  FileHandle handle(open_file_with_exception(fop->filename(), "rb"));
  FILE* f = handle.get();
  Bytes file;
  {
    uint8_t buf[65536];
    size_t n;
    while ((n = fread(buf, 1, sizeof(buf), f)) > 0) file.insert(file.end(), buf, buf + n);
  }
  if (file.size() < 6 || rd16(&file[0]) != 0 || (rd16(&file[2]) != 1 && rd16(&file[2]) != 2)) {
    fop->setError("Invalid ICO file type.\n");
    return false;
  }
  const unsigned count = rd16(&file[4]);
  if (count < 1) {
    fop->setError("This ICO files does not contain images.\n");
    return false;
  }
  if (file.size() < 6 + count * 16) {
    fop->setError("The ICO file is truncated.\n");
    return false;
  }

  // Try the entries from the largest down (a damaged one is skipped).
  std::vector<Entry> entries;
  for (unsigned i = 0; i < count; ++i) {
    const uint8_t* e = &file[6 + i * 16];
    Entry en;
    en.width = e[0] ? e[0] : 256;
    en.height = e[1] ? e[1] : 256;
    en.bpp = rd16(e + 6);
    en.size = rd32(e + 8);
    en.offset = rd32(e + 12);
    entries.push_back(en);
  }
  std::stable_sort(entries.begin(), entries.end(), [](const Entry& a, const Entry& b) {
    if (a.width * a.height != b.width * b.height) return a.width * a.height > b.width * b.height;
    return a.bpp > b.bpp;
  });

  Decoded d;
  bool ok = false;
  for (const Entry& en : entries) {
    if ((size_t)en.offset >= file.size()) continue;
    const size_t size = std::min<size_t>(en.size ? en.size : file.size() - en.offset, file.size() - en.offset);
    const uint8_t* p = &file[en.offset];
    Decoded t;
    const bool isPng = size >= 8 && std::memcmp(p, "\x89PNG\r\n\x1a\n", 8) == 0;
    if (isPng ? decodePng(p, size, t) : decodeBmp(p, size, en.width, en.height, t)) {
      d = std::move(t);
      ok = true;
      break;
    }
  }
  if (!ok) {
    fop->setError("No image in the ICO file could be read.\n");
    return false;
  }

  const bool indexed = d.indexed && !d.masked;
  Image* image = fop->sequenceImage(indexed ? IMAGE_INDEXED : IMAGE_RGB, d.width, d.height);
  if (!image) return false;
  if (indexed) {
    auto pal = Palette::create(std::max<size_t>(d.palette.size(), 2));
    for (size_t i = 0; i < d.palette.size(); ++i) pal->setEntry(i, d.palette[i]);
    fop->document()->sprite()->setPalette(*pal, true);
    for (int y = 0; y < d.height; ++y)
      for (int x = 0; x < d.width; ++x)
        put_pixel(image, x, y, d.index[(size_t)y * d.width + x]);
  }
  else {
    bool alpha = false;
    for (int y = 0; y < d.height; ++y)
      for (int x = 0; x < d.width; ++x) {
        const uint32_t c = d.rgba[(size_t)y * d.width + x];
        if (doc::rgba_geta(c) != 255) alpha = true;
        put_pixel(image, x, y, c);
      }
    if (alpha) fop->sequenceSetHasAlpha(true);
  }
  return true;
}

bool IcoFormat::onSave(FileOp* fop)
{
  const Sprite* sprite = fop->document()->sprite();
  const int w = sprite->width(), h = sprite->height();
  if (w > 256 || h > 256) {
    fop->setError("An icon can be at most 256x256 pixels (this sprite is %dx%d).\n", w, h);
    return false;
  }
  const frame_t num = sprite->totalFrames();
  const bool indexed = sprite->pixelFormat() == IMAGE_INDEXED;
  const bool png = w >= 256 || h >= 256;   // the format's own convention for the biggest size

  std::unique_ptr<Image> image(Image::create(sprite->pixelFormat(), w, h));
  render::Render render;
  std::vector<Bytes> payload;
  for (frame_t n = frame_t(0); n < num; ++n) {
    render.renderSprite(image.get(), sprite, n);
    Bytes data;
    if (png) {
      Bytes rgba((size_t)w * h * 4);
      for (int y = 0; y < h; ++y)
        for (int x = 0; x < w; ++x) {
          const uint32_t c = get_pixel(image.get(), x, y);
          uint8_t* o = &rgba[((size_t)y * w + x) * 4];
          if (indexed) { const uint32_t pc = sprite->palette(n)->getEntry(c); o[0] = doc::rgba_getr(pc); o[1] = doc::rgba_getg(pc); o[2] = doc::rgba_getb(pc); o[3] = c == 0 ? 0 : 255; }
          else if (sprite->pixelFormat() == IMAGE_GRAYSCALE) { o[0] = o[1] = o[2] = doc::graya_getv(c); o[3] = doc::graya_geta(c); }
          else { o[0] = doc::rgba_getr(c); o[1] = doc::rgba_getg(c); o[2] = doc::rgba_getb(c); o[3] = doc::rgba_geta(c); }
        }
      if (!encodePng(rgba, w, h, data)) {
        fop->setError("Cannot write the PNG image inside the icon.\n");
        return false;
      }
    }
    else {
      const int bpp = indexed ? 8 : 32;
      const size_t stride = (((size_t)w * bpp + 31) / 32) * 4, andStride = (((size_t)w + 31) / 32) * 4;
      wr32(data, 40); wr32(data, w); wr32(data, h * 2); wr16(data, 1); wr16(data, bpp);
      wr32(data, 0); wr32(data, (uint32_t)((stride + andStride) * h)); wr32(data, 0); wr32(data, 0);
      wr32(data, indexed ? 256 : 0); wr32(data, 0);
      if (indexed) {
        const Palette* pal = sprite->palette(n);
        for (int i = 0; i < 256; ++i) {
          const uint32_t c = i < pal->size() ? pal->getEntry(i) : 0;
          data.push_back(doc::rgba_getb(c)); data.push_back(doc::rgba_getg(c)); data.push_back(doc::rgba_getr(c)); data.push_back(0);
        }
      }
      Bytes mask(andStride * h, 0);
      for (int y = h - 1; y >= 0; --y) {
        const size_t rowStart = data.size();
        for (int x = 0; x < w; ++x) {
          const uint32_t c = get_pixel(image.get(), x, y);
          bool transparent = false;
          if (indexed) { data.push_back((uint8_t)c); transparent = c == 0; }
          else if (sprite->pixelFormat() == IMAGE_GRAYSCALE) {
            const int v = doc::graya_getv(c), a = doc::graya_geta(c);
            data.push_back(v); data.push_back(v); data.push_back(v); data.push_back(a); transparent = a == 0;
          } else {
            const int a = doc::rgba_geta(c);
            data.push_back(doc::rgba_getb(c)); data.push_back(doc::rgba_getg(c)); data.push_back(doc::rgba_getr(c)); data.push_back(a);
            transparent = a == 0;
          }
          if (transparent) mask[andStride * (h - 1 - y) + x / 8] |= 0x80 >> (x % 8);
        }
        data.resize(rowStart + stride, 0);
      }
      data.insert(data.end(), mask.begin(), mask.end());
    }
    payload.push_back(std::move(data));
  }

  Bytes out;
  wr16(out, 0); wr16(out, 1); wr16(out, (unsigned)num);
  uint32_t offset = 6 + 16 * (uint32_t)num;
  for (const Bytes& data : payload) {
    out.push_back(w >= 256 ? 0 : w); out.push_back(h >= 256 ? 0 : h);
    out.push_back(indexed && !png ? 0 : 0); out.push_back(0);
    wr16(out, 1); wr16(out, png ? 32 : (indexed ? 8 : 32));
    wr32(out, (uint32_t)data.size()); wr32(out, offset);
    offset += (uint32_t)data.size();
  }
  for (const Bytes& data : payload) out.insert(out.end(), data.begin(), data.end());

  FileHandle handle(open_file_with_exception(fop->filename(), "wb"));
  if (fwrite(out.data(), 1, out.size(), handle.get()) != out.size()) {
    fop->setError("Cannot write the icon file.\n");
    return false;
  }
  return true;
}

} // namespace app
