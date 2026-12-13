// LibreSprite | Copyright (C) 2021-2026  LibreSprite contributors
//
// This program is free software; you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 2 as
// published by the Free Software Foundation.
//
// Camera RAW files (Canon CR2/CR3/CRW, Nikon NEF/NRW, Sony ARW/SRF/SR2, Adobe DNG, Fujifilm RAF, Olympus ORF, Panasonic RW2/RWL,
// Pentax PEF, Samsung SRW, Hasselblad 3FR, Mamiya MEF, Minolta MRW, Epson ERF, Kodak KDC/DCR, Sigma X3F, Phase One IIB/FFF, Leaf MOS ...),
// read with LibRaw (https://www.libraw.org, LGPL 2.1 / CDDL 1.0): the sensor data is demosaiced, white balanced with the camera's own
// setting and converted to sRGB, 8 bits per channel, rotated as the camera says. There is nothing to write: a camera RAW file cannot be
// made from a picture, so this format only reads.

#ifdef HAVE_CONFIG_H
#include "config.h"
#endif

#include "app/document.h"
#include "app/file/file.h"
#include "app/file/file_format.h"
#include "base/file_handle.h"
#include "doc/doc.h"
#include "doc/pixel_format.h"

#include <libraw/libraw.h>

#include <cstdint>
#include <cstdio>
#include <vector>

namespace app {

using namespace base;

class CameraRawFormat : public FileFormat {
  const char* onGetName() const override { return "cameraraw"; }
  const char* onGetExtensions() const override {
    return "cr2,cr3,crw,nef,nrw,arw,srf,sr2,dng,raf,orf,rw2,rwl,pef,srw,3fr,mef,mrw,erf,kdc,dcr,x3f,iiq,fff,mos,gpr,cap,rwz";
  }
  int onGetFlags() const override { return FILE_SUPPORT_LOAD | FILE_SUPPORT_RGB | FILE_SUPPORT_SEQUENCES; }
  int loadPriority() override { return 0; }   // after the formats that know their own extensions better (TIFF-based RAWs open as .tif too)

  bool onLoad(FileOp* fop) override {
    std::vector<uint8_t> data;
    {
      FileHandle handle(open_file_with_exception(fop->filename(), "rb"));
      uint8_t buf[65536];
      size_t n;
      while ((n = fread(buf, 1, sizeof(buf), handle.get())) > 0) data.insert(data.end(), buf, buf + n);
    }
    LibRaw raw;
    auto& p = raw.imgdata.params;
    p.use_camera_wb = 1;     // the white balance the camera chose
    p.output_bps = 8;
    p.output_color = 1;      // sRGB
    p.user_qual = 3;         // AHD demosaicing
    p.no_auto_bright = 0;
    p.use_auto_wb = 0;
    int rc = raw.open_buffer(data.data(), data.size());
    if (rc != LIBRAW_SUCCESS) { fop->setError("LibRaw cannot open this file: %s\n", libraw_strerror(rc)); return false; }
    fop->setProgress(0.1);
    rc = raw.unpack();
    if (rc != LIBRAW_SUCCESS) { fop->setError("LibRaw cannot read the sensor data: %s\n", libraw_strerror(rc)); return false; }
    fop->setProgress(0.4);
    rc = raw.dcraw_process();
    if (rc != LIBRAW_SUCCESS) { fop->setError("LibRaw cannot develop the picture: %s\n", libraw_strerror(rc)); return false; }
    fop->setProgress(0.9);
    int err = 0;
    libraw_processed_image_t* img = raw.dcraw_make_mem_image(&err);
    if (!img) { fop->setError("LibRaw cannot make the image: %s\n", libraw_strerror(err)); return false; }
    struct Free { libraw_processed_image_t* i; ~Free() { LibRaw::dcraw_clear_mem(i); } } guard{img};
    if (img->type != LIBRAW_IMAGE_BITMAP || img->bits != 8 || img->colors != 3) { fop->setError("Unexpected image format from LibRaw.\n"); return false; }
    Image* image = fop->sequenceImage(IMAGE_RGB, img->width, img->height);
    if (!image) return false;
    const uint8_t* px = img->data;
    for (int y = 0; y < img->height; ++y)
      for (int x = 0; x < img->width; ++x, px += 3) put_pixel(image, x, y, doc::rgba(px[0], px[1], px[2], 255));
    return true;
  }
  bool onSave(FileOp* fop) override {
    fop->setError("A camera RAW file cannot be written.\n");
    return false;
  }
};
static FileFormat::Regular<CameraRawFormat> ffCameraRaw{"cameraraw"};

}  // namespace app
