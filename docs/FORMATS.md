# Coropata data formats

These are the formats of the files in the PC (Steam) release's `data/`
folder, as read by `src/assets/`. Everything is little-endian. Addresses
such as `0x45e780` refer to `coropata.exe`. The port ships none of this
data: it reads the user's own installed copy at run time.

Verified against the user's install by `tests/test_assets.c` (2018 checks),
with expected values computed by independent Python decoders in
`tools/re/` (`pac.py`, `huff.py`, `img.py`).

## Folder layout

```
data/filelist.lst          index, Japanese      (used by the exe)
data/filelist_us.lst       index, English       (used by the exe)
data/filelist_full*.lst    leftover indexes     (never opened by the exe)
data/packfile00000.pac     357 entries: all Japanese data + shared assets
data/packfile00001.pac     66 entries: English text/menu/demo variants
data/packfile00002..8.pac  leftovers (pack 8 duplicates pack 1's names)
data/SOUND.xgs/.xsb/.xwb, SOUND_S.xwb   XACT audio banks (not parsed yet)
```

`gd_open()` uses the presence and consistency of these files as the
ownership check: the selected filelist must exist, every pack it refers to
must exist, and each referenced pack entry must carry the same name.

## Compression: static Huffman (exe `0x45e780`)

Used by the filelists and by every pack entry (`flags & 1`).

* Bits are read MSB-first from consecutive bytes.
* The code tree comes first, serialised pre-order: bit `1` = internal node
  (its left subtree follows, then its right subtree); bit `0` = leaf,
  followed by its 8-bit symbol. Internal nodes are numbered from `0x100`.
* Then one code per output byte: start at the root, bit `0` = left,
  bit `1` = right, until a leaf. The output size comes from the container
  (filelist header or pack entry); there is no end marker.
* A tree that is a single leaf (bit `0` + symbol) produces that symbol
  `usize` times without consuming more bits.
* Reading past the end of the input yields zero bits.

`huff_decompress()` resolves the first 11 bits of each code with one table
lookup and walks the tree for longer codes.

## Filelist: `filelist.lst` / `filelist_us.lst` (loader `0x45eba0`)

```
0x00 u32 0
0x04 u32 csize        compressed size
0x08 u32 usize        decompressed size (618552 in the shipped files)
0x0c u32 flags        1 = Huffman
0x10 csize bytes of data
```

The decompressed blob is a DW_PACK-style hash index:

```
0x00000  "DW_PACK\0"
0x00008  u32 0
0x0000c  u32 363       (not the entry count; unused)
0x00010  65536 buckets * { u32 firstEntry (0xffffffff = empty), u32 count }
0x80010  N entries * 264 bytes, ordered by bucket:
           char name[260]   as stored, e.g. "tex\\parts_001to063.img"
           u32  ref         (packNumber << 16) | indexInPack
N = (usize - 0x80010) / 264 = 357
```

