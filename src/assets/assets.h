/*
 * assets.h - readers/writers for Coropata's original data files.
 *
 * Nothing from the game ships with this port: every asset is read at run
 * time from the user's own installed copy (the folder that contains
 * coropata.exe and data/), or from an editable assets folder exported from
 * it. gd_open() refuses to start without one of them.
 *
 * Formats (all little-endian):
 *   data/filelist*.lst  16-byte header {0, csize, usize, flags} + Huffman
 *                       stream that unpacks to a DW_PACK index: 65536
 *                       CRC-16 buckets, then {name[260], (pack<<16)|index}.
 *                       filelist.lst = Japanese, filelist_us.lst = English.
 *   data/packfileNNNNN.pac  "DW_PACK\0", u32 0, u32 count, u32 packIndex,
 *                       count * 0x120 entries:
 *                         u32 unk, u16 index, u16 pack, char name[264],
 *                         u32 csize, u32 usize, u32 flags(1=huffman), u32 offset
 *                       data starts at 0x14 + count*0x120.
 *   Huffman: tree stored pre-order (bit 1 = node, 0 = leaf + 8-bit symbol),
 *            bits MSB-first, internal node ids from 0x100 (exe 0x45e780).
 *   *.img "LUK_TIMG": u32 0, w, h, fmt, ncolors, datasize; fmt 1: palette
 *            (16 or 256 RGBA8 entries; 4bpp if ncolors <= 16) then pixels,
 *            4bpp low nibble first; fmt 4: direct RGBA8 pixels.
 *            Rows stored bottom-up (OpenGL order).
 *   *.csv  UTF-16LE with BOM, quoted fields may contain newlines.
 *   stagedataNNN.dat: see Stage below.
 *   Full details: docs/FORMATS.md.
 */
#ifndef CORO_ASSETS_H
#define CORO_ASSETS_H

#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>

/* ---------------- game data (packfiles) ---------------- */
typedef enum { GD_LANG_JP = 0, GD_LANG_US = 1 } GdLang;

typedef struct GameData GameData;

/* dir = folder containing data/ (or the data/ folder itself).
   On failure returns NULL and writes a human-readable reason to err. */
GameData *gd_open(const char *dir, GdLang lang, char *err, size_t errsz);
void gd_close(GameData *gd);

/* path is the in-pack name, case-insensitive, '/' or '\\' separators,
   e.g. "data/stage/stagedata001.dat", "tex/parts_001to063.img".
   Language variants are resolved through the language's filelist.
   Returns malloc'd buffer (caller frees) or NULL. The buffer has one extra
   0 byte after `size` bytes for convenience. */
uint8_t *gd_read(GameData *gd, const char *path, size_t *size);
bool gd_exists(GameData *gd, const char *path);
/* A file lying loose in the data folder (not in a pack), such as the
   sound banks SOUND.xwb: its full path, found case-insensitively. */
bool gd_loose_path(GameData *gd, const char *name, char *out, size_t outsz);
/* Enumerate every entry name visible for the selected language
   (lowercase, '/' separators, sorted). */
int gd_count(GameData *gd);
const char *gd_name(GameData *gd, int i);

/* The editable assets folder (made by `coroextract GAMEDIR export DIR`).
   gd_open() accepts it in place of an install: a folder holding
   coropata-assets.txt, or one with such an assets/ folder inside. Entries
   are read from <root>/us or <root>/jp, then <root>/common; a .img name is
   served from the .png beside it, a UTF-8 .csv as UTF-16. There are no
   packs or sound banks: the sounds are WAV files under <root>/sound. */
bool gd_is_folder(const GameData *gd);
const char *gd_root(const GameData *gd);     /* the folder itself, or the data/ folder */
#define GD_ASSETS_MARKER "coropata-assets.txt"

/* Standalone helpers (exposed for tools/tests). */
int huff_decompress(const uint8_t *src, size_t srcsize, uint8_t *dst, size_t dstsize);
/* the inverse; returns the compressed size, 0 if dst is too small */
size_t huff_compress(const uint8_t *src, size_t n, uint8_t *dst, size_t dstcap);

/* Where an entry lives, for tools that patch the user's packs: the pack
   file, the file offset of its 0x120-byte directory record, and the offset
   its data offsets count from. false if there is no such entry. */
bool gd_locate(GameData *gd, const char *path, char *packPath, size_t packPathSize,
               long *dirRecord, long *dataBase);

/* ---------------- sound (XACT wave banks) ---------------- */
/* data/SOUND.xwb holds the music, 13 looping MS-ADPCM stereo tracks; wave
   i is the exe's BGM i (table 0x4af0e0, names bgm_1, bgm_2, bgm_3, bgm_6
   .. bgm_15; SOUND.xsb plays each cue's wave with an endless loop).
   SOUND_S.xwb (sound effects) is xWMA, which this reader cannot decode. */
typedef struct XwbWave {
    int channels, rate;
    uint32_t frames;                /* samples per channel */
    uint32_t loopStart, loopLength; /* in frames; loopLength 0: no loop region */
    int16_t *pcm;                   /* frames * channels, interleaved */
} XwbWave;
/* Decodes wave `index` of the bank at `path` (a file path). On failure
   returns false and writes a reason to err. */
bool xwb_load_wave(const char *path, int index, XwbWave *out, char *err, size_t errsz);
void xwb_wave_free(XwbWave *w);

/* sound effects: effect n is wave n of data/SOUND_S.xwb (sfxwav.c) */
#define SFX_COUNT 49
const char *sfx_name(int n);    /* the XACT cue name, "se1_1" .. "se2_28" (static buffer) */
bool wav_write(const char *path, const XwbWave *w);   /* 16-bit PCM .wav */
/* music track n (wave n of data/SOUND.xwb) as a file name in an assets
   folder: "bgm00_title" .. "bgm12_post_clear" (static buffer, no .wav) */
#define BGM_COUNT 13
const char *bgm_name(int n);

/* ---------------- images ---------------- */
typedef struct Image {
    int w, h;
    uint32_t *rgba;     /* w*h pixels, top-down rows, bytes R,G,B,A in memory */
    int ncolors;        /* palette entries used */
    int bpp;            /* 4 or 8 (paletted), 32 (direct RGBA) */
} Image;

/* flip_y: true converts the stored bottom-up rows into top-down. */
bool img_decode(const uint8_t *data, size_t size, bool flip_y, Image *out);
void img_free(Image *img);
/* PNG bridge for the assets folder (png.c): a PNG file's bytes to a
   format-4 LUK_TIMG buffer (malloc'd, NULL on failure), and an image to a
   top-down RGBA .png file. */
uint8_t *img_from_png(const uint8_t *png, size_t n, size_t *outsize);
bool img_write_png(const char *path, const Image *im);

/* ---------------- CSV (UTF-16LE -> UTF-8) ---------------- */
typedef struct CsvRow { int nfields; char **fields; } CsvRow;
typedef struct Csv { int nrows; CsvRow *rows; } Csv;
bool csv_parse_utf16(const uint8_t *data, size_t size, Csv *out);
void csv_free(Csv *csv);
/* Text transcoding for the assets folder, where the .csv files are UTF-8.
   Both return a malloc'd buffer with a 0 terminator not counted in *outsize.
   utf16le_to_utf8 drops a leading BOM; utf8_to_utf16le drops a UTF-8 BOM and
   writes FF FE first, as the game's files have. */
uint8_t *utf16le_to_utf8(const uint8_t *data, size_t size, size_t *outsize);
uint8_t *utf8_to_utf16le(const uint8_t *data, size_t size, size_t *outsize);

/* ---------------- stages ---------------- */
/* Every stage plays in the same 464x384 px area (the size of its background
   picture); parts are held to x 24..440, y 24..360 while dragged (exe
   0x43fce9..0x43fd60, plus the part's snap offset). */
#define STAGE_W 464
#define STAGE_H 384
#define PLACE_MIN 24
#define PLACE_MAX_X 440
#define PLACE_MAX_Y 360