The bucket of a name is **CRC-16/XMODEM** (poly `0x1021`, init 0, no
reflection) of the stored name (lower case, `\` separators). Lookups in the
port normalise the requested path the same way, so they are
case-insensitive and accept `/` or `\`.

The two shipped lists differ only in `ref`: the Japanese list points all
357 names into pack 0; the English list points 66 of them (CSV text, demo
scripts, title/menu textures) into pack 1. That is the whole language
mechanism: the same name resolves to a different pack entry.

## Pack: `packfileNNNNN.pac`

`NNNNN` is the pack number in `%05d`.

```
0x00 "DW_PACK\0"
0x08 u32 0
0x0c u32 count
0x10 u32 packNumber   (matches the file name)
0x14 count entries * 0x120 bytes:
       +0x000 u32  0
       +0x004 u16  index        (== position in this pack)
       +0x006 u16  pack         (== packNumber)
       +0x008 char name[264]
       +0x110 u32  csize
       +0x114 u32  usize
       +0x118 u32  flags        1 = Huffman (all shipped entries)
       +0x11c u32  offset       relative to the data base below
data base = 0x14 + count * 0x120
```

## Textures: `*.img` (`LUK_TIMG`)

```
0x00 "LUK_TIMG"
0x08 u32 0
0x0c u32 width
0x10 u32 height
0x14 u32 format      1 = paletted, 4 = direct RGBA8888
0x18 u32 ncolors     palette entries in use (0 for format 4)
0x1c u32 datasize    bytes after the 32-byte header
0x20 format 1: palette, then pixels
       ncolors <= 16: 16 palette entries (64 bytes), 4 bpp,
                      low nibble = even pixel, high nibble = odd pixel
       otherwise:     256 palette entries (1024 bytes), 8 bpp
       palette entries are R, G, B, A bytes
     format 4: width*height R, G, B, A pixels
```

Rows are stored **bottom-up** (OpenGL upload order); `img_decode(...,
flip_y = true, ...)` returns top-down rows. Shipped data: 62 textures at
8 bpp, 43 at 4 bpp, 1 direct RGBA (`tex/textdummy.img`, 256x256).

## Text tables: `*.csv`

UTF-16LE with a BOM (`FF FE`). Records end with CR LF, fields are separated
by `,`, and a field may be quoted with `"`. A quoted field may contain bare
LF (multi-line UI text) and `""` for a literal quote. `csv_parse_utf16()`
returns UTF-8 strings.

Shipped tables (each has a Japanese copy in pack 0 and an English copy in
pack 1, chosen through the filelist):

| file | contents |
|---|---|
| `data/stage/stagedata_u.csv` | stage list (below) |
| `data/stage/partsdata_u.csv` | part names and descriptions |
| `data/textresource_u.csv` | UI strings |
| `data/demostr_u.csv` | demo / cut-scene text |

### `stagedata_u.csv`

Row 0 is a header (`STAGE ID, , , クリア条件番号, 背景, BGM`). Each later row:

| column | meaning |
|---|---|
| 0 | stage id (0..192; id 0 is a placeholder with no title) |
| 1 | title |
| 2 | goal text (may contain line breaks) |
| 3 | clear-condition number |
| 4 | background name (`TOWN`, `STORE`, ...) |
| 5 | BGM name (`HIMAWARI`, ...) |

`stageinfo_load()` returns an array indexed by stage id (193 entries).

## Stages: `data/stage/stagedataNNN.dat`

Readers in the exe: `0x440a50`, `0x43b6c0`, `0x43b6f0`, `0x43b7c0`.
192 files, `NNN` = 001..192. The Nintendo DS release has the same stage
data.

```
0x00 u32 idxInfo      word index of the info block, relative to 0x20
0x04 u32 idxCond      word index of the condition block
0x08 u32 idxObj       word index of the object block
0x0c u32 reserved[5]  0xffffffff
0x20 ...              word area
```

Shipped files always use `idxInfo = 0`, `idxCond = 8`,
`idxObj = 9 + 2 * ncond`, and the object block runs to the end of the file.
`stage_save()` writes exactly this layout, so loading and saving any
shipped stage reproduces it byte for byte. The reader derives the info
block length from where the next block starts.

Info block (8 words in shipped stages):

| word | meaning |
|---|---|
| 0 | stage width in pixels (e.g. 1000) |
| 1 | stage height in pixels (e.g. 600) |
| 2..7 | `0xffffffff` (unused) |

Condition block: `u32 n` (0..6), then `n * { u32 value, u32 flag }`.
`flag` values 1..9 occur; only the low byte is used. What the conditions
test is game logic, not yet documented here.

Object block: `u32 n`, then `n * 28` bytes:

| offset | type | meaning |
|---|---|---|
| 0x00 | u32 | part type, 0..79 (see `src/game/parts.h`) |
| 0x04 | s32 | x, DS fx32 pixels (20.12; 4096 = 1 px) |
| 0x08 | s32 | y, fx32 pixels, y grows downward |
| 0x0c | u32 | angle, only the low 16 bits used (65536 = 360°) |
| 0x10 | u32 | flags; bit 1 is always set (the game ORs in 2). Shipped values: 2, 3, 10, 11, 26 |
| 0x14 | u32 | param: length / size / string id, depending on the part type |
| 0x18 | u32 | param2: low byte used; 0 in every shipped stage |

The fx32 pixel value is passed straight to Box2D as a 16.16 metre value,
so 1 m = 16 px (see `src/fx.h`).

## Not covered yet

* `font16.dat` (bitmap font), `data/demo/script*.dat` (demo scripts), and
  the other `.dat` tables in pack 0 are read as raw bytes only.
* XACT sound banks (`SOUND*.xwb/.xsb/.xgs`).