/* stagedataNNN.dat layout (exe 0x440a50 / 0x43b6c0 / 0x43b6f0 / 0x43b7c0):
 *   u32 idxInfo, idxCond, idxObj      word indices relative to offset 0x20
 *   u32 reserved[5] = 0xffffffff
 *   @0x20+idxInfo*4: info words (info[0] = Himawari's starting mood,
 *                    info[1] = her starting energy - exe 0x4b170c / 0x4b16ec;
 *                    remaining words 0xffffffff in shipped stages)
 *   @0x20+idxCond*4: u32 n; n * {u32 value, u32 flag(low byte used)}
 *   @0x20+idxObj*4:  u32 n; n * 28-byte objects:
 *       u32 type, s32 x(fx32 px), s32 y(fx32 px), u32 angle(u16 used),
 *       u32 flags (game ORs in 2), u32 param, u32 param2(low byte used)
 */
typedef struct StageObj {
    uint32_t type;
    int32_t x, y;        /* fx32 pixels (20.12) == Box2D 16.16 metres */
    uint16_t angle;      /* 65536 = 360 degrees */
    uint32_t flags;
    uint32_t param;
    uint32_t param2;
} StageObj;

typedef struct StageCond { uint32_t value; uint32_t flag; } StageCond;

#define STAGE_MAX_INFO 16
#define STAGE_MAX_COND 6

typedef struct Stage {
    int ninfo;
    int32_t info[STAGE_MAX_INFO];   /* info[0] = start mood, info[1] = start energy */
    int ncond;
    StageCond cond[STAGE_MAX_COND];
    int nobj;
    StageObj *objs;                 /* malloc'd */
} Stage;

bool stage_load(const uint8_t *data, size_t size, Stage *out);
/* Empty stage in the shipped layout: 8 info words {width, height, -1 x 6},
   no conditions, no objects. */
void stage_init(Stage *st, int32_t mood, int32_t energy);
/* Serialises back to the original byte layout (round-trips shipped files
   byte-for-byte). Returns malloc'd buffer. */
uint8_t *stage_save(const Stage *st, size_t *size);
void stage_free(Stage *st);
int stage_add_obj(Stage *st, const StageObj *o);   /* returns index */
void stage_remove_obj(Stage *st, int index);

/* Stage list metadata from data/stage/stagedata_u.csv. The returned array
   is indexed by stage id (list[i].id == i; 193 entries, ids 0..192, in the
   shipped data). The text is Japanese for GD_LANG_JP and English for
   GD_LANG_US. Missing ids get id = -1 and empty strings. */
typedef struct StageInfo {
    int id;
    char *title;        /* UTF-8 */
    char *goal;         /* UTF-8, may contain '\n' */
    int clearCond;
    char *background;   /* "TOWN", "STORE", ... */
    char *bgm;
} StageInfo;
int stageinfo_load(GameData *gd, StageInfo **out);   /* returns count */
/* One line of the game's UI text table (data/textresource_u.csv, or
   textresource.csv for Japanese), as a new UTF-8 string; NULL if missing.
   Row 1 is the ticker's "errands" word. */
char *textres_line(GameData *gd, int row);
/* The first field of every row of a UTF-16 CSV in the game data, as new
   UTF-8 strings (*count of them); NULL if missing. Free with
   csv_lines_free. data/stage/partsdata_u.csv has one row per part type:
   four ideographic spaces, the name, a line break, the description. */
char **csv_lines_load(GameData *gd, const char *path, int *count);

/* text_tidy.c: corrections to the game's English text (a few typos and
   grammar slips), applied as it is loaded. text_fix takes and returns a
   malloc'd string (it may move); text_fix_buf works in a fixed buffer.
   text_join_lines puts multi-line text on one line: a break becomes a
   space, a word split with a hyphen is joined again. */
char *text_fix(char *s);
void text_fix_buf(char *buf, size_t n);
void text_join_lines(const char *in, char *out, size_t n);
void csv_lines_free(char **lines, int count);
void stageinfo_free(StageInfo *list, int count);

#endif
